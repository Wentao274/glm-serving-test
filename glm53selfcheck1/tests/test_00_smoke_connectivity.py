"""前置冒烟（非验收条目）：/models 连通、最小 chat 可用、模型回显记录。"""

from __future__ import annotations

import json

from glm53selfcheck1.core.helpers import chat_req


def test_smoke_models_endpoint(client, rec):
    """GET /models 返回 200 且为 JSON 对象（记录实际模型清单）"""
    status, body, latency, error = client.get_models()
    rec.attach_raw("GET", client.models_url, client.masked_headers(), status, body, latency, error)
    rec.expect("GET /models 请求成功（无网络错误）", error is None, error or "")
    rec.expect("GET /models 返回 2xx", status is not None and 200 <= status < 300, f"status={status}")
    try:
        data = json.loads(body)
        ids = [m.get("id") for m in data.get("data", []) if isinstance(m, dict)]
    except json.JSONDecodeError:
        data, ids = None, []
    rec.expect("响应为 JSON 对象", isinstance(data, dict))
    rec.extra["models_returned"] = ids
    rec.extra["deployed_model_echo"] = client.model


def test_smoke_minimal_chat(client, rec):
    """最小 chat 请求返回 200，content/usage 结构完整且模型回显一致"""
    req = chat_req(client.model, max_tokens=1024)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("content 非空（有效最终回答）", bool(result.content.strip()),
               f"content={result.content[:80]!r}")
    rec.expect("usage 包含 prompt_tokens/completion_tokens",
               "prompt_tokens" in result.usage and "completion_tokens" in result.usage,
               f"usage={result.usage}")
    echoed = (result.response_json or {}).get("model")
    rec.expect("模型回显与请求一致", echoed == client.model,
               f"echo={echoed!r} request={client.model!r}")
    rec.extra["final_url"] = client.chat_completions_url
    rec.extra["model_echo"] = echoed
