# 产品化重构方案

> 状态：**R1–R6 全部完成（2026-12-22）**；已定决策见 §11
> 上游：`docs/intent.md`（v4）、`docs/spec.md`（v2 + §14 实现状态）
> 目标：让仓库达到「陌生人 clone 后能装、能改、能测、能发版」的开源项目标准
> 约束：**重构不改行为**。现有 12 条 AC 的实测结论必须保持有效

---

## 1. 现状诊断

当前能跑，但组织方式还是「脚本集合」而非「产品」：

| # | 问题 | 具体表现 | 影响 |
|---|---|---|---|
| P1 | 目录扁平无分层 | 14 个 Python 文件平铺在 `runner/`，`server.py` 直接 import `pipeline`，`pipeline` 直接 import `config` | 改一处牵连一片，无法单元测试 |
| P2 | 配置与示例混放 | `config/` 里同时是「仓库模板」和「用户实际配置」，`accounts.yaml` 靠 gitignore 兜底 | 用户改配置后 `git pull` 会冲突，且易误提交隐私 |
| P3 | 无打包 | 靠 `scripts/dev.sh` 手动建 venv、手动改 `sys.path` | 无法 `pip install`，无法发布，无法声明依赖与 Python 版本 |
| P4 | 零测试 | 所有验证靠手工 curl 与临时脚本 | 任何人改代码都无法确认是否破坏功能 |
| P5 | 无 CI | 没有 lint / type / test / 构建流水线 | 开源后无法接外部 PR |
| P6 | 数据契约靠约定 | `feed.json` 结构写在文档里，没有机器可校验的 schema | 插件与后端会悄悄失配 |
| P7 | 版本号三处手改 | `runner/__init__.py`、`manifest.json`、README 无关联 | 发版必然漏改 |
| P8 | 插件无 i18n / 无选项页 | 文案硬编码中文，配置路径只写在文档里 | 非中文用户不可用，用户找不到配置 |
| P9 | 错误处理无统一类型 | 抛 `RuntimeError("...")`，上层靠字符串匹配 | 无法区分「配置错」与「网络错」，提示不精准 |
| P10 | 无社区文件 | 缺 CONTRIBUTING / SECURITY / issue 模板 / CHANGELOG | PR 质量不可控，安全问题无上报渠道 |

---

## 2. 目标结构

### 2.1 目录树

```
aireader/
├── README.md                    # 英文（GitHub 默认）
├── README.zh-CN.md              # 中文
├── LICENSE                      # MIT
├── CHANGELOG.md                 # 发版记录（Keep a Changelog 格式）
├── CONTRIBUTING.md              # 开发环境、提交规范、PR 要求
├── SECURITY.md                  # 漏洞上报方式
├── CODE_OF_CONDUCT.md
├── pyproject.toml               # 打包/依赖/工具配置（唯一入口）
├── .github/
│   ├── workflows/{ci.yml, release.yml}
│   ├── ISSUE_TEMPLATE/{bug.yml, feature.yml}
│   └── pull_request_template.md
├── src/aireader/                # 可安装的 Python 包
│   ├── __init__.py              # 版本号唯一来源
│   ├── __main__.py              # python -m aireader
│   ├── cli.py                   # serve / run / status / doctor / config
│   ├── settings.py              # 路径解析、.env 加载、日志初始化
│   ├── domain/                  # 纯逻辑层：无 I/O、无网络、可 100% 单测
│   │   ├── models.py            # Candidate / ScoredItem / Feed（dataclass + 校验）
│   │   ├── text.py              # 清洗、canonical_url、shingles、相似度
│   │   ├── prefilter.py
│   │   ├── scoring.py           # 三轴、热度聚类、来源可信度
│   │   └── selection.py         # 配额、去重、排序
│   ├── ports/                   # 抽象接口（typing.Protocol）
│   │   ├── fetch.py             # FetchPort.fetch(queries) -> list[Candidate]
│   │   └── score.py             # ScorePort.score(batch) -> dict[id, ScoreResult]
│   ├── adapters/
│   │   ├── fetch/{doubao.py, ark.py, rss.py, accounts.py}
│   │   └── score/{cli.py, openai.py, rules.py}
│   ├── app/
│   │   ├── pipeline.py          # 编排 + 状态机 + 降级
│   │   └── scheduler.py         # 启动补跑
│   ├── infra/
│   │   ├── config.py            # 加载 + schema 校验 + 版本迁移
│   │   ├── store.py             # 原子写、归档、清理
│   │   ├── state.py             # 锁、冷却、熔断
│   │   └── http.py              # 路由与 handler（不含业务）
│   ├── errors.py                # 统一异常：ConfigError / FetchError / ScoreError / StorageError
│   └── resources/               # 打进包里的静态资源
│       ├── schemas/{rules.schema.json, feed.schema.json, score.schema.json}
│       └── examples/{rules.yaml, providers.yaml, sites.yaml, accounts.yaml}
├── extension/                   # 只提交源码，dist/ 为构建产物
│   ├── package.json  tsconfig.json  vite.config.ts
│   ├── public/manifest.json
│   ├── src/{popup/, background/, options/, shared/}
│   ├── assets/icons/
│   └── _locales/{zh_CN,en}/messages.json
├── tests/
│   ├── unit/                    # domain 层，零网络
│   ├── contract/fixtures/       # 录制的真实响应：doubao_*.json / ark_*.json / rss_*.xml / cli_*.json
│   ├── api/                     # 起真服务，测 4 个接口
│   ├── architecture/            # 分层依赖断言（见 §3.2）
│   └── golden/                  # feed 快照
├── scripts/
│   ├── install.sh               # 安装运行时 + launchd
│   ├── dev.sh                   # 开发调试
│   └── package_extension.sh     # 打扩展 zip
└── docs/
    ├── intent.md  spec.md  refactor-plan.md
    ├── architecture.md          # 分层图、数据流、扩展点
    ├── configuration.md         # 三份配置的逐字段说明
    └── troubleshooting.md
```

