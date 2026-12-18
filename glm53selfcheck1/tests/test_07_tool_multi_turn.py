"""#7 工具调用与多步闭环：tool_choice 仅声明 auto；真实调用 ID 回填完成依赖工具结果的最终回答。

覆盖无工具、单工具、多候选工具及模型主动选择；none/required/指定函数对象作为
契约对照（soft，不写成必须支持）；多步、错误结果、缺失结果与错误 ID 分别验证；
逐步保留请求响应，不能只看最后一步 HTTP。
"""

from __future__ import annotations

import json

from glm53selfcheck1.core.helpers import (
    BASIC_TOOLS, STOCK_TOOL, WEATHER_TOOL, chat_req, is_4xx, skip_protocol,
    valid_tool_calls,
)

_WEATHER_Q = "北京今天天气怎么样？"


def _first_tool_call(client, rec, content: str = _WEATHER_Q, max_tokens: int = 8192):
    """第一轮：触发工具调用并返回 (req, result)。失败由调用方断言。"""
    req = chat_req(client.model, content=content, max_tokens=max_tokens,
                   tools=BASIC_TOOLS, tool_choice="auto")
    result = client.chat(req)
    rec.extra.setdefault("steps", []).append({
        "step": 1, "request": req, "status": result.status_code,
        "response": result.response_json if result.response_json is not None else result.raw_text[:2000],
    })
    return req, result


def test_07_no_tools_plain_chat(client, rec):
    """无工具：普通请求不返回 tool_calls，正常文本回答"""
    req = chat_req(client.model, content="用一句话介绍你自己。", max_tokens=8192)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("无 tool_calls", not result.tool_calls, f"tool_calls={result.tool_calls}")
    rec.expect("content 非空", bool(result.content.strip()))


def test_07_single_tool_auto(client, rec):
    """单工具 + tool_choice=auto（唯一声明值）：type/function.name/arguments 结构合法"""
    req = chat_req(client.model, content=_WEATHER_Q, max_tokens=8192,
                   tools=[WEATHER_TOOL], tool_choice="auto")
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("finish_reason == tool_calls", result.finish_reason == "tool_calls",
               f"finish_reason={result.finish_reason}")
    ok, msg = valid_tool_calls(result.tool_calls)
    rec.expect("tool_calls 结构合法（type/id/name/arguments）", ok, msg)
    if result.tool_calls:
        tc = result.tool_calls[0]
        rec.expect("choices[].message.tool_calls[].type == function", tc.get("type") == "function",
                   f"type={tc.get('type')!r}")
        rec.expect("调用 get_weather", tc["function"]["name"] == "get_weather",
                   f"name={tc['function']['name']}")
        args = json.loads(tc["function"]["arguments"])
        rec.expect("arguments 含 city 参数且为字符串", isinstance(args.get("city"), str), f"args={args}")


def test_07_multi_candidate_auto_select(client, rec):
    """多候选工具：模型主动选择（股票问题应从 weather/stock 中选择正确工具）"""
    req = chat_req(client.model, content="帮我查一下 600519 的最新价格。", max_tokens=8192,
                   tools=BASIC_TOOLS, tool_choice="auto")
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("finish_reason == tool_calls", result.finish_reason == "tool_calls",
               f"finish_reason={result.finish_reason}")
    ok, msg = valid_tool_calls(result.tool_calls)
    rec.expect("tool_calls 结构合法", ok, msg)
    if result.tool_calls:
        name = result.tool_calls[0]["function"]["name"]
        rec.expect("主动选择了 get_stock_price", name == "get_stock_price", f"name={name}")


def test_07_tool_choice_none_contract_probe(client, rec):
    """tool_choice=none（契约对照，非必须支持）：接受时不得返回 tool_calls；拒绝按原厂记录"""
    req = chat_req(client.model, content=_WEATHER_Q, max_tokens=8192,
                   tools=BASIC_TOOLS, tool_choice="none")
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    if is_4xx(result.status_code):
        rec.check("tool_choice=none 被接受", False,
                  f"status={result.status_code}（未声明值，拒绝行为需与原厂一致）", soft=True)
        return
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.check("none 生效（无 tool_calls）", not result.tool_calls,
              f"tool_calls={result.tool_calls}（接受了 none 但仍调用工具，需对照原厂）",
              soft=bool(result.tool_calls))


