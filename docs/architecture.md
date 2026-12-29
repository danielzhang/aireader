# 架构

## 分层

```
                 ┌───────────────┐        ┌───────────────┐
   入口层         │   cli.py      │        │  infra/http.py│
                 └──────┬────────┘        └──────┬────────┘
                        │                        │
                 ┌──────▼────────────────────────▼──────┐
   编排层         │              app/                    │
                 │   pipeline（状态机 + 降级） scheduler   │
                 └──────┬────────────────────────┬──────┘
                        │                        │
                 ┌──────▼────────┐       ┌───────▼────────┐
   适配层         │  adapters/    │       │   infra/       │
                 │ fetch / score │       │ config state   │
                 └──────┬────────┘       │ store          │
                        │                └───────┬────────┘
                 ┌──────▼────────────────────────▼──────┐
   领域层         │              domain/                  │
                 │ models text prefilter scoring selection│
                 └───────────────────────────────────────┘
```

| 层 | 只做 | 禁止 |
|---|---|---|
| `domain` | 纯计算：文本、打分、筛选、去重 | import 任何 I/O、网络、配置、状态 |
| `adapters` | 把外部世界（HTTP / CLI / 文件）翻译成 domain 契约 | import `app` / `infra` / `cli` |
| `app` | 编排、降级、状态机 | 直接调 `requests` / `subprocess` |
| `infra` | 落盘、状态、配置、HTTP 服务 | 业务规则 |
| `cli` / `infra/http` | 参数解析、组装依赖、协议转换 | 业务逻辑 |

依赖只能单向下行。这条规则由 `tests/architecture/test_layers.py` 用 AST 断言守住，`infra/http.py` 与 `cli.py` 作为入口层的例外被显式固定。

## 数据流

1. **S1 拉取** `app/pipeline.gather_candidates`
   按 `providers.fetch.provider` 选择豆包搜索 / 方舟 Bot / RSS，再合并个人账户通道，按 canonical URL 去重。
   个人账户通道里 `x_timeline` 例外：X 页面全靠 JS 渲染，适配器改走本机 Chrome（headless + `--dump-dom`）取渲染后的 DOM，登录态存在独立 profile。
2. **S2 初筛** `domain/prefilter`
   只剔明显无关：标题过短、域名黑白名单、主题黑名单、排除正则；命中 `pin_patterns` 的条目标为置顶。超过 `max_candidates` 时置顶优先、按时间截断。
3. **S3 终筛** `app/pipeline.run_scoring`
   依次尝试 CLI → OpenAI 兼容 → 规则兜底。CLI 连续两批失败会熔断 6 小时，避免每次白跑；`--force` 会强制重试。
4. **S4 筛选** `domain/scoring` + `domain/selection`
   热度聚类（标题相似度 + 独立域名数）→ 三轴加权 → 乘来源可信度 → 按分类配额、单来源上限、相似去重挑出最终条目。
5. **S5 落盘** `infra/store`
   `data/feed.json` + `data/archive/YYYY-MM-DD.json` 原子写；超过 `retention_days` 的归档清理。

规则兜底当天的 growth 是关键词代理值，量纲偏低，因此 `selection.rules_threshold_shift`（默认 -8）会下移门槛。

## 状态与并发

- `infra/state.py`：单实例文件锁（`fcntl`）、冷却、CLI 熔断、`status.json` 原子写。
- 并发触发时第二个请求得到 `409`；冷却期内得到 `429`（`force=true` 可绕过）。
- 失败不覆盖旧结果：`feed.json` 只在 S5 成功时写入。

## 配置

- 仓库只发示例：`src/aireader/resources/examples/*.yaml`。
- 用户配置在运行目录的 `config/`，加载时按 `resources/schemas/*.json` 校验，版本不符自动迁移并备份 `*.bak`。
- 路径解析顺序：`AIREADER_HOME` → 源码树仓库根 → 用户级目录（macOS 为 `~/Library/Application Support/AIReader`）。

## 插件

```
extension/
├── src/popup/        弹窗：渲染结果、切日期、搜索、重新生成
├── src/options/      选项页：运行时状态、配置路径、常用命令
├── src/background/   轮询、缓存、角标、已读、自动补跑
├── src/shared/       类型、接口封装、i18n、feed 结构校验、时间工具
├── public/           manifest.json、_locales、icons（构建时拷进 dist）
└── dist/             构建产物（git 忽略），Chrome 里加载这个目录
```

`shared/types.ts` 与后端 `feed.schema.json` 是同一份契约：插件先用 `checkFeed()` 做轻量结构校验，结构不符时提示升级而不是白屏。

## 如何新增一个拉取适配器

1. 在 `adapters/fetch/` 新建模块，导出 `fetch(cfg, ...) -> list[dict]`。
2. 一律用 `domain.models.make_candidate()` 造条目，字段口径只在那里定义。
3. 在 `app/pipeline.gather_candidates` 里加一个 provider 分支，并在 `providers.yaml` 注释里说明。
4. 在 `tests/contract/fixtures/` 放一份真实响应，写契约测试；不要联网。

## 如何新增一个终筛适配器

1. 在 `adapters/score/` 新建模块，导出 `score(items, cfg, rules) -> dict[id, row]`。
2. row 至少包含 `id / category / growth / summary / reason / reject`，其余字段由 `pipeline._merge_scoring` 兜底。
3. 在 `run_scoring` 里增加分支与降级路径，保证返回空时能落到规则兜底。
4. 契约测试用 `/score.schema.json` 约束输出结构。

## 测试地图

| 目录 | 目的 |
|---|---|
| `tests/unit` | domain 层纯函数，零依赖 |
| `tests/contract` | 4 个拉取 + 3 个终筛，用录制响应，不联网 |
| `tests/api` | 起真 HTTP 服务测 4 个接口与状态码 |
| `tests/architecture` | 分层依赖断言 |
| `tests/golden` | 冻结候选 + 冻结时钟，`feed.json` 与重构前逐字节一致 |
