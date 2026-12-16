"""glm53selfcheck1 公共构造：请求体、工具定义、结构/错误/usage 校验辅助。

GLM-5.3 Chat 为常驻思考模型（契约仅 thinking.type=enabled），默认请求不显式
携带 thinking 字段（省略 = 默认 enabled），按需在用例中显式指定。
"""

from __future__ import annotations

import json

import pytest

# 未交付协议统一 skip 原因（文档：未交付协议须事前确认不适用，不能以其他协议结果替代）
PROTOCOL_NOT_DELIVERED = {
    "Responses": "Responses 协议未在本次交付范围内（须事前确认不适用；如交付须按原生契约另行验收，"
                 "不以 Chat 结果替代）",
    "Messages": "Messages 协议未在本次交付范围内（须事前确认不适用；如交付须按原生契约另行验收，"
                "不以 Chat 结果替代）",
}


def skip_protocol(protocol: str) -> None:
    pytest.skip(f"[待确认：对应协议公开契约待补] {PROTOCOL_NOT_DELIVERED[protocol]}")


def chat_req(model: str, content: str | None = None, messages: list | None = None,
             max_tokens: int = 64, stream: bool = False, **kw) -> dict:
    """Chat 请求构造：默认省略 thinking（常驻思考默认 enabled）。"""
    if messages is None:
        messages = [{"role": "user", "content": content if content is not None else "Say OK and nothing else."}]
    req = {"model": model, "messages": messages, "max_tokens": max_tokens}
    if stream:
        req["stream"] = True
        req["stream_options"] = {"include_usage": True}
    req.update(kw)
    return req


# --------------------------------------------------------------------- tools
WEATHER_TOOL = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "查询指定城市的天气。",
        "parameters": {
            "type": "object",
            "properties": {"city": {"type": "string", "description": "城市名"}},
            "required": ["city"],
        },
    },
}
STOCK_TOOL = {
    "type": "function",
    "function": {
        "name": "get_stock_price",
        "description": "查询指定股票代码的最新价格。",
        "parameters": {
            "type": "object",
            "properties": {"symbol": {"type": "string", "description": "股票代码"}},
            "required": ["symbol"],
        },
    },
}
CALC_TOOL = {
    "type": "function",
    "function": {
        "name": "add_numbers",
        "description": "计算两个整数的和。",
        "parameters": {
            "type": "object",
            "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
            "required": ["a", "b"],
        },
    },
}
BASIC_TOOLS = [WEATHER_TOOL, STOCK_TOOL]


def valid_tool_calls(tool_calls: list) -> tuple[bool, str]:
    """tool_calls 结构：type=function、name 非空、arguments 为合法 JSON。"""
    if not tool_calls:
        return False, "tool_calls 为空"
    for tc in tool_calls:
        if (tc or {}).get("type") not in (None, "function"):
            return False, f"type 非 function: {tc}"
        fn = (tc or {}).get("function") or {}
        if not fn.get("name"):
            return False, f"缺少 function.name: {tc}"
        args = fn.get("arguments", "")
        if isinstance(args, str) and args:
            try:
                json.loads(args)
            except json.JSONDecodeError as exc:
                return False, f"arguments 非合法 JSON: {exc}"
        if not (tc.get("id") or ""):
            return False, f"缺少调用 ID: {tc}"
    return True, ""


# --------------------------------------------------------------------- error
def error_body_info(result) -> tuple[bool, str]:
    """原生错误结构判定：保留原始错误文案，error 含 message/type/code 任一。"""
    body = result.raw_text or ""
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return False, f"错误响应非 JSON: {body[:200]!r}"
    err = data.get("error")
    if isinstance(err, dict) and (err.get("message") or err.get("type") or err.get("code")):
        return True, json.dumps(err, ensure_ascii=False)[:400]
    if isinstance(data.get("message"), str):
        return True, data["message"][:400]
    return False, body[:300]


def is_4xx(status: int | None) -> bool:
    return status is not None and 400 <= status < 500


# --------------------------------------------------------------------- usage
def get_cached_tokens(usage: dict) -> int | None:
    """GLM 缓存读取计量：优先 prompt_tokens_details.cached_tokens，兼容顶层。
    缺失返回 None（不把缺失记为 0）。"""
    if not isinstance(usage, dict):
        return None
    details = usage.get("prompt_tokens_details")
    if isinstance(details, dict):
        v = details.get("cached_tokens")
        if isinstance(v, int) and not isinstance(v, bool):
            return v
    v = usage.get("cached_tokens")
    if isinstance(v, int) and not isinstance(v, bool):
        return v
    return None


def cached_field_present(usage: dict) -> bool:
    """usage.prompt_tokens_details.cached_tokens 字段存在性（GLM 缓存读取契约位置）。"""
    if not isinstance(usage, dict):
        return False
    details = usage.get("prompt_tokens_details")
    if isinstance(details, dict) and "cached_tokens" in details:
        return True
    return "cached_tokens" in usage


def parse_json_content(content: str):
    """尝试解析 JSON 文本（容忍 ```json 代码围栏），返回 (obj, error)。"""
    text = (content or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        return json.loads(text), None
    except json.JSONDecodeError as exc:
        return None, str(exc)
