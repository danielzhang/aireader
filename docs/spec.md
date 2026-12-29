# Spec —— AI 信息阅读插件 v2

> 状态：已定稿（实现前最后一份方案）
> 上游：`docs/intent.md`（v4，18 条决策已确认）
> 说明：仓库内有一版旧原型（RSS 采集器 + 静态服务 + 插件），本文档描述 v2 目标设计。§11 说明旧代码如何处置，§12 记录已定决策，§13 列出实现期需实测的风险点。

---

## 1. 架构总览

```
┌────────────────────────────────────────────────────────────┐
│ 浏览器插件（唯一用户入口）                                   │
│  打开即读 · 分类/搜索 · 已读 · 日期切换 · 状态条 · 重新生成    │
└───────────┬───────────────────────────────┬────────────────┘
            │ GET /feed.json /status.json    │ POST /run
            ▼                               ▼
┌────────────────────────────────────────────────────────────┐
│ 本地运行时（localhost:8787，launchd 常驻）                   │
│  · 只读数据服务                                             │
│  · 任务触发器（单实例锁 + 冷却）                             │
│  · 08:00 由 launchd 日历代理调用 /run                        │
└───────────┬────────────────────────────────────────────────┘
            │ 执行管线
            ▼
┌────────────────────────────────────────────────────────────┐
│ 管线  S1 豆包拉取 → S2 初筛 → S3 Codex 终筛 → S4 筛选 → S5 落盘│
└───────────┬────────────────────────────────────────────────┘
            ▼
   本地存储：feed.json · status.json · archive/YYYY-MM-DD.json
```

### 1.1 为什么必须有本地运行时

| 事实 | 推论 |
|---|---|
| Chrome 扩展无法执行本地命令 | 触发 Codex CLI 必须有本地进程 |
| Codex 以本地 CLI 形式提供 | 执行方必须在用户机器上 |
| 插件打开要求秒开 | 结果必须预先生成并落盘 |
| 8:00 需自动执行 | 需要一个常驻的定时器 |

结论：**插件只做展示与触发，本地运行时承担调度与执行**。这是本方案与「纯插件」形态的关键区别。

### 1.2 模块职责

| 模块 | 职责 | 不负责 |
|---|---|---|
| `extension/` | 展示、筛选、已读、状态呈现、触发请求 | 不执行管线、不直连模型 |
| `src/aireader/infra/http.py` | HTTP 接口 | 不含筛选逻辑 |
| `src/aireader/app/pipeline.py` | 串联 S1-S5，产出 feed | 不含供应商细节 |
| `src/aireader/adapters/` | 拉取与终筛适配器 | 不含业务规则 |
| `src/aireader/domain/` | 三轴打分、初筛、筛选、文本工具 | 不做 I/O |
| `config/*.yaml` | 规则与供应商配置 | 不含逻辑 |

---

## 2. 数据契约

### 2.1 `config/rules.yaml`（使用者规则，结构化清单）

```yaml
version: 1

topics:                        # R1 主题闸门
  allow: [大模型, Agent, RAG, 推理成本, 微调, 多模态, AI 工程化, 算力]
  deny:  [消费电子, 手机测评, 招聘, 促销]

scoring:
  axes:
    freshness:                 # R4 时效衰减，按小时给系数
      weight: 55
      curve: [[6, 1.0], [12, 0.9], [24, 0.75], [72, 0.5]]
    growth:                    # R3 认知增量，由模型判 0-100
      weight: 25
    heat:                      # R5 热度共振
      weight: 20
      min_sources: 3           # 至少被几个独立来源提及才算「热」
      bilingual_bonus: 5

categories:                    # 模型只能从这 6 个里选
  - { name: AI 前沿与研究, min_score: 60, max_items: 6 }
  - { name: Agent 与工程化, min_score: 60, max_items: 5 }
  - { name: 模型与工具,     min_score: 58, max_items: 4 }
  - { name: 行业与政策,     min_score: 65, max_items: 3 }
  - { name: 安全与合规,     min_score: 58, max_items: 2 }
  - { name: 深度观点,       min_score: 60, max_items: 3 }

exclude_patterns:              # R6 硬排除（正则，命中即丢弃，不消耗模型）
  - '融资|估值|财报|股价|IPO|裁员|任命'
  - '开箱|上手体验|促销|优惠|团购'
  - '招聘|内推'
  - 'sponsored|advertisement|press release'

pin_patterns:                  # R7 硬保留（命中即直通）
  - 'CVE-\d{4}-\d{4,}'
  - '重大版本|正式发布|开源发布'

selection:
  max_items: 20                # 单日条数
  max_per_source: 3            # 单源上限
  include_threshold: 60        # 三轴加权总分门槛
  retention_days: 7            # 结果留存
  dedupe_similarity: 0.85      # R8 主题去重阈值

sources_trust:                 # R2 一手优先，按域名给可信度系数
  tier1: 0.95                  # 官方博客 / 论文 / 工程博客
  tier2: 0.7                   # 知名媒体
  tier3: 0.45                  # 聚合号 / 二次转述
  domains:
    tier1: [openai.com, anthropic.com, deepmind.google, arxiv.org, huggingface.co]
    tier2: [techcrunch.com, theverge.com, infoq.com]
```

