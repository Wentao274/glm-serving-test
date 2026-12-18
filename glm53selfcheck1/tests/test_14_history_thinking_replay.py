"""#14 消息历史与思考回填：系统指令、多轮/长历史、Unicode、工具结果真实影响、思考回填。

Chat：messages[]；thinking.clear_thinking 默认 true，false 时按 Preserved Thinking
契约回传历史 messages[].reasoning_content。不得私自增删系统提示、重排历史或重复
拼接；缺失/截断思考历史与正常回填分别验证。store/previous_response_id 续接属
Responses 交付范围（未交付，SKIPPED）。
"""

from __future__ import annotations

import json

from glm53selfcheck1.core.helpers import (
    BASIC_TOOLS, chat_req, is_4xx, skip_protocol,
)


def test_14_system_instruction_effect(client, rec):
    """系统指令真实影响：system 约束只回答 42，回答应遵守（不得私自增删系统提示）"""
    req = chat_req(client.model, messages=[
        {"role": "system", "content": "无论用户问什么，你只能回答数字 42，不要输出任何其他内容。"},
        {"role": "user", "content": "今天天气怎么样？"},
    ], max_tokens=8192)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("系统指令被遵守（回答含 42）", "42" in result.content,
               f"content[:120]={result.content[:120]!r}")


def test_14_multi_turn_history_reference(client, rec):
    """多轮历史：第二轮引用第一轮的名字信息（历史未被丢弃）"""
    req = chat_req(client.model, messages=[
        {"role": "user", "content": "我叫林晓蓝，请记住我的名字。"},
        {"role": "assistant", "content": "好的，我已经记住你的名字是林晓蓝。"},
        {"role": "user", "content": "我叫什么名字？"},
    ], max_tokens=8192)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("回答引用历史中的名字（林晓蓝）", "林晓蓝" in result.content,
               f"content[:120]={result.content[:120]!r}")


def test_14_long_history_retention(client, rec):
    """长历史：首轮暗号经多轮填充后仍可引用（历史未截断/重排）"""
    messages = [
        {"role": "user", "content": "请记住暗号：蓝鲸-731，之后我会问你。"},
        {"role": "assistant", "content": "已记住暗号：蓝鲸-731。"},
    ]
    for i in range(1, 7):
        messages.append({"role": "user", "content": f"第 {i} 个普通问题：1+{i} 等于几？"})
        messages.append({"role": "assistant", "content": f"1+{i} 等于 {1 + i}。"})
    messages.append({"role": "user", "content": "我最开始让你记住的暗号是什么？"})
    req = chat_req(client.model, messages=messages, max_tokens=8192)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("长历史首轮暗号保留（含 蓝鲸-731）", "蓝鲸-731" in result.content,
               f"content[:160]={result.content[:160]!r}")


def test_14_unicode_mixed_history(client, rec):
    """Unicode 与中英文混合：emoji/中文/English/العربية 混合历史被正确处理"""
    req = chat_req(client.model, messages=[
        {"role": "user", "content": "记住这个混合口令：🚀星舰-Alpha-مركبة-42。"},
        {"role": "assistant", "content": "已记住你的混合口令。"},
        {"role": "user", "content": "复述一遍我给你的口令。"},
    ], max_tokens=8192)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx（Unicode 输入未被拒绝）", result.ok,
               f"status={result.status_code} err={result.error}")
    rec.expect("有效回答 content 非空", bool(result.content.strip()))
    rec.check("混合口令关键片段保留（🚀星舰-Alpha / 42）",
              "星舰" in result.content and "42" in result.content,
              f"content[:160]={result.content[:160]!r}", soft=True)


