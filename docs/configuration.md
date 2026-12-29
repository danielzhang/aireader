# 配置说明

三份 YAML + 一个 `.env`。仓库只发示例：`src/aireader/resources/examples/`；运行时读取的是运行目录下的 `config/`。

```bash
aireader config init     # 从示例生成配置（已存在则跳过）
aireader config check    # 校验字段与版本，指出具体位置
aireader config migrate  # 旧版本自动迁移并保留 .bak
```

- 仓库内开发：`./config/`
- 安装为服务后：`~/Library/Application Support/AIReader/config/`
- 也可用 `AIREADER_HOME` 指定运行目录

每份配置都有 `version:`，升级时会自动迁移并备份原文件。改完无需重启，下一次执行即生效。

## rules.yaml —— 筛选规则（最常改）

| 字段 | 说明 |
|---|---|
| `topics` | 关注方向，用于生成搜索词与提示模型判断相关性 |
| `categories` | 分类列表：`name`、`description`、`min_score`、`max_items`。`min_score` 是该分类的入选门槛，`max_items` 是配额上限 |
| `scoring.axes.freshness` | 时效轴：`weight`（默认 55）、`curve`（小时 → 系数，线性插值）、`missing_value`（无时间时的中性值 0.7） |
| `scoring.axes.growth` | 成长价值轴权重（默认 25），由终筛模型或关键词代理给出 0-100 |
| `scoring.axes.heat` | 热度轴：`weight`（20）、`similarity`（标题聚类阈值 0.5）、`min_sources`（满分所需独立域名数 3）、`bilingual_bonus`（中英双语加分） |
| `sources_trust` | 来源可信度：`default` 基准 + `tier1/tier2/tier3` 权重 + `domains` 归属。最终系数按 `tier / default` 折算并夹在 0.6–1.15，未知域名不折价 |
| `keywords` | 规则兜底打分：`boost` / `penalize` 的 `pattern`（正则）与 `weight` |
| `exclude` | 直接排除的正则（融资、招聘、促销等） |
| `pin_patterns` | 命中即置顶：不占分类配额、不看门槛，截断时优先保留 |
| `selection` | 全局筛选：`max_items`、`max_per_source`、`include_threshold`、`dedupe_similarity`、`rules_threshold_shift`（规则兜底时门槛下移，默认 -8） |

调参建议：想更严格就抬高 `include_threshold` 或分类 `min_score`;想多看某个方向就加 `max_items`;觉得热点重复太多就调低 `selection.max_per_source`。

## providers.yaml —— 通道与模型

```yaml
fetch:
  provider: auto          # auto | doubao | ark | rss
  max_candidates: 60
  queries: []             # 固定搜索词，留空则由 topics 生成

score:
  provider: auto          # auto | cli | openai | rules
  batch_size: 15
  command: ["codex", "exec", "--output-schema", "{schema_file}", "--output-last-message", "{out_file}", "-"]
  openai:
    base_url: https://api.deepseek.com/v1
    model: deepseek-chat
    temperature: 0.2
```

- `fetch.provider: auto` 按可用凭据选择：豆包 Key → 方舟 Bot → RSS。
- `score.provider: auto` 依次尝试 CLI → OpenAI 兼容 → 规则兜底。
- 模板占位符 `{schema_file}`、`{out_file}` 会在执行时替换成临时文件路径。

## sites.yaml —— RSS 源

| 字段 | 说明 |
|---|---|
| `sites[]` | `id`、`name`、`rss`、`tier`（用于可信度）、`tags`、`enabled` |
| `extra_sites[]` | 临时追加的站点，不改主列表 |
| `extra_queries[]` | 仅本次生效的额外搜索词 |
| `domains.allow/deny` | 域名白名单/黑名单；`allow` 非空时只保留白名单；`deny` 优先 |

## accounts.yaml —— 个人账户通道

三种策略，默认关闭：