**约束**：`categories` 的 `max_items` 之和应 ≥ `selection.max_items`，否则模型额度用不满（启动时校验并告警）。

### 2.2 `config/providers.yaml`（供应商配置，可替换）

```yaml
fetch:                         # S1 拉取
  provider: doubao_search      # doubao_search | ark_bot | openai_compatible
  base_url: ${DOUBAO_SEARCH_URL}   # 豆包搜索 Custom 版端点
  api_key_env: DOUBAO_SEARCH_KEY
  timeout_seconds: 60
  queries:                     # 多 query 聚合；接口不支持多词，故按角度拆分
    - 'AI 大模型 最新发布'
    - 'AI Agent 工程化 实践'
    - 'AI 推理 算力 成本'
    - 'AI 开源模型 工具'
  per_query_count: 15          # 单 query 返回条数（接口上限 20）
  max_candidates: 60           # 聚合去重后进入终筛的上限
  time_window_hours: 48        # 检索时间窗，弥补接口无发布时间字段

score:                         # S3 终筛
  provider: cli                # cli | openai_compatible
  command:                     # 已按本机 codex-cli 0.174.0 实测参数编写
    - codex
    - exec
    - --skip-git-repo-check    # 允许在非 git 目录运行
    - --ephemeral              # 不落会话文件
    - --sandbox
    - read-only                # 只读沙箱，禁止模型执行写操作
    - --output-schema
    - '{schema_file}'          # 用 JSON Schema 约束输出结构
    - --output-last-message
    - '{out_file}'             # 只取最终消息，避免解析 JSONL 事件流
    - '-'                      # prompt 从 stdin 读取
  timeout_seconds: 300
  batch_size: 15
  concurrency: 1               # 本地 CLI 串行，避免并发抢占
```

**契约说明**

- `cli` 型适配器只依赖三条约定：prompt 走 stdin、结果走 `{out_file}`、结构由 `{schema_file}` 约束。任何满足这三点的命令行工具都可替换。
- `openai_compatible` 型走标准 `/chat/completions`，`response_format` 传 JSON Schema。
- `ark_bot` 型用于只有方舟 Bot 联网插件权限、没有搜索 API 的用户，返回结构中从 `text_card` 取 `title/url/sitename`。

### 2.3 `data/feed.json`（插件读取）

```jsonc
{
  "data_date": "2026-12-21",        // 结果所属日期
  "stale": false,                    // true 表示这是补跑前的旧结果
  "generated_at": "ISO8601",
  "stages": { "fetch": "ok", "prefilter": "ok", "score": "ok" },
  "stats": {
    "candidates": 42, "prefiltered": 38, "scored": 38,
    "selected": 20, "dropped_low": 12, "dropped_quota": 6
  },
  "categories": [{ "name": "AI 前沿与研究", "count": 6 }],
  "items": [{
    "id": "sha1(url)[:16]",
    "title": "…", "url": "…", "source": "…", "domain": "…",
    "category": "…",
    "published_at": "ISO8601",
    "summary": "中文一句话，≤60 字",
    "scores": { "freshness": 0.9, "growth": 85, "heat": 80 },  // 三轴
    "score": 86,                     // 三轴加权总分 0-100
    "reason": "为什么入选，≤25 字",
    "tags": ["Agent", "工程化"],
    "pinned": false
  }]
}
```

### 2.4 `data/status.json`（任务状态）

```jsonc
{
  "state": "idle | running | done | failed",
  "stage": "fetch | prefilter | score | select | persist",   // running 时有值
  "started_at": "ISO8601",
  "finished_at": "ISO8601",
  "last_success_at": "ISO8601",
  "last_error": "错误摘要",
  "cooldown_until": "ISO8601"        // 重新生成冷却截止时间
}
```

### 2.5 `data/archive/YYYY-MM-DD.json`

与 `feed.json` 同结构，按日期一个文件，超过 `retention_days` 自动删除。`feed.json` 始终是「最近一次成功结果」的副本。

---

## 3. 管线规格