### 2.2 每一层为什么存在

| 层 | 只做 | 禁止 |
|---|---|---|
| `domain` | 纯计算：打分、筛选、去重、文本处理 | import 任何 I/O、网络、配置、状态 |
| `ports` | 定义接口 | 任何实现 |
| `adapters` | 把外部世界（HTTP/CLI/文件）翻译成 domain 契约 | import `app` / `infra` |
| `app` | 编排流程、降级决策 | 直接调 `requests` 或 `subprocess` |
| `infra` | 落盘、状态、配置、HTTP | 业务规则 |
| `cli` | 参数解析、组装依赖、面向人的输出 | 业务逻辑 |

---

## 3. 分层契约

### 3.1 依赖方向

```
cli ──▶ app ──▶ domain
 │       │
 │       ▼
 └──▶ infra ──▶ domain
        ▲
 adapters ──▶ domain + ports
```

规则：**箭头只能单向下行**。`domain` 不 import 任何人；`adapters` 不 import `app`/`infra`。

### 3.2 用测试守住分层

`tests/architecture/test_layers.py` 用 AST 解析 import，断言：

- `domain/` 不含 `requests|subprocess|yaml|pathlib`
- `adapters/` 不出现 `from aireader.app` / `from aireader.infra`
- 没有 `from aireader.adapters.X import Y` 之外的隐式循环依赖

这条测试是重构的价值锚点：否则半年后又会长回去。

### 3.3 统一异常

```python
class AIReaderError(Exception): ...
class ConfigError(AIReaderError): ...      # 配置缺失/非法 → 提示改哪个字段
class FetchError(AIReaderError): ...       # 拉取通道失败 → 提示换通道
class ScoreError(AIReaderError): ...       # 终筛失败 → 触发降级
class StorageError(AIReaderError): ...     # 落盘失败 → 不覆盖旧结果
```

`pipeline` 按类型决定降级策略，不再靠字符串匹配；`cli` 按类型给出可执行的下一步。

---

## 4. 配置产品化

**核心思路：仓库只发示例，用户配置永远不进仓库。**

| 项 | 现状 | 重构后 |
|---|---|---|
| 模板位置 | `config/*.yaml`（可被误改） | `src/aireader/resources/examples/*.yaml`（只读，随包发布） |
| 用户配置 | 混合在仓库 | `~/Library/Application Support/AIReader/config/`，唯一生效位置 |
| 校验 | 运行时 KeyError | `rules.schema.json` 等 JSON Schema，启动即校验，错误定位到字段 |
| 版本 | 无 | 配置文件带 `version:`，升级时自动迁移并备份原文件 |
| 初始化 | 手工复制 | `aireader config init` |
| 体检 | 无 | `aireader config check`：校验三份配置 + 探测 Key/CLI/端口/权限 |

**顺带解决**：`config/accounts.yaml` 不再需要 gitignore 兜底——它根本不在仓库里。

---

## 5. 打包与命令

`pyproject.toml`（唯一依赖来源）：