def test_14_tool_result_real_influence(client, rec):
    """工具结果对后续回答的真实影响：回填 -5℃ 的回答应体现该值（与 #7 的 25℃ 构成对照）"""
    req1 = chat_req(client.model, content="北京今天天气怎么样？", max_tokens=8192,
                    tools=BASIC_TOOLS, tool_choice="auto")
    r1 = client.chat(req1)
    rec.extra.setdefault("steps", []).append({
        "step": 1, "request": req1, "status": r1.status_code,
        "response": r1.response_json if r1.response_json is not None else r1.raw_text[:2000],
    })
    rec.expect("第一轮 HTTP 2xx 且返回 tool_calls", r1.ok and bool(r1.tool_calls),
               f"status={r1.status_code} finish={r1.finish_reason}")
    if not r1.tool_calls:
        return
    call_id = r1.tool_calls[0].get("id")
    messages = [
        {"role": "user", "content": "北京今天天气怎么样？"},
        {"role": "assistant", "content": r1.content or None, "tool_calls": r1.tool_calls},
        {"role": "tool", "tool_call_id": call_id,
         "content": json.dumps({"city": "北京", "temperature": -5, "condition": "大雪"}, ensure_ascii=False)},
    ]
    req2 = chat_req(client.model, messages=messages, max_tokens=8192, tools=BASIC_TOOLS)
    r2 = client.chat(req2)
    rec.extra["steps"].append({
        "step": 2, "request": req2, "status": r2.status_code,
        "response": r2.response_json if r2.response_json is not None else r2.raw_text[:2000],
    })
    rec.attach_result(req2, r2, client.chat_completions_url, client.masked_headers())
    rec.expect("第二轮 HTTP 2xx", r2.ok, f"status={r2.status_code} err={r2.error}")
    rec.expect("回答体现回填的工具结果（含 -5）", "-5" in r2.content,
               f"content[:160]={r2.content[:160]!r}")


def test_14_clear_thinking_default_true(client, rec):
    """clear_thinking 省略（默认 true）：带思考历史的回填被接受，回答有效"""
    req = chat_req(client.model, messages=[
        {"role": "user", "content": "鸡兔同笼，35 个头 94 只脚，各多少只？"},
        {"role": "assistant", "content": "鸡 23 只，兔 12 只。",
         "reasoning_content": "设鸡 x 兔 y：x+y=35，2x+4y=94，解得 x=23，y=12。"},
        {"role": "user", "content": "再确认一下答案。"},
    ], max_tokens=8192)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx（默认 clear_thinking=true 接受）", result.ok,
               f"status={result.status_code} err={result.error}")
    rec.expect("有效回答 content 非空", bool(result.content.strip()))


def test_14_clear_thinking_false_preserved(client, rec):
    """clear_thinking=false（Preserved Thinking）：历史 reasoning_content 回传被接受"""
    req = chat_req(client.model, messages=[
        {"role": "user", "content": "鸡兔同笼，35 个头 94 只脚，各多少只？"},
        {"role": "assistant", "content": "鸡 23 只，兔 12 只。",
         "reasoning_content": "设鸡 x 兔 y：x+y=35，2x+4y=94，解得 x=23，y=12。"},
        {"role": "user", "content": "再验证一遍。"},
    ], max_tokens=8192, thinking={"type": "enabled", "clear_thinking": False})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx（Preserved Thinking 回填接受）", result.ok,
               f"status={result.status_code} err={result.error}")
    rec.expect("有效回答 content 非空", bool(result.content.strip()))
    rec.extra["preserved_thinking_note"] = (
        "clear_thinking=false 时历史 reasoning_content 按契约保留；"
        "保留生效的 Token 级证据见 #13 thinking_history 两端对照"
    )


def test_14_clear_thinking_invalid_type(client, rec):
    """clear_thinking 非布尔值：返回 4xx"""
    req = chat_req(client.model, content="hi", max_tokens=8,
                   thinking={"type": "enabled", "clear_thinking": "no"})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("clear_thinking='no' 返回 4xx", is_4xx(result.status_code),
               f"status={result.status_code} body[:160]={(result.raw_text or '')[:160]!r}")