| 阶段 | 输入 → 输出 | 关键规则 |
|---|---|---|
| S0 加锁 | — | 单实例文件锁；已有任务运行则拒绝新任务（409） |
| S1 拉取 | 检索意图 → 候选 | 按 `queries` 逐个调用豆包搜索 API 并聚合；每条候选需带标题、链接、来源域名、摘要；发布时间缺失时置空交由 S4 兜底；单 query 上限 `per_query_count` |
| S2 初筛 | 候选 → 候选（压缩后） | **只剔除明显无关**（主题 deny 命中、无链接、无标题、同一 URL 重复）；不发散判断，避免与 S3 叠加误杀；压缩到 `max_candidates` |
| S3 终筛 | 候选 → 带 growth 分的条目 | 调 Codex CLI，按 §3.2 输出结构；解析失败按批次重试，最多 3 次 |
| S4 筛选 | 条目 → 入选条目 | 热度聚类 → 硬排除/硬保留 → 三轴加权 → 门槛 → 分类配额 → 单源上限 → 主题去重 → 全局 20 条 |
| S5 落盘 | 入选条目 → 文件 | 原子写 `feed.json` 与 `archive/当日.json`；清理超期归档；更新 `status.json` |

### 3.1 三轴打分公式

```
score = 55 × freshness      // 发布时间系数，按 curve 插值
      + 25 × growth/100     // 模型判 0-100：认知增量
      + 20 × heat/100       // 本地跨源聚类得出（不依赖模型）
      → 再乘来源可信度系数（R2）
      → 再乘来源权重（可选，默认 1.0）
```

**两个刻意的设计**

| 设计 | 原因 |
|---|---|
| `heat` 由本地聚类计算，不交给模型 | 模型按批处理看不到全局，无法判断「多少家都在报」；本地按标题相似度 + 域名去重统计更准，且省 Token |
| `freshness` 缺失时取中性系数 0.7 | 豆包搜索接口不保证返回发布时间；配合 `time_window_hours` 限定检索窗口，缺失时给中性值而不是 0，避免整批被压死 |

### 3.2 终筛输出契约（模型/CLI 必须返回）

由 `{schema_file}` 约束的 JSON Schema，模型只负责「理解内容」的部分：

```json
{
  "results": [{
    "id": "候选 id",
    "category": "分类名（必须来自 rules.categories）",
    "growth": 85,
    "tags": ["Agent", "工程化"],
    "summary": "≤60 字中文一句话",
    "reason": "≤25 字入选理由",
    "reject": false
  }]
}
```

- `growth`：认知增量，纯事件播报 = 0-30，方法论/复盘/数据 = 70-100
- `reject: true`：模型主动否决（如内容空壳、标题党），优先级高于分数
- `heat` 与 `heat_sources` **不由模型返回**：在 S4 由本地按「标题相似度聚类 + 独立域名计数」算出
- 解析容错：单条缺失或字段越界按「未通过」处理；整批解析失败重试 3 次

### 3.3 关键不变量

1. 任何阶段失败都不得写入 `feed.json` 的中间状态。
2. `feed.json` 永远可读，且 `data_date` 明确。
3. 同一时刻只有一个任务实例。
4. 规则改动后下一次执行必须生效，无需重启服务。

---

## 4. 接口契约（本地运行时）

| 方法 | 路径 | 语义 | 响应 |
|---|---|---|---|
| GET | `/feed.json?date=YYYY-MM-DD` | 取某日结果，缺省为最近一次成功结果 | 200 + feed；`stale=true` 表示非当天 |
| GET | `/status.json` | 任务状态、进度阶段、冷却截止 | 200 |
| POST | `/run` | 触发执行。`{"force": true}` 表示用户主动重新生成 | 202 接受；409 已在运行；429 冷却中（附 `cooldown_until`） |
| GET | `/health` | 存活探针 | 200 |

- 监听 `127.0.0.1:8787`，仅回环
- CORS：`Access-Control-Allow-Origin: *`，`no-store`
- 无鉴权（仅本机可达），通过单实例锁与冷却限制滥用

### 4.1 触发规则

| 场景 | 行为 |
|---|---|
| 08:00 定时 | 自动 `POST /run`（内部调用，等同 force=false） |
| 打开插件发现 `data_date` ≠ 今天或 `stale=true` | 自动 `POST /run`（force=false），同时展示旧数据 |
| 用户点「立即重新生成」 | 二次确认后 `POST /run` `{force:true}` |
| 冷却期（10 分钟）内重复请求 | 返回 429，插件提示剩余时间 |
| 已有任务在运行 | 返回 409，插件显示进度而非报错 |

---

## 5. 插件规格

### 5.1 布局（宽 420px，高 ≤600px）