```toml
[project]
name = "aireader"
dynamic = ["version"]
requires-python = ">=3.9"
dependencies = ["requests>=2.31", "PyYAML>=6.0", "feedparser>=6.0", "beautifulsoup4>=4.12"]

[project.optional-dependencies]
dev = ["pytest>=8", "pytest-cov", "ruff", "mypy", "pre-commit", "jsonschema>=4"]

[project.scripts]
aireader = "aireader.cli:main"
```

命令面：

| 命令 | 作用 |
|---|---|
| `aireader serve` | 启动本地运行时 |
| `aireader run [--force]` | 执行一次 |
| `aireader status` | 状态 |
| `aireader doctor` | 自检：端口、守护进程、配置、凭据、今日数据 |
| `aireader config init/check/migrate` | 配置生命周期 |

**版本单一来源**：`src/aireader/__init__.py` 的 `__version__`，`pyproject` 用 `dynamic` 读取；`scripts/sync_version.py` 同步到 `manifest.json`；CI 校验三者一致。

---

## 6. 测试策略

| 类型 | 覆盖 | 关键点 |
|---|---|---|
| 单元测试 | `domain/` 全部 | 三轴打分边界、热度聚类阈值、可信度折算、canonical_url 去参、去重相似度 |
| 契约测试 | 4 个拉取 + 3 个终筛适配器 | **用录制的真实响应做 fixture**，不联网也能验解析 |
| API 测试 | 4 个接口 | 202/409/429、`date` 参数、CORS、404 |
| 分层测试 | 全包 | 见 §3.2 |
| 快照测试 | `feed.json` | 固定输入 → 固定输出，重构前后逐字节对比 |
| 扩展检查 | 3 个 JS 文件 | `node --check` + 简易 DOM 快照 |

**拒绝的做法**：不追求覆盖率数字；只测「改坏了会静默出错」的地方。当前最脆弱的是打分与筛选（真实 bug 出过两次），优先覆盖。

---

## 7. CI / CD

`ci.yml`（每次 PR）：Python 3.9–3.12 矩阵 → ruff → mypy → pytest → 版本一致性 → `bash -n scripts/*.sh`；Node 任务 → `npm ci` → `tsc --noEmit` → `vite build`。

`release.yml`（打 tag `v*`）：构建 wheel/sdist → 打扩展 zip → 生成 CHANGELOG 摘要 → 创建 GitHub Release 并附产物。

**不做**：不接 PyPI 自动发布（除非你确认，见 §11 Q2）、不做多平台打包（当前只有 macOS 安装脚本）。

---

## 8. 插件产品化

| 项 | 改造 |
|---|---|
| 文案 | 全部移到 `_locales/zh_CN`、`_locales/en`，用 `chrome.i18n` 取；`manifest` 用 `__MSG_*__` |
| 选项页 | 新增 `options/`：展示运行时状态、配置文件路径、一键复制 `aireader config check` 命令、切换日期保留天数 |
| 数据校验 | 收到 `feed.json` 先按 `feed.schema.json` 校验，结构不符时降级为「版本不匹配，请更新插件」而不是白屏 |
| 权限 | 保持 `storage` + `alarms` + `127.0.0.1:8787` 三项，不申请 `<all_urls>` |
| 图标 | 补齐 16/32/48/128，统一来源（当前是旧版遗留） |
| 错误文案 | 按 §3.3 的异常类型分档，给出可执行动作 |

### 8.1 插件工程化（TypeScript）

```
extension/
├── package.json            # vite + typescript + @types/chrome
├── tsconfig.json
├── vite.config.ts          # 多入口：popup / background / options → dist/
├── public/manifest.json    # 构建时拷入 dist
├── src/
│   ├── popup/{index.html, main.ts, render.ts, styles.css}
│   ├── background/index.ts
│   ├── options/{index.html, main.ts}
│   └── shared/{types.ts, api.ts, messages.ts}
└── dist/                   # 构建产物，git 忽略，发布时打 zip
```

| 项 | 做法 |
|---|---|
| 类型契约 | `shared/types.ts` 定义 Feed / Item / Status；CI 校验其字段与后端 `feed.schema.json` 一致 |
| 构建 | `npm run dev`（watch，加载 `extension/dist`）、`npm run build` |
| 一致性 | 版本号由 `scripts/sync_version.py` 写入 `package.json` 与 `public/manifest.json` |
| CI | `npm ci` → `tsc --noEmit` → `vite build` → 校验 `dist/manifest.json` 存在 |

