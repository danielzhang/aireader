"""终筛：本地 CLI 适配器（默认 codex exec）。

约定：prompt 走 stdin，结果写到 {out_file}，结构由 {schema_file} 约束。
任何满足这三点的命令行工具都能替换（例如 claude -p、本地模型 CLI）。
"""

from __future__ import annotations

import json
import logging
import os
import pathlib
import shutil
import subprocess
import tempfile

from aireader import settings

log = logging.getLogger(__name__)

INSTRUCTIONS = """你是一个为 AI 从业者筛选技术资讯的编辑。对给出的每条候选内容判断其价值，只输出 JSON。

【订阅者关注】AI 前沿：模型能力与研究、Agent 与工具链、AI 工程化落地、推理与算力成本、开源模型与工具。
【不要】融资估值、财报股价、消费电子测评、促销、招聘、标题党、AI 生成的水文通稿。

【growth 打分 0-100】衡量「读完后对认知的增量」：
- 85-100：新范式、反直觉结论、可复用的方法或关键数据
- 70-84：明确带来新信息，有分析或结论
- 50-69：信息一般，或只有部分增量
- 20-49：纯事件播报（发布了/上榜了），读完几乎无增量
- 0-19：营销稿、空壳内容、与 AI 无关

【字段要求】
- category：必须从以下分类中精确选择一个：{categories}
- summary：中文一句话，不超过 60 字，必须有具体主体与结论
- reason：不超过 25 字，说明为什么给这个 growth 分
- reject：内容空壳、标题党、与 AI 无关时置 true
- tags：2-4 个中文短标签
- id：原样返回候选的 id，不要改写

【候选内容】"""


def _build_prompt(batch: list[dict], rules: dict) -> str:
    categories = "、".join(c.get("name", "") for c in rules.get("categories") or [])
    payload = [
        {
            "id": item["id"],
            "title": item["title"],
            "source": item["source"],
            "snippet": (item.get("snippet") or "")[:400],
            "published_at": item.get("published_at"),
        }
        for item in batch
    ]
    return (
        INSTRUCTIONS.replace("{categories}", categories)
        + "\n"
        + json.dumps(payload, ensure_ascii=False, indent=1)
    )


def _parse_json(text: str) -> dict | None:
    text = (text or "").strip()
    if not text:
        return None
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None


def _score_batch(batch: list[dict], cfg: dict, rules: dict) -> dict:
    command = cfg.get("command") or ["codex", "exec", "-"]
    timeout = int(cfg.get("timeout_seconds", 300))

    with tempfile.TemporaryDirectory(prefix="aireader-") as tmp:
        schema_path = pathlib.Path(tmp) / "schema.json"
        out_path = pathlib.Path(tmp) / "out.json"
        # 输出结构随包发布，CLI 与 OpenAI 兼容适配器共用同一份约束
        shutil.copyfile(settings.SCHEMAS_DIR / "score.schema.json", schema_path)

        cmd = [
            str(part).replace("{schema_file}", str(schema_path)).replace("{out_file}", str(out_path))
            for part in command
        ]
        env = os.environ.copy()
        env["PATH"] = f"{pathlib.Path.home()}/.local/bin:" + env.get("PATH", "/usr/bin:/bin")

        try:
            proc = subprocess.run(
                cmd,
                input=_build_prompt(batch, rules),
                text=True,
                capture_output=True,
                timeout=timeout,
                cwd=tmp,
                env=env,
            )
        except FileNotFoundError:
            log.error("找不到终筛命令: %s", cmd[0])
            return {}
        except subprocess.TimeoutExpired:
            log.warning("终筛命令超时（%ds），本批按未通过处理", timeout)
            return {}

        if not out_path.exists():
            tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
            log.warning("终筛未产出结果文件（退出码 %s）：%s", proc.returncode, " / ".join(tail))
            return {}

        data = _parse_json(out_path.read_text(encoding="utf-8"))
        if not data:
            log.warning("终筛输出不是合法 JSON，本批按未通过处理")
            return {}

        rows = data.get("results") or []
        valid = {}
        for row in rows:
            if isinstance(row, dict) and row.get("id"):
                valid[str(row["id"])] = row
        return valid


def score(items: list[dict], cfg: dict, rules: dict) -> dict:
    batch_size = max(1, int(cfg.get("batch_size", 15)))
    results: dict = {}
    total = (len(items) + batch_size - 1) // batch_size
    consecutive_failures = 0
    for index in range(total):
        batch = items[index * batch_size : (index + 1) * batch_size]
        log.info("终筛进度 %d/%d（%d 条）", index + 1, total, len(batch))
        got = _score_batch(batch, cfg, rules)
        if got:
            consecutive_failures = 0
            results.update(got)
        else:
            consecutive_failures += 1
            # 连续两批失败通常意味着 CLI 不可用（未登录/额度耗尽），继续跑只是白等
            if consecutive_failures >= 2:
                log.warning("终筛连续 %d 批失败，提前中止", consecutive_failures)
                break
    log.info("终筛返回 %d/%d 条有效结果", len(results), len(items))
    return results
