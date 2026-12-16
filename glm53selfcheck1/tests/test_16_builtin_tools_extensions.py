"""#16 内置工具与扩展能力：function 工具数量上限 128；内置搜索/检索/MCP 交付范围探针；
未声明扩展字段的接受性对照（不无条件要求支持）。

tools[].type=function/retrieval/web_search/mcp 为资料列出类型；内置搜索、检索与
MCP 涉及服务资源和权限，需确认实际交付范围（本模块为接受性探针，soft，不以函数
声明被接受代替端到端效果）。logprobs/n/seed/logit_bias/max_completion_tokens/
service_tier/parallel_tool_calls 等未声明字段列为契约待确认或接受性对照。
"""

from __future__ import annotations

import json

from glm53selfcheck1.core.helpers import chat_req, is_4xx


def _make_tools(n: int) -> list[dict]:
    return [{
        "type": "function",
        "function": {
            "name": f"gst_tool_{i:03d}",
            "description": f"第 {i} 个测试工具。",
            "parameters": {"type": "object", "properties": {"x": {"type": "string"}}},
        },
    } for i in range(n)]


def test_16_function_tools_128_accepted(client, rec):
    """function 工具数量上限 128：128 个工具定义的请求被接受"""
    req = chat_req(client.model, content="Say OK and nothing else.", max_tokens=64,
                   tools=_make_tools(128))
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("128 个 function 工具 HTTP 2xx", result.ok,
               f"status={result.status_code} err={result.error}")


def test_16_function_tools_129_rejected(client, rec):
    """function 工具数量超上限（129 > 128）：按声明上限拒绝 4xx"""
    req = chat_req(client.model, content="Say OK and nothing else.", max_tokens=8,
                   tools=_make_tools(129))
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("129 个 function 工具返回 4xx（上限 128）", is_4xx(result.status_code),
               f"status={result.status_code} body[:200]={(result.raw_text or '')[:200]!r}")


def test_16_web_search_probe(client, rec):
    """内置 web_search 工具探针：交付范围待确认，接受/拒绝与后续行为记录（soft）"""
    req = chat_req(client.model, content="今天有什么新闻？", max_tokens=512,
                   tools=[{"type": "web_search", "web_search": {}}])
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    rec.check("web_search 端到端调用证据", False,
              f"[待确认：内置搜索交付范围] status={result.status_code}；"
              "接受声明不等于端到端效果，若交付含内置搜索需补充专门功能证据", soft=True)
    rec.extra["tool_response_summary"] = {
        "finish_reason": result.finish_reason, "n_tool_calls": len(result.tool_calls),
        "content_head": result.content[:200],
    }


def test_16_retrieval_probe(client, rec):
    """内置 retrieval 工具探针：交付范围待确认（soft）"""
    req = chat_req(client.model, content="查询知识库中的产品说明。", max_tokens=512,
                   tools=[{"type": "retrieval", "retrieval": {"knowledge_id": "gst-probe"}}])
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    rec.check("retrieval 端到端调用证据", False,
              f"[待确认：检索交付范围与知识库资源] status={result.status_code}", soft=True)


def test_16_mcp_probe(client, rec):
    """内置 MCP 工具探针：交付范围待确认（soft）"""
    req = chat_req(client.model, content="列出可用工具。", max_tokens=512,
                   tools=[{"type": "mcp", "mcp": {"server_label": "gst-probe", "server_url": "https://example.com/mcp"}}])
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    rec.check("MCP 端到端调用证据", False,
              f"[待确认：MCP 交付范围与服务资源] status={result.status_code}", soft=True)


def test_16_logprobs_probe(client, rec):
    """logprobs/top_logprobs（未声明字段，接受性对照，soft）"""
    req = chat_req(client.model, content="Say OK and nothing else.", max_tokens=16,
                   logprobs=True, top_logprobs=3)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    body = result.response_json or {}
    has_lp = bool((body.get("choices") or [{}])[0].get("logprobs")) if body.get("choices") else False
    rec.extra["logprobs_returned"] = has_lp
    rec.check("logprobs 返回（未声明字段，接受性对照）", has_lp,
              f"status={result.status_code} logprobs_returned={has_lp}"
              "（未声明不等于已证实拒绝，需与原厂对照）", soft=True)


def test_16_n_seed_logit_bias_probe(client, rec):
    """n / seed / logit_bias（未声明字段，接受性对照，soft）"""
    req = chat_req(client.model, content="Say OK and nothing else.", max_tokens=16,
                   n=2, seed=42, logit_bias={"42": 1})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    n_choices = len((result.response_json or {}).get("choices") or [])
    rec.extra["n_choices"] = n_choices
    rec.check("n=2 生效（choices 数=2）", n_choices == 2,
              f"status={result.status_code} n_choices={n_choices}（未声明字段，接受性对照）", soft=True)


def test_16_misc_undeclared_fields_probe(client, rec):
    """max_completion_tokens / service_tier / parallel_tool_calls（未声明字段，接受性对照，soft）"""
    req = chat_req(client.model, content="Say OK and nothing else.", max_tokens=16,
                   max_completion_tokens=16, service_tier="default", parallel_tool_calls=True)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    rec.check("未声明字段被接受", result.ok,
              f"status={result.status_code}（接受/拒绝均需与原厂行为一致）[待确认：供应商契约待补]",
              soft=True)


def test_16_partial_fim_probe(client, rec):
    """Partial/FIM 扩展（未声明扩展，接受性对照，soft）：不无条件要求支持"""
    req = chat_req(client.model, messages=[
        {"role": "user", "content": "补全 Python 函数。"},
        {"role": "assistant", "content": "def add(a, b):\n    return"},
    ], max_tokens=32, partial=True, fim={"prefix": "def add(a, b):", "suffix": "return c"})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    rec.check("Partial/FIM 被支持", result.ok and "def" in (result.content or ""),
              f"status={result.status_code}[待确认：对应协议公开契约待补]"
              "（未声明不等于已证实拒绝；有单独交付承诺的扩展应补专门功能证据）", soft=True)


def test_16_responses_custom_tool(responses_client, rec):
    """Responses custom 工具扩展探针：接受性对照，不无条件要求支持"""
    req = {"model": responses_client.model,
           "input": "调用工具执行一段代码。",
           "max_output_tokens": 512,
           "tools": [{"type": "custom", "name": "code_exec", "description": "执行一段代码"}]}
    result = responses_client.chat(req)
    rec.attach_result(req, result, responses_client.url, responses_client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    rec.check("Responses custom 工具被支持", result.ok,
              f"status={result.status_code}[待确认：对应协议公开契约待补]"
              "（未声明不等于已证实拒绝；有单独交付承诺的扩展应补专门功能证据）", soft=True)