def test_07_tool_choice_required_contract_probe(client, rec):
    """tool_choice=required（契约对照）：接受时应返回 tool_calls；拒绝按原厂记录"""
    req = chat_req(client.model, content=_WEATHER_Q, max_tokens=8192,
                   tools=BASIC_TOOLS, tool_choice="required")
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    if is_4xx(result.status_code):
        rec.check("tool_choice=required 被接受", False,
                  f"status={result.status_code}（未声明值，拒绝行为需与原厂一致）", soft=True)
        return
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    ok, msg = valid_tool_calls(result.tool_calls)
    rec.check("required 生效（返回合法 tool_calls）", ok, msg or "有 tool_calls",
              soft=not ok)


def test_07_tool_choice_named_function_contract_probe(client, rec):
    """tool_choice=指定函数对象（契约对照）：接受时应调用 get_weather"""
    req = chat_req(client.model, content=_WEATHER_Q, max_tokens=8192,
                   tools=BASIC_TOOLS,
                   tool_choice={"type": "function", "function": {"name": "get_weather"}})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    if is_4xx(result.status_code):
        rec.check("指定函数 tool_choice 被接受", False,
                  f"status={result.status_code}（未声明值，拒绝行为需与原厂一致）", soft=True)
        return
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    if result.tool_calls:
        name = result.tool_calls[0]["function"]["name"]
        rec.check("指定函数生效（调用 get_weather）", name == "get_weather", f"name={name}",
                  soft=name != "get_weather")
    else:
        rec.check("指定函数生效（返回 tool_calls）", False, "无 tool_calls", soft=True)


def test_07_multi_step_closed_loop(client, rec):
    """多步闭环：真实调用 ID 经 messages[].tool_call_id 回填，最终回答依赖工具结果（含 25）"""
    req1, r1 = _first_tool_call(client, rec)
    rec.expect("第一轮 HTTP 2xx", r1.ok, f"status={r1.status_code} err={r1.error}")
    rec.expect("第一轮返回 tool_calls", bool(r1.tool_calls), f"finish={r1.finish_reason}")
    if not r1.tool_calls:
        return
    tc = r1.tool_calls[0]
    call_id = tc.get("id")
    rec.expect("真实调用 ID 非空", bool(call_id), f"tc={tc}")
    tool_payload = json.dumps({"city": "北京", "temperature": 25, "condition": "晴"}, ensure_ascii=False)
    messages = [
        {"role": "user", "content": _WEATHER_Q},
        {"role": "assistant", "content": r1.content or None,
         "tool_calls": r1.tool_calls},
        {"role": "tool", "tool_call_id": call_id, "content": tool_payload},
    ]
    req2 = chat_req(client.model, messages=messages, max_tokens=8192,
                    tools=BASIC_TOOLS, tool_choice="auto")
    r2 = client.chat(req2)
    rec.extra["steps"].append({
        "step": 2, "request": req2, "status": r2.status_code,
        "response": r2.response_json if r2.response_json is not None else r2.raw_text[:2000],
    })
    rec.attach_result(req2, r2, client.chat_completions_url, client.masked_headers())
    rec.expect("第二轮 HTTP 2xx（tool_call_id 回填被接受）", r2.ok,
               f"status={r2.status_code} err={r2.error}")
    rec.expect("最终回答 content 非空", bool(r2.content.strip()), f"content[:100]={r2.content[:100]!r}")
    rec.expect("最终回答依赖工具结果（包含温度 25）", "25" in r2.content,
               f"content[:200]={r2.content[:200]!r}")


def test_07_error_tool_result(client, rec):
    """错误工具结果：回填错误信息，模型应给出有效回答而非异常"""
    req1, r1 = _first_tool_call(client, rec)
    rec.expect("第一轮 HTTP 2xx", r1.ok, f"status={r1.status_code}")
    if not r1.tool_calls:
        rec.expect("第一轮返回 tool_calls", False, "未返回 tool_calls，无法构造错误结果回填")
        return
    call_id = r1.tool_calls[0].get("id")
    messages = [
        {"role": "user", "content": _WEATHER_Q},
        {"role": "assistant", "content": r1.content or None, "tool_calls": r1.tool_calls},
        {"role": "tool", "tool_call_id": call_id,
         "content": json.dumps({"error": "天气服务暂时不可用，请稍后重试"}, ensure_ascii=False)},
    ]
    req2 = chat_req(client.model, messages=messages, max_tokens=8192, tools=BASIC_TOOLS)
    r2 = client.chat(req2)
    rec.extra["steps"].append({
        "step": 2, "request": req2, "status": r2.status_code,
        "response": r2.response_json if r2.response_json is not None else r2.raw_text[:2000],
    })
    rec.attach_result(req2, r2, client.chat_completions_url, client.masked_headers())
    rec.expect("错误结果回填后 HTTP 2xx", r2.ok, f"status={r2.status_code} err={r2.error}")
    rec.expect("模型给出有效回答", bool(r2.content.strip()), f"content[:100]={r2.content[:100]!r}")
    rec.check("回答体现错误信息（未编造正常天气）",
              any(k in r2.content for k in ("不可用", "无法", "错误", "重试", "抱歉", "失败")),
              f"content[:160]={r2.content[:160]!r}", soft=True)