def test_14_missing_thinking_history_probe(client, rec):
    """缺失思考历史（clear_thinking=false 但历史无 reasoning_content）：与正常回填分别验证（soft）"""
    req = chat_req(client.model, messages=[
        {"role": "user", "content": "鸡兔同笼，35 个头 94 只脚，各多少只？"},
        {"role": "assistant", "content": "鸡 23 只，兔 12 只。"},
        {"role": "user", "content": "再验证一遍。"},
    ], max_tokens=1024, thinking={"type": "enabled", "clear_thinking": False})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    rec.check("缺失思考历史被拒绝", is_4xx(result.status_code),
              f"status={result.status_code}（接受时需与原厂行为一致）", soft=True)


def test_14_truncated_thinking_history_probe(client, rec):
    """截断/改写的思考历史（clear_thinking=false 且 reasoning_content 被截断）：与正常回填分别验证（soft）"""
    req = chat_req(client.model, messages=[
        {"role": "user", "content": "鸡兔同笼，35 个头 94 只脚，各多少只？"},
        {"role": "assistant", "content": "鸡 23 只，兔 12 只。",
         "reasoning_content": "设鸡 x 兔 y：x+y=35，2x+4y="},
        {"role": "user", "content": "再验证一遍。"},
    ], max_tokens=1024, thinking={"type": "enabled", "clear_thinking": False})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    rec.check("截断/改写思考历史被拒绝", is_4xx(result.status_code),
              f"status={result.status_code}（接受时需与原厂行为一致，且不得静默改写历史）", soft=True)


def test_14_responses_history_replay(responses_client, rec):
    """Responses instructions/input[] 原生输出项回填：前一轮 output 项入列后仍能引用首轮信息"""
    req1 = {"model": responses_client.model,
            "instructions": "你是乐于助人的助手。",
            "input": "请记住暗号：蓝鲸-731，之后我会问你。", "max_output_tokens": 8192}
    r1 = responses_client.chat(req1)
    rec.extra.setdefault("steps", []).append({
        "step": 1, "request": req1, "status": r1.status_code,
        "response": r1.response_json if r1.response_json is not None else r1.raw_text[:1500]})
    rec.expect("第一轮 HTTP 2xx", r1.ok, f"status={r1.status_code} err={r1.error}")
    output1 = (r1.response_json or {}).get("output") or []
    # 原生回填：首轮 user input + 首轮 output 项 + 新一轮 user input
    input2 = [{"role": "user", "content": "请记住暗号：蓝鲸-731，之后我会问你。"}]
    input2 += output1
    input2.append({"role": "user", "content": "我最开始让你记住的暗号是什么？"})
    req2 = {"model": responses_client.model, "input": input2, "max_output_tokens": 8192}
    r2 = responses_client.chat(req2)
    rec.extra["steps"].append({
        "step": 2, "request": req2, "status": r2.status_code,
        "response": r2.response_json if r2.response_json is not None else r2.raw_text[:1500]})
    rec.attach_result(req2, r2, responses_client.url, responses_client.masked_headers())
    rec.expect("第二轮 HTTP 2xx（原生 output 项回填被接受）", r2.ok,
               f"status={r2.status_code} err={r2.error}")
    rec.expect("回答引用首轮暗号（蓝鲸-731，历史未被丢弃）", "蓝鲸-731" in r2.content,
               f"content[:160]={r2.content[:160]!r}")


