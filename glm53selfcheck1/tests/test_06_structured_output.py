"""#6 结构化输出：response_format.type=text/json_object 契约验证与 json_schema 接受性探针。

JSON mode 必须可解析、字段与业务语义正确，覆盖思考、工具和流式组合；
json_schema / tools[].function.strict 按公开契约区分支持验证与接受性探针（soft）；
Messages 不直接套用 Chat 的 response_format（未交付，SKIPPED）。
"""

from __future__ import annotations

import json

from glm53selfcheck1.core.helpers import (
    BASIC_TOOLS, chat_req, is_4xx, parse_json_content, skip_protocol,
)

_JSON_Q = '请用 JSON 回答，对象包含 name（字符串，值为 "glm"）和 age（整数，值为 3）两个字段，不要输出其他内容。'


def test_06_response_format_text(client, rec):
    """response_format.type=text（声明值）：普通文本回答"""
    req = chat_req(client.model, content="用一句话介绍你自己。", max_tokens=8192,
                   response_format={"type": "text"})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("content 非空", bool(result.content.strip()))


def test_06_json_object_semantics(client, rec):
    """json_object：可解析 JSON 且字段与业务语义正确（name 字符串/age 整数）"""
    req = chat_req(client.model, content=_JSON_Q, max_tokens=8192,
                   response_format={"type": "json_object"})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    obj, err = parse_json_content(result.content)
    rec.expect("content 为可解析 JSON 对象", isinstance(obj, dict),
               f"err={err} content[:200]={result.content[:200]!r}")
    if isinstance(obj, dict):
        rec.expect("name 字段为字符串", isinstance(obj.get("name"), str), f"obj={obj}")
        rec.expect("age 字段为整数", isinstance(obj.get("age"), int) and not isinstance(obj.get("age"), bool),
                   f"obj={obj}")


def test_06_json_object_with_thinking(client, rec):
    """json_object + 思考组合：思考可见且最终 content 仍可解析为 JSON"""
    req = chat_req(client.model, content=_JSON_Q, max_tokens=4096,
                   response_format={"type": "json_object"}, thinking={"type": "enabled"})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("思考内容 reasoning_content 非空", bool(result.reasoning_content.strip()),
               f"reasoning_len={len(result.reasoning_content)}")
    obj, err = parse_json_content(result.content)
    rec.expect("思考组合下 content 仍为可解析 JSON", isinstance(obj, dict),
               f"err={err} content[:200]={result.content[:200]!r}")


def test_06_json_object_stream(client, rec):
    """json_object + 流式组合：增量拼接后的完整 content 可解析为 JSON"""
    req = chat_req(client.model, content=_JSON_Q, max_tokens=4096,
                   response_format={"type": "json_object"}, stream=True)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("流正常终结（[DONE]）", "data: [DONE]" in (result.raw_text or ""), "未见 [DONE]")
    obj, err = parse_json_content(result.content)
    rec.expect("流式拼接 content 为可解析 JSON", isinstance(obj, dict),
               f"err={err} content[:200]={result.content[:200]!r}")


def test_06_json_object_with_tools(client, rec):
    """json_object + 工具组合：不调用工具时 content 可解析；走工具调用则结构合法（组合行为记录）"""
    req = chat_req(client.model,
                   content="不要调用任何工具。" + _JSON_Q, max_tokens=4096,
                   response_format={"type": "json_object"}, tools=BASIC_TOOLS, tool_choice="auto")
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    if result.tool_calls:
        rec.check("json+工具组合下未走工具调用", False,
                  f"模型选择调用工具: {result.tool_calls[0].get('function', {}).get('name')}", soft=True)
        return
    obj, err = parse_json_content(result.content)
    rec.expect("json+工具组合下 content 可解析", isinstance(obj, dict),
               f"err={err} content[:200]={result.content[:200]!r}")


def test_06_json_schema_probe(client, rec):
    """json_schema（接受性探针）：支持时校验必填/类型/枚举/嵌套/额外字段；不支持 soft 记录"""
    schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "person",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "age": {"type": "integer"},
                    "gender": {"type": "string", "enum": ["male", "female"]},
                    "address": {
                        "type": "object",
                        "properties": {"city": {"type": "string"}, "zip": {"type": "string"}},
                        "required": ["city"],
                    },
                },
                "required": ["name", "age", "gender", "address"],
                "additionalProperties": False,
            },
        },
    }
    req = chat_req(client.model, content="生成一个虚构人物的信息（含地址城市），只输出 JSON。",
                   max_tokens=4096, response_format=schema)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    if is_4xx(result.status_code):
        rec.check("json_schema 被支持", False,
                  f"端点拒绝 json_schema（status={result.status_code}）[待确认：原厂资料已列出，供应商契约待补]",
                  soft=True)
        return
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    obj, err = parse_json_content(result.content)
    if not isinstance(obj, dict):
        rec.check("json_schema 输出可解析且符合 schema", False,
                  f"返回 200 但输出非 JSON（err={err}），按接受性探针记录，需确认交付是否承诺 Schema 支持", soft=True)
        return
    problems = []
    for k in ("name", "age", "gender", "address"):
        if k not in obj:
            problems.append(f"缺必填 {k}")
    if "age" in obj and (not isinstance(obj["age"], int) or isinstance(obj["age"], bool)):
        problems.append("age 非整数")
    if obj.get("gender") not in ("male", "female"):
        problems.append(f"gender 非枚举值: {obj.get('gender')!r}")
    addr = obj.get("address")
    if not isinstance(addr, dict) or "city" not in addr:
        problems.append("address 嵌套缺 city")
    extra = set(obj) - {"name", "age", "gender", "address"}
    if extra:
        problems.append(f"额外字段 {sorted(extra)}")
    rec.check("json_schema 全要素符合（必填/类型/枚举/嵌套/额外字段）", not problems,
              "; ".join(problems) if problems else "全部符合", soft=bool(problems))
    rec.extra["schema_validation"] = {"problems": problems, "parsed": obj}


