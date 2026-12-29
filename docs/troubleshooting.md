# 排错

先跑一次自检，多数问题它会直接指出：

```bash
aireader doctor
```

## 插件显示「本地运行时未连接」

1. 确认进程在跑：`curl -s http://127.0.0.1:8787/health`
2. 没跑就启动：`./scripts/dev.sh`（或 `aireader serve`）
3. 端口被占用：`lsof -nP -iTCP:8787 -sTCP:LISTEN`，结束占用进程或改 `AIREADER_PORT`

插件只申请了 `http://127.0.0.1:8787/*`，改端口后需要同步改 `extension/public/manifest.json` 的 `host_permissions` 与 `shared/api.ts` 的 `BASE_URL`，重新构建。

## 插件加载失败 / 打开是白屏

- 必须加载 `extension/dist`，不是 `extension/`。源码目录没有构建产物。
- 修改源码后执行 `npm run build`，再到 `chrome://extensions` 点该扩展的刷新按钮。
- 打开扩展的「Service Worker」控制台看报错；结构不匹配时插件会显示「数据结构不匹配」，而不是白屏。

## 今天没有结果

```bash
aireader status            # 看 state / last_error / cooldown_remaining
aireader run               # 手动跑一次
aireader run --force       # 忽略冷却与 CLI 熔断
```

- `state=running`：上一次还在跑，等它结束。
- `state=failed`：看 `last_error`；常见是全部拉取通道失败（凭据过期 / 网络不通）。
- `cooldown_remaining>0`：成功执行后有冷却，属正常。

## 终筛走了规则兜底（`engine=rules`）

说明 CLI 与 OpenAI 兼容通道都没成功：

- `aireader doctor` 检查 `codex` 是否在 PATH。launchd 环境的 PATH 不含 `~/.local/bin`，需要在 plist 或 `.env` 里补。
- CLI 连续两批失败会熔断 6 小时，`aireader run --force` 可立刻重试。
- OpenAI 兼容通道需要 `LLM_API_KEY`（或 `providers.yaml` 里的 `openai.api_key_env` 指向的变量）。
- 规则兜底能用，但成长价值是关键词代理值，门槛已按 `rules_threshold_shift` 下移。

## 配置报错（ConfigError）

```
ConfigError: rules.yaml 第 3 个分类缺少 name
```

按提示改字段，或 `aireader config migrate` 让旧版本升级；迁移会保留 `*.bak`。配置目录：

```
~/Library/Application Support/AIReader/config/
```

## X（Twitter）关注流抓不到内容

`x_timeline` 策略依赖本机 Chrome 渲染 + 独立 profile 里的登录态：

```bash
aireader x check     # 打印 Chrome 路径、profile 目录、首页可见推文数
aireader x login     # 弹出有头 Chrome，登录后关掉窗口
```

- 「找不到 Chrome」：装 Google Chrome / Chromium，或用 `AIREADER_CHROME=/path/to/chrome` 指定。
- 「首页没看到推文」：登录态过期或 profile 用错，重跑 `aireader x login`；确认 `accounts.yaml` 里的 `profile` 与登录时用的是同一个。
- 「没解析到关注名单」（`x_following`）：确认 `url` 是自己的 `/following` 页（`https://x.com/<你的用户名>/following`）、账号已登录；关注名单只渲染首屏，`limit` 调再大也超不过首屏人数。
- 手动登录后仍为空：X 改版会让 DOM 选择器失效，日志里会有「可能未登录或页面结构有变」，此时需要更新 `src/aireader/adapters/fetch/x_timeline.py`。

## 拉取到的条目全是旧闻

- 时效曲线第一档是 6 小时，默认档位衰减较快；确认机器时间及时区正确。
- RSS 站点自身更新时间滞后时，`published_at` 会缺失，此时按 `missing_value` 计分（默认 0.7），不会直接淘汰。

## 插件角标一直是 `!`

表示最近一次轮询失败（状态接口不可达）。恢复后角标会自动变回未读数；也可以在插件里点「刷新」。

## 重新生成没有反应

- 冷却中会提示剩余秒数。
- 已有任务在跑会提示「已有任务在运行中」。
- 重新生成会强制走模型通道，若 CLI 不可用会退回规则兜底，结果仍会更新。

## macOS 权限

`install.sh` 安装的 launchd 任务首次执行可能触发「完全磁盘访问 / 桌面文件夹」授权；拒绝后读取桌面导出文件会失败（`manual_export` 策略）。到「系统设置 → 隐私与安全性」补授权即可。

## 仍然不对

收集这些信息再反馈：

```bash
aireader status
aireader doctor
tail -50 ~/Library/Logs/aireader/*.log
```

提交 issue 时请附上版本号（`aireader --version`）与系统版本。