```yaml
accounts:
  - id: my-blog
    name: 我的订阅
    enabled: false
    strategy: http_cookie        # 用 Cookie 抓页面
    url: https://example.com
    auth: { secret_env: MY_BLOG_COOKIE }
    extract:
      item_selector: article.post
      title_selector: a.title
      time_selector: time
      summary_selector: p.summary

  - id: export
    name: 手动导出
    enabled: false
    strategy: manual_export      # 读 JSON 或纯链接文本
    path: ~/Desktop/export.json

  - id: x-home
    name: X 关注流
    enabled: false
    strategy: x_timeline         # X（Twitter）单条时间线，见下
    url: https://x.com/home
    profile: ~/Library/Application Support/AIReader/chrome-x
    include_reposts: false

  - id: x-following
    name: X 我关注的人
    enabled: false
    strategy: x_following        # 先读关注名单，再逐人抓主页，见下
    url: https://x.com/<你的用户名>/following
    limit: 20                    # 最多跟多少人（默认 20）
```

### X（Twitter）关注流

X 的页面全由 JS 渲染，带 Cookie 请求只能拿到空壳。这里改用本机 Chrome 渲染后解析 DOM：

1. 登录一次（会弹出有头 Chrome，账号密码只由你自己输入，本工具不保存）：

```bash
aireader x login     # 登录完成后直接关掉窗口
aireader x check     # 看到「首页可见 N 条推文」即登录态可用
```

2. 在 `accounts.yaml` 里加账户并设 `enabled: true`，下一次 `aireader run` 就会并进候选。

| 策略 / `url` 填法 | 抓到什么 |
|---|---|
| `x_following` + `https://x.com/<你>/following` | 每次现读关注名单，再逐个抓这些人主页的最近推文。**新关注的人下一次自动生效**，不用改配置 |
| `x_timeline` + `https://x.com/<某人>` | 只跟这一个人 |
| `x_timeline` + `https://x.com/home` | 首页混合流（关注 + 算法推荐），每天变化但混了推荐 |

| 字段 | 说明 |
|---|---|
| `url` | 见上表；`x_following` 必须填自己的 `/following` 页 |
| `limit` | 仅 `x_following`：关注名单最多抓多少人，默认 20 |
| `profile` | Chrome 登录态目录，默认 `$AIREADER_HOME/chrome-x`（与日常浏览器完全隔离，避免锁冲突） |
| `include_reposts` | 是否收转推，默认 `false`；带「推广 / Promoted」角标的广告始终过滤 |

每个页面各起一次 Chrome 渲染，实测约 7–10 秒：`x_following` 抓 11 个人实测约 5 分钟（含 3 秒间隔与偶尔的超时重试），`limit` 就是用来控制这个耗时的。
关注名单页只渲染首屏可见的那批人，所以 `limit` 超过首屏人数也拿不到更多。

X 会限流：连续多人返回空时本次直接中止（下次执行再试），所以某一天缺少 X 条目属正常波动。
改版页面只给「15h」这类相对时间，部分推文拿不到时间戳，时效轴按中性值计分。

适配器会把 UA 伪装成普通 Chrome：headless 默认 UA 带 `HeadlessChrome`，X 会把 `/following` 这类页面直接断连（返回空）。

注意事项：登录态过期（通常几个月）需要重跑 `aireader x login`；X 改版可能让 DOM 选择器失效，届时重跑 `aireader x check` 会提示「首页没看到推文」。

## .env —— 凭据

只放在运行目录，绝不进仓库：

| 变量 | 用途 |
|---|---|
| `DOUBAO_SEARCH_KEY` | 豆包搜索通道的 API Key |
| `ARK_API_KEY`、`ARK_BOT_ID` | 方舟 Bot 通道 |
| `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL` | OpenAI 兼容终筛（可覆盖 providers.yaml） |
| 自定义 `*_COOKIE` | 账户通道的 Cookie，变量名与 `auth.secret_env` 对应 |

排查凭据问题：`aireader config check`（校验结构）与 `aireader doctor`（探测 Key/CLI/端口/权限）。
