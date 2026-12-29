# 变更记录

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### Added

- 账户通道新增 `x_timeline` 策略：用本机 Chrome 的登录 profile 渲染 X（Twitter）关注流后解析 DOM，产出统一候选（`origin=x_timeline`）
- 账户通道新增 `x_following` 策略：每次现读 `/following` 关注名单，再逐人抓主页最近推文，关注变化无需改配置（`limit` 控制人数）
- X 渲染统一伪装普通 Chrome UA：headless 默认 UA 会被 X 断连，导致关注名单页返回空
- `aireader x login` / `aireader x check`：一次性弹出浏览器登录、检查登录态是否可用
- Chrome 探测支持 `AIREADER_CHROME` 覆盖；找不到 Chrome 或未登录时记日志并跳过，不影响其他通道

## [2.0.0] - 2026-12-22

产品化重构：目录分层、可安装包、测试与 CI、插件工程化。对外行为（12 条验收标准）不变，`feed.json` 与重构前逐字节一致。

### Added

- `src/aireader/` 分层包：`domain`（纯逻辑）/ `adapters`（拉取与终筛）/ `app`（编排与降级）/ `infra`（配置、状态、落盘、HTTP）/ `cli`
- `pip install` 与 `aireader` 命令：`serve` / `run` / `status` / `doctor` / `config init|check|migrate`
- 配置示例随包发布（`resources/examples/`），启动时按 JSON Schema 校验，旧版本自动迁移并备份
- 统一异常类型：`ConfigError` / `FetchError` / `ScoreError` / `StorageError`，按类型决定降级与提示
- 测试体系：单元（domain）、契约（用录制的真实响应）、API、分层断言、golden 快照，共 184 条，全程离线
- CI：Python 3.9–3.12 矩阵（ruff / mypy / pytest / 版本一致性 / shell 语法）+ 扩展构建任务
- Release：`v*` tag 构建 wheel/sdist、扩展 zip、SHA256SUMS，创建 GitHub Release（不推 PyPI）
- 插件迁移到 TypeScript + Vite：源码在 `src/`，构建产物 `dist/` 为唯一加载目录
- 插件 i18n：`_locales/zh_CN`、`_locales/en`，manifest 使用 `__MSG_*__`
- 插件选项页：运行时状态、配置目录、常用命令一键复制、全部标为已读
- 插件对 `feed.json` 做结构校验，结构不符时提示升级而不是白屏
- 文档：双语 README、架构、配置、排错、贡献指南、安全策略、行为准则

### Changed

- 插件安装方式：由「加载 `extension/`」改为「构建后加载 `extension/dist/`」
- 图标统一由 `extension/assets/icon.svg` 生成，覆盖 16/32/48/128
- 版本号唯一来源为 `src/aireader/__init__.py`，`scripts/sync_version.py` 写入插件 manifest 与 `package.json`

### Removed

- `requirements.txt`（依赖统一在 `pyproject.toml`）
- `runner/` 旧目录（脚本安装时会清理运行时残留）