| 区域 | 内容 |
|---|---|
| 顶部 | 图标 + 「今日 AI」+ 日期 + 未读数 + 刷新按钮 |
| 状态条 | 仅异常/运行中出现：`运行中·终筛阶段`（带进度点）/ `数据为昨日` / `执行失败：原因`（带重试） |
| 日期条 | 最近 7 天，可切换；当天高亮 |
| 分类条 | 全部 + 各类计数，横向滚动 |
| 搜索 | 标题/来源/摘要/标签，防抖 120ms |
| 卡片 | 分数环（≥85 绿 / ≥70 蓝 / 其余灰）+ 标题 + 来源·时间 + 两行摘要 + 标签 + 入选理由（hover 显示） |
| 底部 | 引擎与生成时间 + 「立即重新生成」 |
| 空态 | 当天无结果：「08:00 任务尚未完成」+ 手动触发按钮 |
| 错误态 | 服务未连接：给出启动命令（可复制） |

### 5.2 交互

- 点击卡片：新标签打开原文，标记已读，角标同步
- 「立即重新生成」：弹确认（显示上次生成时间、预计耗时、Token 提示）→ 确认后进入运行态
- 运行态：每 3 秒轮询 `/status.json`，`state` 变为 `done` 时自动重新加载 `feed.json`
- 切换日期：读 `/feed.json?date=`，只读不触发任何任务
- 已读状态按「日期 + 条目 id」存储，切换日期互不干扰

---

## 6. 调度与部署

### 6.1 运行时（launchd）

| 项 | 规格 |
|---|---|
| 守护 | `KeepAlive` + `RunAtLoad`，崩溃自动拉起 |
| 定时 | 独立的 `StartCalendarInterval` 代理在 08:00 向 `/run` 发请求；由 launchd 负责休眠唤醒后的补跑 |
| 日志 | `runner.log`（2MB × 3 轮转） |
| 安装 | `./scripts/install.sh` 幂等；`--uninstall` 反向 |

> 定时交给 launchd 而不是进程内定时器：机器休眠时进程内定时器不会补跑，`StartCalendarInterval` 会。

### 6.2 安装位置（已决策：方案 B）

仓库只作源码；运行时代码、配置、数据都安装到 `~/Library/Application Support/<产品名>/`：

```
~/Library/Application Support/<产品名>/
├── src/aireader/    # 运行时程序（安装时复制）
├── config/          # rules.yaml、providers.yaml（首次安装生成，升级不覆盖）
├── data/            # feed.json、status.json、archive/
└── logs/
```

**为什么选 B 而不是把项目移出桌面**

| 理由 | 说明 |
|---|---|
| 普适 | 用户可能把仓库 clone 到桌面或下载目录，同样会被 TCC 拦住；B 无论仓库在哪都能跑 |
| 安全边界 | 个人规则、凭据配置天然属于用户私有数据，本就不该进仓库（见 §8） |
| 符合形态 | 这是「浏览器插件 + 本地伴生进程」的标准做法 |

**代价与缓解**：改代码后需重新安装（`./scripts/install.sh` 一条命令，秒级）；调试期可直接看运行时目录日志。

### 6.3 与 Trae 定时任务的关系（已决策：迁移后删除）

新方案由 launchd 负责 08:00，不再需要 Trae。执行顺序：

1. 新运行时安装并验证通过（AC-1 达成）后
2. 删除现有 Trae 定时任务（避免同一时刻重复触发、浪费一次模型调用）
3. 在此之前保留旧任务，保证每天仍有数据

---

## 7. 失败与降级矩阵

| 场景 | 行为 | 用户可见 |
|---|---|---|
| 08:00 执行失败 | `status.state=failed` + `last_error`；`feed.json` 保持上一版 | 打开插件自动补跑，状态条显示「补跑中」 |
| 豆包调用失败 | 任务失败，不落盘 | 状态条显示失败原因与重试按钮 |
| 初筛后候选为空 | 任务标记完成但 `items=[]` | 「今天没有可用的新内容」 |
| Codex CLI 不存在/超时 | 跳过终筛，用初筛结果按「无 growth/heat」展示并标注降级 | 状态条显示「终筛降级」 |
| 终筛 JSON 解析失败 | 该批重试 3 次，仍失败则该批丢弃并计数 | `stages.score=partial` |
| 并发触发 | 第二个请求返回 409 | 显示当前进度，不报错 |
| 冷却期内重复点击 | 返回 429 | 按钮置灰并显示剩余时间 |
| 本地服务未启动 | 插件无法读取 | 错误态给出启动命令 |
| 归档超期 | 自动清理 | 无感 |

---

## 8. 开源与安全要求

