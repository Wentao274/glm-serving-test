"""#10 可观测性与复现证据：可追溯标识、请求侧 request_id/user_id 长度契约。

请求侧标识（request_id 6–64 字符、user_id 6–128 字符）与服务端响应标识不能混为
一谈，不要求两端 ID 相同；响应头/响应体位置明确记录。逐 case 的脱敏请求、HTTP、
返回内容、原生 usage、完整错误、流式终态与多步证据由本报告统一承载。
"""

from __future__ import annotations

import uuid

from glm53selfcheck1.core.helpers import chat_req, is_4xx


def _trace_hits(result) -> list[str]:
    hits = []
    body = result.response_json or {}
    if body.get("id"):
        hits.append(f"body:id={body['id']}")
    headers = {k.lower(): v for k, v in (result.response_headers or {}).items()}
    for key in headers:
        if "trace" in key or ("request" in key and "id" in key):
            hits.append(f"header:{key}={headers[key]}")
    return hits


def test_10_response_body_id(client, rec):
    """服务端响应标识：响应体含非空 id（可用于问题追溯）"""
    req = chat_req(client.model, content="Say OK and nothing else.", max_tokens=64)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rid = (result.response_json or {}).get("id")
    rec.expect("响应体含非空 id", bool(rid), f"id={rid!r}")
    rec.extra["server_side_id"] = rid


def test_10_response_trace_header(client, rec):
    """响应头追溯标识：记录命中位置（soft，供日志关联核对）"""
    req = chat_req(client.model, content="Say OK and nothing else.", max_tokens=64)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    hits = _trace_hits(result)
    rec.extra["trace_id_hits"] = hits
    rec.check("发现可追溯标识（body id 或 header request/trace id）", bool(hits),
              f"命中={hits or '无'}", soft=True)


def test_10_request_id_accepted(client, rec):
    """请求侧 request_id（6–64 字符）：合法值接受；记录回显位置（不要求两端 ID 相同）"""
    rid = f"gst-{uuid.uuid4().hex[:16]}"
    req = chat_req(client.model, content="Say OK and nothing else.", max_tokens=64, request_id=rid)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("合法 request_id HTTP 2xx", result.ok,
               f"status={result.status_code} err={result.error}")
    rec.expect("请求侧标识有效长度（6–64）", 6 <= len(rid) <= 64, f"len={len(rid)}")
    body = result.response_json or {}
    headers = {k.lower(): v for k, v in (result.response_headers or {}).items()}
    echoed = [f"body:{k}={v}" for k, v in body.items() if isinstance(v, str) and v == rid]
    echoed += [f"header:{k}={v}" for k, v in headers.items() if v == rid]
    rec.extra["client_request_id"] = rid
    rec.extra["request_id_echo_locations"] = echoed
    rec.extra["server_side_id"] = body.get("id")
    rec.check("request_id 回显（位置记录，非必须）", bool(echoed),
              f"回显={echoed or '无'}（请求侧与服务端标识相互独立，不要求相同）", soft=True)


def test_10_request_id_too_short(client, rec):
    """request_id 长度越界（5 字符 < 6）：按给定契约拒绝 4xx"""
    req = chat_req(client.model, content="hi", max_tokens=8, request_id="ab123")
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("request_id 过短返回 4xx", is_4xx(result.status_code),
               f"status={result.status_code} body[:160]={(result.raw_text or '')[:160]!r}")


def test_10_request_id_too_long(client, rec):
    """request_id 长度越界（65 字符 > 64）：按给定契约拒绝 4xx"""
    req = chat_req(client.model, content="hi", max_tokens=8, request_id="r" * 65)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("request_id 过长返回 4xx", is_4xx(result.status_code),
               f"status={result.status_code} body[:160]={(result.raw_text or '')[:160]!r}")


def test_10_user_id_accepted(client, rec):
    """user_id（6–128 字符）：合法值接受"""
    uid = f"gst-user-{uuid.uuid4().hex[:8]}"
    req = chat_req(client.model, content="Say OK and nothing else.", max_tokens=64, user_id=uid)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("合法 user_id HTTP 2xx", result.ok,
               f"status={result.status_code} err={result.error}")
    rec.extra["user_id_len"] = len(uid)


def test_10_user_id_invalid_length(client, rec):
    """user_id 长度越界（5 字符 / 129 字符）：按给定契约拒绝 4xx"""
    for uid in ("u1234", "u" * 129):
        req = chat_req(client.model, content="hi", max_tokens=8, user_id=uid)
        result = client.chat(req)
        rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
        rec.expect(f"user_id 长度 {len(uid)} 返回 4xx", is_4xx(result.status_code),
                   f"status={result.status_code} body[:160]={(result.raw_text or '')[:160]!r}")