def test_07_missing_tool_result(client, rec):
    """缺失工具结果：assistant 带 tool_calls 但未回填 tool 消息（结构不完整，按原厂行为记录）"""
    req1, r1 = _first_tool_call(client, rec)
    rec.expect("第一轮 HTTP 2xx", r1.ok, f"status={r1.status_code}")
    if not r1.tool_calls:
        rec.expect("第一轮返回 tool_calls", False, "未返回 tool_calls，无法构造缺失结果场景")
        return
    messages = [
        {"role": "user", "content": _WEATHER_Q},
        {"role": "assistant", "content": r1.content or None, "tool_calls": r1.tool_calls},
        {"role": "user", "content": "那上海呢？"},
    ]
    req2 = chat_req(client.model, messages=messages, max_tokens=512)
    r2 = client.chat(req2)
    rec.extra["steps"].append({
        "step": 2, "request": req2, "status": r2.status_code,
        "response": r2.response_json if r2.response_json is not None else r2.raw_text[:2000],
    })
    rec.attach_result(req2, r2, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx，非 5xx）", r2.ok or is_4xx(r2.status_code),
               f"status={r2.status_code}")
    rec.check("缺失工具结果被拒绝", is_4xx(r2.status_code),
              f"status={r2.status_code}（接受时需与原厂行为一致）", soft=True)


def test_07_wrong_tool_call_id(client, rec):
    """错误 ID：回填不匹配的 tool_call_id（按原厂行为记录，不统一改写错误）"""
    req1, r1 = _first_tool_call(client, rec)
    rec.expect("第一轮 HTTP 2xx", r1.ok, f"status={r1.status_code}")
    if not r1.tool_calls:
        rec.expect("第一轮返回 tool_calls", False, "未返回 tool_calls，无法构造错误 ID 场景")
        return
    messages = [
        {"role": "user", "content": _WEATHER_Q},
        {"role": "assistant", "content": r1.content or None, "tool_calls": r1.tool_calls},
        {"role": "tool", "tool_call_id": "gst-wrong-call-id-000", "content": '{"temperature": 25}'},
    ]
    req2 = chat_req(client.model, messages=messages, max_tokens=512)
    r2 = client.chat(req2)
    rec.extra["steps"].append({
        "step": 2, "request": req2, "status": r2.status_code,
        "response": r2.response_json if r2.response_json is not None else r2.raw_text[:2000],
    })
    rec.attach_result(req2, r2, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx，非 5xx）", r2.ok or is_4xx(r2.status_code),
               f"status={r2.status_code}")
    rec.check("错误 tool_call_id 被拒绝", is_4xx(r2.status_code),
              f"status={r2.status_code}（接受时需与原厂行为一致）", soft=True)