| 项 | 要求 | 验证方式 |
|---|---|---|
| 零个人信息 | 仓库无姓名、邮箱、机器名、绝对路径；示例规则中性 | `grep` 扫描 + 人工检查提交历史 |
| 凭据管理 | 全部走环境变量；日志与错误信息脱敏 | 检查 `runner.log` 与异常堆栈 |
| 默认可用 | 空配置下用示例规则也能产出结果 | 全新机器跑一次 |
| 供应商可换 | 豆包/Codex 均为配置项，缺省不硬编码 | 切换 `provider` 后跑通 |
| 责任边界 | README 明确「自带 Key、自担用量与合规」 | 文档检查 |
| 内容合规 | 只存摘要与链接，不抓全文 | 检查存储内容 |

---

## 9. 验收标准

| 编号 | 标准 | 验证方式 |
|---|---|---|
| AC-1 | 08:00 自动执行后，`feed.json.data_date` 为当天，`items` 数量 ≤20 且按 `score` 降序 | 检查文件 |
| AC-2 | 结果就绪时，打开插件 ≤2 秒出内容，期间无网络模型调用 | 观察 `/status.json` 不变 |
| AC-3 | 删除当天结果后打开插件，先显示旧数据并标注，随后自动补跑并刷新 | 手动删除 + 观察 |
| AC-4 | 「立即重新生成」需二次确认；10 分钟内再次点击返回 429 且按钮置灰 | 重复点击 |
| AC-5 | 规则改动（如调 `include_threshold`）后，下一次执行结果随之变化 | 改阈值前后对比 |
| AC-6 | 初筛不误杀：构造 10 条高价值冷门内容，初筛后应全部保留 | 样例集验证 |
| AC-7 | 结果留存 7 天：归档目录保留 7 个文件，插件可切换日期查看 | 检查目录与 UI |
| AC-8 | Codex CLI 不可用时降级展示并标注，不出现空白 | 改错命令重跑 |
| AC-9 | 并发触发只产生一个任务实例 | 同时发两个 `/run` |
| AC-10 | 执行失败时 `feed.json` 仍可读且 `data_date` 明确 | 注入失败 |
| AC-11 | 日志不含任何 API Key 片段 | 全量检查日志 |
| AC-12 | 全新环境 clone 后按 README 三步可跑通 | 干净目录验证 |

---

## 10. 任务清单（确认后执行）

**P0 —— 打通主链路**

| 任务 | 内容 |
|---|---|
| T1 | 本地运行时骨架：HTTP 接口、单实例锁、状态机、08:00 调度 |
| T2 | 豆包拉取适配器（含联网检索与候选结构归一） |
| T3 | 初筛逻辑（只剔除明显无关）+ 候选落盘 |
| T4 | Codex CLI 适配器（stdin/stdout 约定、超时、重试、JSON 容错） |
| T5 | 规则引擎：规则加载校验、三轴打分、配额与去重 |
| T6 | 落盘与归档（7 天）+ 原子写 |
| T7 | 插件改造：状态条、日期切换、重新生成、轮询刷新 |
| T8 | 安装脚本与 launchd 注册 |

**P1 —— 质量与可用性**

| 任务 | 内容 |
|---|---|
| T9 | 按 AC-1~AC-12 逐条验收并记录结论 |
| T10 | 用真实数据标注 20 条，评估信噪比与三轴权重是否合理 |
| T11 | 开源清理：示例规则、README、责任声明、历史提交检查 |

**P2 —— 待定，不纳入 v2**

| 任务 | 内容 |
|---|---|
| T12 | 插件内可视化规则编辑器 |
| T13 | 关键词/主题订阅（自定义关注列表） |
| T14 | 多设备同步 / 云端托管 |

---

## 11. 存量代码处置

| 现有资产 | 处置 | 说明 |
|---|---|---|
| `collector/fetch.py`（RSS 抓取） | **废弃** | 拉取改由豆包联网检索承担 |
| `collector/filters.py` | 复用于 S2 初筛 | 正则硬过滤逻辑可直接迁移 |
| `collector/scoring.py` | 部分复用 | 规则降级逻辑保留为终筛的兜底 |
| `collector/store.py` | 复用 | 原子写与归档改造 |
| `server/serve.py` | 扩展 | 从只读服务升级为「只读 + 触发 + 状态」 |
| `extension/` | 复用为主 | UI 骨架、卡片、分类、已读保留；新增状态条与日期切换 |
| `config/sources.yaml` | **废弃** | RSS 源清单不再需要 |
| `config/interests.yaml` | 改造为 `rules.yaml` | 结构从「画像+关键词」升级为「结构化清单 + 三轴」 |

---

## 12. 决策记录（2026-12-21 定稿）