def test_06_invalid_schema_probe(client, rec):
    """非法 Schema：按原厂行为处理（拒绝或忽略，soft 记录原始响应）"""
    bad_schema = {"type": "json_schema", "json_schema": {"name": "bad", "schema": {"type": "not-a-type"}}}
    req = chat_req(client.model, content=_JSON_Q, max_tokens=512, response_format=bad_schema)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx，非 5xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    rec.check("非法 Schema 被拒绝", is_4xx(result.status_code),
              f"status={result.status_code}（接受时需与原厂行为一致）", soft=True)


def test_06_function_strict_probe(client, rec):
    """tools[].function.strict（接受性探针）：不无条件要求支持，记录接受/拒绝与调用结构"""
    import copy
    tools = copy.deepcopy(BASIC_TOOLS)
    tools[0]["function"]["strict"] = True
    req = chat_req(client.model, content="北京今天天气怎么样？", max_tokens=8192,
                   tools=tools, tool_choice="auto")
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    if is_4xx(result.status_code):
        rec.check("function.strict 被接受", False,
                  f"status={result.status_code}（未声明字段，接受性对照）[待确认：供应商契约待补]", soft=True)
        return
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    if result.tool_calls:
        from glm53selfcheck1.core.helpers import valid_tool_calls
        ok, msg = valid_tool_calls(result.tool_calls)
        rec.expect("strict 探针下 tool_calls 结构合法", ok, msg)


def test_06_messages_not_apply_chat_format(messages_client, rec):
    """Messages 不直接套用 Chat 的 response_format：携带该字段仅作接受性对照，输出仍按原生 content[] 结构"""
    req = {"model": messages_client.model, "max_tokens": 8192,
           "response_format": {"type": "json_object"},
           "messages": [{"role": "user", "content": "用一句话介绍你自己。"}]}
    result = messages_client.chat(req)
    rec.attach_result(req, result, messages_client.url, messages_client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx，按 Messages 协议契约处理未知字段）",
               result.ok or is_4xx(result.status_code), f"status={result.status_code}")
    if result.ok:
        body = result.response_json or {}
        content = body.get("content") or []
        rec.expect("输出仍为 Messages 原生 content[] 结构（含 type=text 块，不套用 Chat JSON mode）",
                   isinstance(content, list)
                   and any(b.get("type") == "text" for b in content),
                   f"content[:2]={content[:2]}")
        rec.extra["note"] = "Messages 无 response_format 契约；携带该字段不代表启用 JSON mode"
    else:
        rec.check("response_format 字段被接受", False,
                  f"status={result.status_code}（拒绝未知字段按 Messages 协议契约处理）", soft=True)


def test_06_responses_text_format(responses_client, rec):
    """Responses text.format=json_object：支持时 output_text 可解析；不支持按接受性探针记录"""
    req = {"model": responses_client.model,
           "input": '请用 JSON 回答，对象包含 name（字符串，值为 "glm"）和 age（整数，值为 3）两个字段，不要输出其他内容。',
           "max_output_tokens": 8192,
           "text": {"format": {"type": "json_object"}}}
    result = responses_client.chat(req)
    rec.attach_result(req, result, responses_client.url, responses_client.masked_headers())
    if is_4xx(result.status_code):
        rec.check("Responses text.format=json_object 被支持", False,
                  f"status={result.status_code}（按该接口公开契约区分支持验证与接受性探针）[待确认：对应协议公开契约待补]",
                  soft=True)
        return
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    obj, err = parse_json_content(result.content)
    rec.expect("text.format=json_object 输出为可解析 JSON 对象", isinstance(obj, dict),
               f"err={err} content[:200]={result.content[:200]!r}")
    if isinstance(obj, dict):
        rec.expect("name 字段为字符串", isinstance(obj.get("name"), str), f"obj={obj}")
        rec.expect("age 字段为整数", isinstance(obj.get("age"), int) and not isinstance(obj.get("age"), bool),
                   f"obj={obj}")
