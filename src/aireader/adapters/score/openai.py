"""终筛：OpenAI 兼容接口适配器（DeepSeek / 通义 / 本地 Ollama 等都可用）。"""

from __future__ import annotations

import json
import logging
import os

import requests

from aireader.adapters.score.cli import INSTRUCTIONS, _parse_json

log = logging.getLogger(__name__)


def _score_batch(batch: list[dict], sub: dict, rules: dict) -> dict:
    base_url = (sub.get("base_url") or "").rstrip("/")
    model = sub.get("model") or ""
    api_key = os.environ.get(sub.get("api_key_env") or "LLM_API_KEY", "")
    if not (base_url and model and api_key):
        log.warning("OpenAI 兼容终筛缺少 base_url / model / Key，跳过")
        return {}

    categories = "、".join(c.get("name", "") for c in rules.get("categories") or [])
    system = INSTRUCTIONS.replace("{categories}", categories)
    body = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": "候选内容：\n" + json.dumps(
                [
                    {
                        "id": i["id"],
                        "title": i["title"],
                        "source": i["source"],
                        "snippet": (i.get("snippet") or "")[:400],
                        "published_at": i.get("published_at"),
                    }
                    for i in batch
                ],
                ensure_ascii=False,
            )},
        ],
    }
    try:
        resp = requests.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            data=json.dumps(body),
            timeout=int(sub.get("timeout_seconds", 120)),
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
    except Exception as exc:  # noqa: BLE001
        log.warning("OpenAI 兼容终筛失败: %s", exc)
        return {}

    data = _parse_json(content) or {}
    return {str(r["id"]): r for r in data.get("results") or [] if isinstance(r, dict) and r.get("id")}


def score(items: list[dict], cfg: dict, rules: dict) -> dict:
    sub = cfg.get("openai") or {}
    batch_size = max(1, int(cfg.get("batch_size", 15)))
    results: dict = {}
    total = (len(items) + batch_size - 1) // batch_size
    for index in range(total):
        batch = items[index * batch_size : (index + 1) * batch_size]
        log.info("终筛进度 %d/%d（%d 条）", index + 1, total, len(batch))
        results.update(_score_batch(batch, sub, rules))
    return results
