## 这个 PR 做了什么

## 关联 issue

## 自查

- [ ] `ruff check src tests && mypy src/aireader && pytest -q` 全绿
- [ ] 新增/修改了拉取通道时，补了离线契约测试（不联网）
- [ ] 涉及配置字段时，同步改了 `resources/examples/*.yaml` 与 `resources/schemas/*.json`
- [ ] 用户可见行为变化已写进 `CHANGELOG.md` 的 Unreleased
- [ ] 没有提交 `.env`、个人配置、抓取到的数据
