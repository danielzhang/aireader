# AI 情报站（AI Reader）

[![CI](https://github.com/danielzhang/aireader/actions/workflows/ci.yml/badge.svg)](https://github.com/danielzhang/aireader/actions/workflows/ci.yml)

一个浏览器插件 + 本地运行时：每天自动聚合 AI 前沿信息，按你自己的规则筛出一份短清单，打开插件就能读完。

- **不在十几个站点之间翻找**：一次拉取，集中呈现
- **噪音挡在门外**：按你的规则打分，只留值得读的
- **秒开**：结果在每天早上预先生成，打开即读
- **规则可改**：关注什么由配置决定，不需要改代码
- **数据在本机**：只有一个本地进程，不上传任何数据

## 工作方式

```
每天 08:00  ──▶  豆包搜索 / 方舟 Bot / RSS 拉取候选
                 ──▶  初筛（只剔除明显无关）
                 ──▶  终筛（Codex CLI / OpenAI 兼容接口 / 规则兜底）
                 ──▶  三轴打分 + 配额筛选 ──▶ 落盘（保留 7 天）
打开插件    ──▶  直接读取结果（秒开）
```

三轴打分：**时效与重要度 55** + **成长价值 25** + **热度共振 20**，再乘来源可信度。

## 快速开始

需要 macOS、Python 3.9+、Node.js 18+（构建插件）、Chrome。

```bash
# 0. 直接从 GitHub 装运行时（不用 clone）
pipx install "git+https://github.com/danielzhang/aireader"

# 1. 跑一次，确认能出结果
./scripts/dev.sh run
./scripts/dev.sh              # 或直接启动服务：http://127.0.0.1:8787

# 2. 安装为常驻服务（每天 08:00 自动执行）
./scripts/install.sh

# 3. 构建插件并在 Chrome 中加载
cd extension && npm ci && npm run build
# chrome://extensions → 打开「开发者模式」→「加载已解压的扩展程序」→ 选择 extension/dist
```

首次运行会自动生成配置（仓库内是 `config/`；执行 `install.sh` 后是 `~/Library/Application Support/AIReader/config/`）。改完 `rules.yaml` 下一次执行即生效，无需重启。

## 命令行

| 命令 | 作用 |
|---|---|
| `aireader serve` | 启动本地运行时（默认端口 8787） |
| `aireader run [--force]` | 执行一次；`--force` 忽略冷却与 CLI 熔断 |
| `aireader status` | 查看当前状态 |
| `aireader doctor` | 自检：配置、凭据、CLI、端口、守护进程、今日数据 |
| `aireader config init\|check\|migrate` | 生成 / 校验 / 迁移配置文件 |
| `aireader x login` / `aireader x check` | 登录 X（Twitter）关注流并自检登录态（见下） |

### 抓 X（Twitter）关注流

在 `accounts.yaml` 里加一条 `strategy: x_timeline` 的账户（示例见 `docs/configuration.md`），然后：

```bash
aireader x login     # 弹出 Chrome，你自己登录 X，完成后关掉窗口
aireader x check     # 显示「首页可见 N 条推文」即就绪
aireader run         # 关注流会并进候选，与其他来源一起筛选
```

登录态保存在独立 profile（`~/Library/Application Support/AIReader/chrome-x`），不读你日常浏览器的 Cookie，也不保存账号密码。过期后重跑一次 `aireader x login` 即可。

## 接口（仅本机回环）

| 路由 | 作用 |
|---|---|
| `GET /health` | 存活探针 |
| `GET /status.json` | 状态、阶段、冷却、可用日期 |
| `GET /feed.json?date=YYYY-MM-DD` | 最新（或某天）的精选结果 |
| `POST /run` | 触发执行（`202` 已接受、`409` 正在运行、`429` 冷却中） |

## 目录结构

```
src/aireader/        Python 包：domain / adapters / app / infra / cli
extension/           TypeScript 插件（Vite 构建 → extension/dist）
tests/               单元 / 契约 / API / 分层 / 快照
scripts/             install、dev、打包、版本同步
docs/                规格、意图、重构方案、架构、配置、排错
```

- 分层与「如何新增一个拉取/终筛适配器」：[docs/architecture.md](docs/architecture.md)
- 三份配置逐字段说明：[docs/configuration.md](docs/configuration.md)
- 常见故障：[docs/troubleshooting.md](docs/troubleshooting.md)

## 开发

```bash
pip install -e ".[dev]"          # pytest / ruff / mypy / jsonschema
ruff check src tests && mypy src/aireader && pytest -q

cd extension && npm ci && npm run typecheck && npm run build
```

`pytest` 全程离线：适配器用录制的真实响应做夹具，另有一条快照测试确保 `feed.json` 与重构前逐字节一致。

## 合规与范围

- 只抓公开页面，或你自己登录后本来就能看到的内容；不绕过付费墙、不抓他人隐私数据。
- 抓取频率刻意放慢（逐个账号之间间隔数秒），请遵守各站点服务条款，风险自负。
- 所有数据只落本机：没有云端、没有遥测、不上传任何内容。

## 许可

MIT，见 [LICENSE](LICENSE)。

[English](README.md)