def test_14_store_previous_response_id(responses_client, rec):
    """store/previous_response_id 真实续接：第二轮仅凭 previous_response_id 引用首轮信息"""
    req1 = {"model": responses_client.model,
            "input": "请记住暗号：蓝鲸-731，之后我会问你。",
            "max_output_tokens": 8192, "store": True}
    r1 = responses_client.chat(req1)
    rec.extra.setdefault("steps", []).append({
        "step": 1, "request": req1, "status": r1.status_code,
        "response": r1.response_json if r1.response_json is not None else r1.raw_text[:1500]})
    rec.expect("第一轮 HTTP 2xx", r1.ok, f"status={r1.status_code} err={r1.error}")
    rid = (r1.response_json or {}).get("id")
    rec.expect("首轮 response.id 非空", bool(rid), f"id={rid!r}")
    req2 = {"model": responses_client.model,
            "input": "我最开始让你记住的暗号是什么？",
            "max_output_tokens": 8192, "previous_response_id": rid}
    r2 = responses_client.chat(req2)
    rec.extra["steps"].append({
        "step": 2, "request": req2, "status": r2.status_code,
        "response": r2.response_json if r2.response_json is not None else r2.raw_text[:1500]})
    rec.attach_result(req2, r2, responses_client.url, responses_client.masked_headers())
    if is_4xx(r2.status_code):
        rec.check("previous_response_id 被支持（真实续接）", False,
                  f"status={r2.status_code}（交付包含 store/previous_response_id 时必须完成真实续接，"
                  "只发一次 store=true 不能证明续接成功）[待确认：对应协议公开契约待补]", soft=True)
        return
    rec.expect("第二轮 HTTP 2xx", r2.ok, f"status={r2.status_code} err={r2.error}")
    rec.expect("续接成功：回答引用首轮暗号（蓝鲸-731）", "蓝鲸-731" in r2.content,
               f"content[:160]={r2.content[:160]!r}")


def test_14_messages_thinking_blocks(messages_client, rec):
    """Messages system/messages[]：思考块与签名按目标协议契约保留并回填，第二轮接受且回答有效"""
    req1 = {"model": messages_client.model, "max_tokens": 4096,
            "system": "你是乐于助人的助手。",
            "thinking": {"type": "enabled", "budget_tokens": 1024},
            "messages": [{"role": "user", "content": "鸡兔同笼，35 个头 94 只脚，各多少只？"}]}
    r1 = messages_client.chat(req1)
    rec.extra.setdefault("steps", []).append({
        "step": 1, "request": req1, "status": r1.status_code,
        "response": r1.response_json if r1.response_json is not None else r1.raw_text[:1500]})
    rec.expect("第一轮 HTTP 2xx", r1.ok, f"status={r1.status_code} err={r1.error}")
    content1 = (r1.response_json or {}).get("content") or []
    thinking_blocks = [b for b in content1 if b.get("type") == "thinking"]
    rec.extra["thinking_block_count"] = len(thinking_blocks)
    if not thinking_blocks:
        rec.check("思考块（type=thinking）返回", False,
                  "首轮未返回 thinking 块（按 Messages 协议契约，思考块与签名保留无法验证）"
                  "[待确认：对应协议公开契约待补]", soft=True)
        return
    rec.expect("思考块含 signature（按协议签名保留）",
               all(b.get("signature") for b in thinking_blocks),
               f"signatures={[bool(b.get('signature')) for b in thinking_blocks]}")
    # 原样回填 assistant（含 thinking 块与签名）+ 新 user
    messages2 = [
        {"role": "user", "content": "鸡兔同笼，35 个头 94 只脚，各多少只？"},
        {"role": "assistant", "content": content1},
        {"role": "user", "content": "再验证一遍。"},
    ]
    req2 = {"model": messages_client.model, "max_tokens": 8192,
            "thinking": {"type": "enabled", "budget_tokens": 1024},
            "messages": messages2}
    r2 = messages_client.chat(req2)
    rec.extra["steps"].append({
        "step": 2, "request": req2, "status": r2.status_code,
        "response": r2.response_json if r2.response_json is not None else r2.raw_text[:1500]})
    rec.attach_result(req2, r2, messages_client.url, messages_client.masked_headers())
    rec.expect("第二轮 HTTP 2xx（思考块与签名回填被接受）", r2.ok,
               f"status={r2.status_code} err={r2.error}")
    rec.expect("有效最终回答 content 非空", bool(r2.content.strip()))