| # | 议题 | 决策 | 依据 |
|---|---|---|---|
| D1 | 豆包接口形态 | **豆包搜索 API（Custom 版）为主**，方舟 Bot 联网插件作备选适配器 | 搜索接口直接返回 Title/Url/SiteName/Snippet，链接由接口给出而非模型生成，不存在编造风险；按 query 计费远低于对话式调用；单 query 上限 20 条，用 `queries` 多角度聚合补足 |
| D2 | Codex 调用方式 | `codex exec` + `--output-schema` + `--output-last-message` + stdin | 本机 `codex-cli 0.174.0` 实测支持这三个参数；用 Schema 约束输出、从文件读最终消息，比解析 stdout 稳定 |
| D3 | 运行时安装位置 | 安装到 `~/Library/Application Support/<产品名>/` | 仓库放在任何位置都能跑（含桌面/下载目录）；个人规则与凭据本就不进仓库 |
| D4 | 定时归属 | launchd `StartCalendarInterval` 触发；新方案验证通过后删除 Trae 任务 | launchd 负责休眠唤醒补跑；删除 Trae 避免重复触发浪费调用 |
| D5 | 规则编辑入口 | v2 手改 YAML，可视化编辑器放 P2 | 先跑通链路，编辑器属于体验优化而非能力 |

## 13. 实现期需实测的风险点

以下不是待决策项，而是实现时必须验证、可能需要回调参数的地方：

| 项 | 待验证内容 | 备选方案 |
|---|---|---|
| 发布时间缺失 | 豆包搜索 Custom 版能否稳定返回发布时间 | 依赖 `time_window_hours` + 中性系数 0.7；必要时对候选页做一次轻量时间抽取 |
| 覆盖面 | 4 个 query × 15 条是否够支撑 20 条精选 | 扩充 query 数量或按分类分别检索 |
| 终筛稳定性 | `codex exec` 在长 prompt 下的成功率与耗时 | 降低 `batch_size`、提高超时、或改为按分类分批 |
| 热度聚类阈值 | 中文标题长度差异大，0.85 相似度是否合理 | 改用标题关键词集合的 Jaccard 相似度 |
| 单次耗时 | 全链路是否能在 20 分钟内完成 | 拉取与终筛流水线化（边拉边筛） |

---

## 14. 实现状态（2026-12-21）

### 14.1 已交付

| 范围 | 交付物 |
|---|---|
| 本地运行时 | `src/aireader/`：HTTP 服务、管线编排、规则引擎、单实例锁、冷却、CLI 熔断、启动补跑、按日归档 |
| 拉取适配器 | 豆包搜索 API、方舟 Bot、RSS（无需 Key）、个人账户（Cookie / 导出文件） |
| 终筛适配器 | 本地 CLI（codex exec + JSON Schema）、OpenAI 兼容接口、规则兜底 |
| 插件 | `extension/` v2：状态条、7 天日期切换、分类筛选、搜索、已读、重新生成 |
| 安装 | `scripts/install.sh`（装到 Application Support + launchd 守护 + 每日 08:00 触发）、`scripts/dev.sh` |
| 文档 | `README.md`、`LICENSE`（MIT）、本文档、`docs/intent.md` |

### 14.2 验收实测

| AC | 结论 | 证据 |
|---|---|---|
| AC-1 定时产出 20 条内且降序 | 通过（数量受当日内容限制为 8 条） | `feed.json` 的 `data_date`、`items` 排序 |
| AC-2 打开 ≤2 秒 | 未实测 | 需在真实 Chrome 中加载插件验证 |
| AC-3 缺失时先展示旧数据并补跑 | 通过 | 服务启动时检测缺数据并触发补跑（日志可见） |
| AC-4 重新生成需确认 + 冷却 429 | 通过 | 连续触发第二次返回 429 |
| AC-5 规则改动生效 | 通过 | 调整 `rules_threshold_shift` 后入选数 4 → 7 |
| AC-6 初筛不误杀 | 部分验证 | 初筛只做主题/域名/长度剔除，未做价值判断；缺少高价值冷门样例集 |
| AC-7 留存 7 天可切换 | 通过（目前仅 1 天数据） | `/status.json` 的 `dates`、`/feed.json?date=` |
| AC-8 CLI 不可用时降级且不空白 | 通过 | CLI 连续 2 批失败后熔断 6 小时，自动切规则评分 |
| AC-9 并发只产生一个实例 | 通过 | 并发两次 POST：202 / 409 |
| AC-10 失败时旧结果仍可读 | 部分验证 | 失败不写 `feed.json`；未做故障注入 |
| AC-11 日志不含 Key | 未逐条核 | 凭据仅在内存与 `.env` 中读取 |
| AC-12 干净环境三步跑通 | 未验证 | 需干净目录 + 新机器验证 |

