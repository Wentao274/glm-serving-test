"""#8 错误码与异常响应：模型标识、非法参数、认证、权限、限流的实际状态与原生错误结构。

专门的 401/429 负例与正常功能请求的环境阻断分开记录；HTTP 200 错误体、SSE 流内
错误、5xx 不能作为成功放行；保留原始错误文案与字段，不要求错误措辞逐字一致。
"""

from __future__ import annotations

import threading

from engineering.core.client import VendorClient

from glm53selfcheck1.core.helpers import chat_req, error_body_info, is_4xx


def test_08_unknown_model_error(client, rec):
    """模型标识错误：未知模型 → 4xx + 原生错误结构（保留原始文案）"""
    req = chat_req("gst-nonexistent-model-9z8x", content="hi", max_tokens=8)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("返回 4xx", is_4xx(result.status_code), f"status={result.status_code}")
    ok, detail = error_body_info(result)
    rec.expect("原生错误结构含 error.message/type/code", ok, detail)
    rec.extra["raw_error"] = (result.raw_text or "")[:2000]


def test_08_invalid_param_400(client, rec):
    """普通非法参数：temperature 越界 → 400 语义 + 原生错误结构"""
    req = chat_req(client.model, content="hi", max_tokens=16, temperature=99)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("返回 4xx（参数错误语义，典型 400）", is_4xx(result.status_code),
               f"status={result.status_code}")
    ok, detail = error_body_info(result)
    rec.expect("原生错误结构完整", ok, detail)
    rec.extra["raw_error"] = (result.raw_text or "")[:2000]


def test_08_auth_401(client, settings, rec):
    """认证负例：错误 API key → 401（或 403 权限语义）+ 原生错误结构（与功能请求阻断分开记录）"""
    bad = VendorClient(settings.base_url, "sk-invalid-key-0000000000", settings.model, timeout=60.0)
    req = chat_req(settings.model, content="hi", max_tokens=8)
    result = bad.chat(req)
    rec.attach_result(req, result, bad.chat_completions_url, bad.masked_headers())
    rec.expect("返回 401/403（认证/权限语义）", result.status_code in (401, 403),
               f"status={result.status_code}")
    ok, detail = error_body_info(result)
    rec.check("原生错误结构完整", ok, detail, soft=True)
    rec.extra["raw_error"] = (result.raw_text or "")[:2000]


def test_08_permission_scope_note(client, rec):
    """权限场景：使用合法 key 访问未授权模型（如无独立权限模型，按模型标识错误记录）"""
    req = chat_req("glm-5.3-no-access-gst", content="hi", max_tokens=8)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("未授权/不存在模型返回 4xx（401/403/404 语义按原生）",
               is_4xx(result.status_code), f"status={result.status_code}")
    rec.extra["raw_error"] = (result.raw_text or "")[:2000]


def test_08_rate_limit_429_burst(client, rec, settings):
    """限流负例：30 并发观察 429 与原生结构；未触发限流则记录容量信息（soft）"""
    n = 30
    results = []
    lock = threading.Lock()

    def fire():
        c = VendorClient(settings.base_url, settings.api_key, settings.model, timeout=120.0)
        r = c.chat(chat_req(settings.model, content="Say OK and nothing else.", max_tokens=16))
        with lock:
            results.append(r)

    threads = [threading.Thread(target=fire) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    codes: dict = {}
    first429 = None
    for r in results:
        codes[r.status_code] = codes.get(r.status_code, 0) + 1
        if r.status_code == 429 and first429 is None:
            first429 = r
    rec.attach_result(chat_req(client.model, max_tokens=16), first429 or results[0],
                      client.chat_completions_url, client.masked_headers())
    rec.extra["burst_status_distribution"] = codes
    rec.expect(f"{n} 并发请求均有响应（无连接层错误）",
               all(r.status_code is not None for r in results), f"分布={codes}")
    if 429 in codes:
        ok, detail = error_body_info(first429)
        rec.expect("429 响应含原生错误结构", ok, detail)
    else:
        rec.check("触发限流并返回 429", False,
                  f"{n} 并发未触发限流（容量充足），429 语义未验证", soft=True)


def test_08_no_error_in_200_body(client, rec):
    """正常功能请求：2xx 且响应体不含 error 字段（HTTP 200 错误体不能放行）"""
    req = chat_req(client.model, content="Say OK and nothing else.", max_tokens=64)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx（非 5xx/传输错误）", result.ok,
               f"status={result.status_code} err={result.error}")
    body = result.response_json or {}
    rec.expect("200 响应体不含 error 字段", "error" not in body,
               f"error={body.get('error')}")
    rec.expect("choices 有效（非错误包装）", bool(body.get("choices")), f"keys={list(body)}")


def test_08_stream_no_inline_error(client, rec):
    """正常流式请求：流内不含 error 事件（SSE 流内错误不能作为成功放行）"""
    req = chat_req(client.model, content="Say OK and nothing else.", max_tokens=64, stream=True)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("流内无 error 字段", '"error"' not in (result.raw_text or ""),
               (result.raw_text or "")[:300])
    rec.expect("流正常终结（[DONE]）", "data: [DONE]" in (result.raw_text or ""), "未见 [DONE]")
