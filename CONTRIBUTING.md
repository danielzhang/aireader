# 贡献指南

## 环境

```bash
git clone <repo> && cd ai-reader
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

cd extension && npm ci
```

## 提交前必须通过

```bash
ruff check src tests
mypy src/aireader
pytest -q
python scripts/sync_version.py --check
bash -n scripts/*.sh

cd extension && npm run typecheck && npm run build
```

CI 会跑同样的命令（Python 3.9–3.12 + Node 20）。PR 全绿才会被合并。

## 改动原则

- **分层不破**：`domain` 不碰 I/O，`adapters` 不依赖 `app/infra/cli`，`app` 不直接调网络或子进程。`tests/architecture/test_layers.py` 会拦。
- **行为改动要有测试**：改打分、筛选、去重必须补 `tests/unit`；改适配器解析必须补 `tests/contract` 夹具。
- **不联网的测试**：拉取类测试一律用 `tests/contract/fixtures/` 里录制的真实响应。
- **快照不能随意改**：`tests/golden` 的 `feed.json` 逐字节一致是有意为之。确实需要改变输出时，先说明原因，再一起更新 golden 与 `docs/spec.md`。
- **配置兼容**：新增字段给默认值并写进 `resources/examples/`；破坏性改动要提升 `version` 并在 `infra/config.py` 写迁移。

## 提交信息

Conventional Commits，描述用中文或英文均可：

```
feat(fetch): 新增 Hacker News 通道
fix(scoring): 修正热度聚类的来源计数
docs: 补充配置字段说明
test(api): 补 429 冷却用例
```

一个 commit 只做一件事；重构与行为改动分开提交。

## 新增适配器

见 [docs/architecture.md](docs/architecture.md) 的两节「如何新增一个拉取适配器 / 终筛适配器」。记得同时在 `tests/contract/` 补夹具测试。

## PR

- 描述里写清楚：动机、改动点、如何验证。
- 关联 issue。
- UI 改动附截图（插件弹窗 420px 宽）。
- 不要提交 `dist/`、`node_modules/`、`config/`、`data/`、`.env`。
