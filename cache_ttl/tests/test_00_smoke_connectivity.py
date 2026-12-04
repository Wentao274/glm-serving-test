"""CACHE-00 前置冒烟：/models 连通、最小 chat 可用、usage 含 cached_tokens 字段。

冒烟不通过时，后续大 token 用例（CACHE-01/02/03）统一 skip，避免无效消耗。
"""

from __future__ import annotations


def test_cache_00_smoke_connectivity(client, rec, smoke_gate):
    """CACHE-00 前置冒烟：/models 连通、最小 chat 可用、usage 含 cached_tokens 字段"""
    j = {"case_no": "CACHE-00", "metric": "前置冒烟（连通性 / cached_tokens 字段）",
         "baseline": "—", "threshold": "—", "measured": "—", "met": False}
    rec.extra["baseline_judgment"] = j
    rec.extra["phases"] = [
        {
            "name": "GET /models",
            "latency_s": smoke_gate["models_latency_s"],
            "detail": f"HTTP {smoke_gate['models_status']}"
                      + (f"，error={smoke_gate['models_error']}" if smoke_gate["models_error"] else ""),
            "response": smoke_gate["models_body"],
        },
        {
            "name": "最小 chat（max_tokens=8）",
            "latency_s": smoke_gate["chat_latency_s"],
            "usage": smoke_gate["chat_usage"],
            "request": smoke_gate["chat_request"],
            "response": smoke_gate["chat_response"],
            "curl": smoke_gate["chat_curl"],
        },
    ]

    rec.expect("/models HTTP 200", smoke_gate["models_status"] == 200,
               f"status={smoke_gate['models_status']} err={smoke_gate['models_error']}")
    rec.expect("最小 chat HTTP 2xx", smoke_gate["chat_ok"],
               f"status={smoke_gate['chat_status']} err={smoke_gate['chat_error']}")
    j["measured"] = (f"/models={smoke_gate['models_status']}；chat={smoke_gate['chat_status']}；"
                     f"cached_tokens 字段={'有' if smoke_gate['has_cached_field'] else '无'}")
    rec.expect("usage 含 cached_tokens 字段（顶层或 prompt_tokens_details）",
               smoke_gate["has_cached_field"],
               f"usage={smoke_gate['chat_usage']}")
    j["met"] = True