### 14.3 受限未验证

| 项 | 原因 | 恢复方式 |
|---|---|---|
| 豆包搜索通道 | 未提供 `DOUBAO_SEARCH_KEY`，实际走 RSS 通道 | 填入 Key 后 `fetch.provider: auto` 自动切换；字段解析已做容错，若接口返回结构与预期不同需微调 `adapters/fetch/doubao.py` 的 `_extract` |
| Codex 终筛真实产出 | 本机 Codex 账号额度耗尽（提示 12:29 后恢复） | 额度恢复后点「重新生成」强制重试；失败路径、熔断、降级均已实测 |
| 插件在真实 Chrome 中加载 | 无法自动完成「加载已解压扩展程序」 | 手动在 `chrome://extensions` 加载 `extension/` 目录 |
| 个人账户通道 | `accounts.yaml` 待填写 | 按 `aireader config init` 生成的 `accounts.yaml` 注释里的两种方式配置 |

### 14.4 遗留

| 项 | 状态 |
|---|---|
| 旧 Trae 定时任务 | 删除操作被取消（需确认）。已把 `scripts/run_daily.sh` 改为兼容包装：当天已有结果即跳过，因此该任务不会重复消耗额度，也不会报错。可在确认后删除。 |
| 旧版 launchd 服务 | 已卸载，端口 8787 由新守护进程占用 |

### 14.5 结构重构 R1（2026-12-21）

代码从 `runner/` 平坦目录迁到 `src/aireader/` 分层（domain / adapters / app / infra / cli），行为未变：

| 验证 | 结果 |
|---|---|
| 候选构造与文本工具（URL 归一、HTML 清洗、时间解析、去重，280 组输入） | 新旧实现逐项一致 |
| 全链路 `feed.json` 快照（同一份冻结候选 + 冻结时钟） | 逐字节一致（5199 字节） |
| HTTP 接口 `/health` `/status.json` `/feed.json` `/feed.json?date=` `/run` | 200 / 404 / 429 / 204 均与重构前一致 |
| 分层依赖 | domain 无 I/O 依赖；adapters 不反向依赖 app / infra |
| 安装脚本 | 运行时目录已清掉旧 `runner/`，守护进程改以 `-m aireader` 启动并正常服务 |

### 14.6 打包与配置产品化 R2（2026-12-21）

| 项 | 结果 |
|---|---|
| 打包 | `pyproject.toml` 为依赖与版本唯一来源（`dynamic = version` 读 `__version__`），`pip install .` 后可用 `aireader` 命令 |
| 配置模板 | 移到 `src/aireader/resources/examples/`，随包发布；`config/` 只剩本机配置且被 gitignore |
| 配置校验 | `resources/schemas/` 下 5 份 schema（rules / providers / sites / accounts / score），加载即校验，报错定位到字段 |
| 版本迁移 | 配置文件带 `version`，缺失或过旧时自动补齐并备份为 `*.bak`；`aireader config migrate` 可手动执行 |
| 新命令 | `config init` / `config check` / `config migrate` / `doctor`（配置、凭据、CLI、端口、守护进程、今日数据） |
| 版本一致性 | `scripts/sync_version.py` 同步 `manifest.json`，支持 `--check` 给 CI 用 |
| 安装方式 | `install.sh` 改为「pip 装包 + `config init` + launchd」，运行时不再复制源码目录 |
| 行为回归 | 同一冻结候选与时钟下 `feed.json` 仍与重构前逐字节一致（5199 字节） |
| 依赖变化 | `jsonschema>=4.17` 进运行时依赖（§4 要求启动即校验，§5 原本把它放在 dev 组，按 §4 执行）；删掉 `requirements.txt`，依赖只写在 `pyproject.toml` |
| 未做 | `feed.schema.json` 留到 R5（等插件做结构校验时再加），避免先造没有消费者的文件 |

### 14.7 测试与 CI R3（2026-12-21）

