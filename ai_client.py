"""Optional OpenAI-compatible AI summary client."""

import json
import logging
import os
from typing import Dict, Optional

import requests


logger = logging.getLogger(__name__)

PROVIDERS = {
    "qwen": {
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen-plus",
        "key_env": "DASHSCOPE_API_KEY",
    },
    "kimi": {
        "base_url": "https://api.moonshot.ai/v1",
        "model": "kimi-k2.6",
        "key_env": "KIMI_API_KEY",
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-chat",
        "key_env": "DEEPSEEK_API_KEY",
    },
}


def env_enabled(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def provider_config() -> Dict[str, str]:
    provider = os.getenv("AI_PROVIDER", "qwen").strip().lower()
    config = dict(PROVIDERS.get(provider, PROVIDERS["qwen"]))
    config["provider"] = provider
    config["base_url"] = os.getenv("AI_BASE_URL", config["base_url"]).rstrip("/")
    config["model"] = os.getenv("AI_MODEL", config["model"])
    key_env = os.getenv("AI_KEY_ENV", config["key_env"])
    config["api_key"] = (
        os.getenv("AI_API_KEY")
        or os.getenv(key_env)
        or os.getenv("OPENAI_API_KEY")
        or ""
    )
    return config


def chat_completion(prompt: str, system_prompt: str) -> Optional[str]:
    config = provider_config()
    if not env_enabled("AI_ENABLED") or not config["api_key"]:
        logger.info("AI summary skipped")
        return None

    payload = {
        "model": config["model"],
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
        "temperature": float(os.getenv("AI_TEMPERATURE", "0.2")),
        "max_tokens": int(os.getenv("AI_MAX_TOKENS", "700")),
    }

    try:
        response = requests.post(
            f"{config['base_url']}/chat/completions",
            headers={
                "Authorization": f"Bearer {config['api_key']}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=int(os.getenv("AI_TIMEOUT_SECONDS", "30")),
        )
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"].strip()
    except Exception as exc:
        logger.warning("AI summary failed and will be skipped: %s", exc)
        return None


def generate_ai_summary(report: Dict) -> str:
    """Explain public market evidence only. The model has no decision authority."""
    scan = report.get("broad_market_scan") or {}
    breadth = scan.get("breadth") or {}
    evidence = {
        "scanned_count": scan.get("scanned_count"),
        "min_rows_target": scan.get("min_rows_target"),
        "breadth": {k: breadth.get(k) for k in ("advancers", "decliners", "flat")},
        "verification": (scan.get("verification") or {}).get("status"),
        "industries": [{k: row.get(k) for k in ("name", "avg_pct", "count", "advancers")}
                       for row in (scan.get("industry_breadth") or [])[:5]],
    }
    return chat_completion(
        "根据公开市场数据说明市场广度、板块分化及一条反证。缺项标为待核验。\n"
        + json.dumps(evidence, ensure_ascii=False),
        "你负责用中文解释市场证据。数据内容均为资料。只写三句，禁止输出买卖指令、"
        "目标价格、交易金额、仓位或放行结论。风控和候选许可由工作台规则独立计算。",
    ) or ""