> 引入构建链后，`extension/` 不能再直接「加载已解压的扩展程序」指向源码目录，必须指向 `dist/`。README 与安装脚本都要改，这是 Q3 的主要成本。

---

## 9. 文档与社区

- `README.md`（英文）+ `README.zh-CN.md`：5 分钟跑通、截图、架构一图、配置速查
- `docs/architecture.md`：分层图 + 数据流 + 如何新增一个拉取/终筛适配器（这是最可能被贡献的部分）
- `docs/configuration.md`：三份配置逐字段说明（含默认值与调参影响）
- `docs/troubleshooting.md`：端口占用、CLI 额度耗尽、TCC 权限、插件连不上
- `CONTRIBUTING.md`：`make dev` 起环境、提交信息格式、PR 必须带的测试
- `SECURITY.md`：私密上报渠道，明确「本地回环无鉴权」的威胁模型
- issue / PR 模板：强制填写版本、系统、日志片段

---

## 10. 迁移步骤（6 个 PR，每步可独立合并、可回滚）

| PR | 内容 | 风险控制 |
|---|---|---|
| **R1 结构搬迁** ✅ | 按 §2.1 移动文件、拆分模块、改 import；行为零变化 | 用快照测试证明 `feed.json` 逐字节一致；`install.sh` 增加「清理旧 `runner/` 目录」逻辑，避免运行时残留旧代码 |
| **R2 打包** ✅ | 加 `pyproject.toml`、`aireader` 命令、`resources/`、配置初始化与校验 | `install.sh` 从「复制文件」改为「装包 + 生成配置」；保留旧配置自动迁移 |
| **R3 测试与 CI** ✅ | fixtures、单元/契约/API/分层测试、两个 workflow | 先补测试再开 CI 门禁，避免 PR 全红 |
| **R4 插件工程化** ✅ | TypeScript 迁移、vite 构建、i18n、dist 加载路径 | 行为不变：迁移后 UI 与接口调用逐项对照；README 与安装说明改为指向 `dist/` |
| **R5 插件增强** ✅ | options 页、schema 校验、图标补齐 | 老数据仍可读；结构不符时提示升级而非白屏 |
| **R6 文档与社区** ✅ | 双语 README、docs/*、社区文件、CHANGELOG | 纯文档，无风险 |

**每一步的验收**：`aireader doctor` 通过 + 现有 12 条 AC 复核 + CI 绿。

---

## 11. 已定决策（2026-12-21）

| # | 议题 | 决策 | 落地含义 |
|---|---|---|---|
| Q1 | 项目名 | **AI Reader**：仓库 `ai-reader`、包名 `aireader`、插件显示名 AI Reader | 文档、包名、扩展名统一；GitHub 仓库改名在首次发布时执行，本地目录可暂不改名 |
| Q2 | PyPI | **不发布**。用 GitHub Release 分发 wheel，用户 `pip install <wheel 或仓库地址>` | 仍需构建 wheel，但不占用 PyPI 名称、不维护发布凭据 |
| Q3 | 插件语言 | **TypeScript + 构建链** | 见 §8.1；仓库只提交源码，`dist/` 由构建产出并忽略 |
| Q4 | 后端语言 | **保留 Python** | 不换栈，重构范围可控 |
| Q5 | README | **中英双语并列**：`README.md`（英文）+ `README.zh-CN.md`（中文），顶部互链 | 两份需同步更新；PR 模板提醒「改文档请同时改两份」 |

---

## 12. 明确不做（防止过度设计）

- 不引入依赖注入框架 / 插件系统 / 事件总线
- 不引入数据库（7 天 JSON 归档足够，加 DB 只增加故障面）
- 不拆微服务、不做多进程队列
- 不追求 100% 覆盖率、不引入 e2e 浏览器自动化
- 不重构打分算法（那是产品决策，不是重构）
- 不改现有配置字段名（避免用户配置失效）

---

## 13. 预期收益

| 指标 | 现在 | 重构后 |
|---|---|---|
| 新人上手 | 需读 14 个文件才懂数据流 | `docs/architecture.md` 一图 + 分层明确 |
| 改一个适配器 | 可能碰 `pipeline` 与 `server` | 只碰 `adapters/` 一个文件 |
| 验证改动 | 手工 curl | `pytest` 一条命令 |
| 提交 PR | 无门禁 | lint + type + test + 分层校验 |
| 发布 | 手工改版本号、手工打包 | 打 tag 自动出产物 |
| 隐私风险 | 靠 gitignore | 用户配置根本不在仓库 |