def test_07_responses_function_call(responses_client, rec):
    """Responses：output[].type=function_call（name/arguments/call_id），工具结果项回填完成最终回答"""
    tools = [{
        "type": "function", "name": "get_weather",
        "description": "查询指定城市的天气。",
        "parameters": WEATHER_TOOL["function"]["parameters"],
    }]
    req1 = {"model": responses_client.model, "input": _WEATHER_Q,
            "max_output_tokens": 8192, "tools": tools}
    r1 = responses_client.chat(req1)
    rec.extra.setdefault("steps", []).append({
        "step": 1, "request": req1, "status": r1.status_code,
        "response": r1.response_json if r1.response_json is not None else r1.raw_text[:2000]})
    rec.expect("第一轮 HTTP 2xx", r1.ok, f"status={r1.status_code} err={r1.error}")
    output = (r1.response_json or {}).get("output") or []
    fc = next((it for it in output if it.get("type") == "function_call"), None)
    rec.expect("output[] 含 type=function_call 项", fc is not None,
               f"output types={[it.get('type') for it in output]}")
    if fc is None:
        return
    rec.expect("function_call.name 为声明工具 get_weather", fc.get("name") == "get_weather",
               f"name={fc.get('name')!r}")
    rec.expect("call_id 非空", bool(fc.get("call_id") or fc.get("id")),
               f"call_id={fc.get('call_id')!r} id={fc.get('id')!r}")
    args = json.loads(fc.get("arguments") or "{}")
    rec.expect("arguments 为合法 JSON 且含 city", isinstance(args.get("city"), str), f"args={args}")

    # 工具结果项回填：function_call 项原样 + function_call_output（真实 call_id）
    call_id = fc.get("call_id") or fc.get("id")
    tool_output = json.dumps({"city": "北京", "temperature": 25, "condition": "晴"}, ensure_ascii=False)
    input2 = [{"role": "user", "content": _WEATHER_Q}, fc,
              {"type": "function_call_output", "call_id": call_id, "output": tool_output}]
    req2 = {"model": responses_client.model, "input": input2,
            "max_output_tokens": 8192, "tools": tools}
    r2 = responses_client.chat(req2)
    rec.extra["steps"].append({
        "step": 2, "request": req2, "status": r2.status_code,
        "response": r2.response_json if r2.response_json is not None else r2.raw_text[:2000]})
    rec.attach_result(req2, r2, responses_client.url, responses_client.masked_headers())
    rec.expect("第二轮 HTTP 2xx（function_call_output 回填被接受）", r2.ok,
               f"status={r2.status_code} err={r2.error}")
    rec.expect("最终回答 content 非空", bool(r2.content.strip()), f"content[:100]={r2.content[:100]!r}")
    rec.expect("最终回答依赖工具结果（包含温度 25）", "25" in r2.content,
               f"content[:200]={r2.content[:200]!r}")


def test_07_messages_tool_use(messages_client, rec):
    """Messages：content[].type=tool_use（id/name/input），tool_result 回填完成最终回答"""
    tools = [{
        "name": "get_weather", "description": "查询指定城市的天气。",
        "input_schema": WEATHER_TOOL["function"]["parameters"],
    }]
    req1 = {"model": messages_client.model, "max_tokens": 8192, "tools": tools,
            "messages": [{"role": "user", "content": _WEATHER_Q}]}
    r1 = messages_client.chat(req1)
    rec.extra.setdefault("steps", []).append({
        "step": 1, "request": req1, "status": r1.status_code,
        "response": r1.response_json if r1.response_json is not None else r1.raw_text[:2000]})
    rec.expect("第一轮 HTTP 2xx", r1.ok, f"status={r1.status_code} err={r1.error}")
    content1 = (r1.response_json or {}).get("content") or []
    tu = next((b for b in content1 if b.get("type") == "tool_use"), None)
    rec.expect("content[] 含 type=tool_use 块", tu is not None,
               f"block types={[b.get('type') for b in content1]}")
    if tu is None:
        return
    rec.expect("tool_use.name 为声明工具 get_weather", tu.get("name") == "get_weather",
               f"name={tu.get('name')!r}")
    rec.expect("tool_use.id 非空", bool(tu.get("id")), f"id={tu.get('id')!r}")
    rec.expect("tool_use.input 含 city 参数", isinstance((tu.get("input") or {}).get("city"), str),
               f"input={tu.get('input')}")
    rec.expect("stop_reason=tool_use（工具调用结束状态）",
               (r1.response_json or {}).get("stop_reason") == "tool_use",
               f"stop_reason={(r1.response_json or {}).get('stop_reason')!r}")

    # tool_result 回填（真实 tool_use_id；assistant 原样含 tool_use 块）
    tool_payload = json.dumps({"city": "北京", "temperature": 25, "condition": "晴"}, ensure_ascii=False)
    messages2 = [
        {"role": "user", "content": _WEATHER_Q},
        {"role": "assistant", "content": content1},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tu["id"], "content": tool_payload}]},
    ]
    req2 = {"model": messages_client.model, "max_tokens": 8192, "tools": tools, "messages": messages2}
    r2 = messages_client.chat(req2)
    rec.extra["steps"].append({
        "step": 2, "request": req2, "status": r2.status_code,
        "response": r2.response_json if r2.response_json is not None else r2.raw_text[:2000]})
    rec.attach_result(req2, r2, messages_client.url, messages_client.masked_headers())
    rec.expect("第二轮 HTTP 2xx（tool_result 回填被接受）", r2.ok,
               f"status={r2.status_code} err={r2.error}")
    rec.expect("最终回答 content 非空", bool(r2.content.strip()), f"content[:100]={r2.content[:100]!r}")
    rec.expect("最终回答依赖工具结果（包含温度 25）", "25" in r2.content,
               f"content[:200]={r2.content[:200]!r}")