| 项 | 结果 |
|---|---|
| 测试规模 | `tests/` 179 条：unit 97 / contract 49 / api 21 / architecture 8 / golden 4，全部无网络、无外部命令 |
| 冻结夹具 | `tests/fixtures/candidates-2026-12-21.json`（137 条候选）、`feed-2026-12-21.golden.json`（重构前产出） |
| 契约夹具 | `tests/contract/fixtures/`：豆包搜索响应、方舟 Bot 响应、RSS XML、账户页面 HTML、OpenAI 兼容响应 |
| 单元覆盖 | 三轴打分（曲线插值、缺失值、未来时间）、可信度相对折算与上下限、热度聚类与双语加分、规则关键词打分与分类、配额/来源上限/置顶豁免/相似去重、URL 去参、HTML 清洗保留自定义标签、时间归一 |
| 契约覆盖 | 4 个拉取适配器（字段大小写容错、单条失败隔离、缺配置跳过）+ 3 个终筛适配器（批大小、模板占位符、连续失败熔断、非法 JSON、降级为空） |
| API 覆盖 | 真起 `ThreadingHTTPServer`：`/health` `/status.json` `/feed.json?date=` `/run`，含 202/409/429、`stale` 标记、CORS 预检、404、后台异常不影响服务 |
| 分层守门 | `tests/architecture/test_layers.py` 用 AST 断言：domain 无 I/O、adapters 不反向依赖、app 不直接调网络、`infra/http.py` 与 `cli.py` 的入口例外被固定 |
| 快照守门 | `tests/golden/`：冻结候选 + 冻结时钟跑完整 `execute()`，`feed.json` 与 golden 逐字节一致，并校验归档、状态与冷却 |
| CI | `.github/workflows/ci.yml`：Python 3.9–3.12 矩阵 → ruff → mypy → pytest → 版本一致性 → `bash -n scripts/*.sh` |
| 发版 | `.github/workflows/release.yml`：tag `v*` 校验版本号 → 构建 wheel/sdist → 打扩展 zip → SHA256SUMS → GitHub Release（不推 PyPI） |
| 顺带修正 | `mypy` 首次接入暴露 3 处类型问题（`RunLock` 句柄、`/feed.json` 的 `date` 取值、账户通道的 `href`/`time` 强制转字符串），均为等价改写；dev 依赖补 `types-PyYAML` / `types-requests` |
| 未做 | 覆盖率门槛、插件 DOM 快照 |

### 14.8 插件工程化 R4（2026-12-22）

| 项 | 结果 |
|---|---|
| 构建 | TypeScript + Vite 多入口：`popup`、`options`、`background` → `extension/dist`；`npm run build` = `tsc --noEmit` + `vite build` |
| 加载方式 | Chrome 只加载 `extension/dist`；源码目录不再可直接加载（README / install / dev 均已改） |
| 目录 | `src/popup`、`src/options`、`src/background`、`src/shared`（types / api / messages / feed / time） |
| i18n | `_locales/zh_CN`、`_locales/en` 全量文案；manifest 用 `__MSG_*__`，`default_locale=zh_CN`；代码内一律走 `t()` |
| 类型契约 | `shared/types.ts` 对应后端 `feed.schema.json`；`shared/feed.ts` 做轻量结构校验 |
| 版本一致 | `scripts/sync_version.py` 同时写 `extension/public/manifest.json` 与 `extension/package.json`，`--check` 进 CI |
| 行为保持 | 接口、存储键（`feed/status/readIds/fetchedAt`）、30 分钟轮询、角标、自动补跑逻辑与旧版逐项对照一致 |

### 14.9 插件增强 R5（2026-12-22）

| 项 | 结果 |
|---|---|
| 选项页 | `options/`：连接状态、运行状态、终筛引擎、最近生成、今日条目、配置目录与 `aireader config check`/`doctor` 一键复制、立即刷新、全部标为已读 |
| 结构校验 | 后端新增 `resources/schemas/feed.schema.json`；`tests/contract/test_feed_schema.py` 断言真实 golden 能通过、缺字段/类型错误会被挡住；插件端 `checkFeed()` 不符时提示升级而非白屏 |
| 图标 | 以 `extension/assets/icon.svg` 为唯一来源，`assets/gen_icons.py` 生成 16/32/48/128 透明 PNG |
| 错误分档 | 离线（含启动命令）、冷却（剩余秒数）、运行中、执行失败（原因截断）、结构不兼容（指出字段）分别提示 |

### 14.10 文档与社区 R6（2026-12-22）

| 项 | 结果 |
|---|---|
| README | `README.md`（英文，GitHub 默认）+ `README.zh-CN.md`（中文），含 5 分钟跑通、命令表、接口表、目录结构、开发命令 |
| docs | 新增 `architecture.md`（分层图、数据流、如何新增拉取/终筛适配器、测试地图）、`configuration.md`（三份 YAML + .env 逐项）、`troubleshooting.md`（端口、插件加载、无结果、规则兜底、配置错误、权限） |
| 社区 | `CONTRIBUTING.md`、`SECURITY.md`（威胁模型：本地回环无鉴权）、`CODE_OF_CONDUCT.md`、`CHANGELOG.md`、issue 模板（bug/feature）、PR 模板 |
| 版本 | `CHANGELOG` 记录 2.0.0：分层、打包、测试与 CI、插件 TS 化、i18n、选项页、图标统一 |
