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
    ], max_tokens=512)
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
    ], max_tokens=512)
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
    req = chat_req(client.model, messages=messages, max_tokens=512)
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
    ], max_tokens=512)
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
    req1 = chat_req(client.model, content="北京今天天气怎么样？", max_tokens=2048,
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
    req2 = chat_req(client.model, messages=messages, max_tokens=2048, tools=BASIC_TOOLS)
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
    ], max_tokens=1024)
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
    ], max_tokens=2048, thinking={"type": "enabled", "clear_thinking": False})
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


def test_14_store_previous_response_id(client, rec):
    """store/previous_response_id 真实续接（Responses 交付范围，未交付 SKIPPED）"""
    skip_protocol("Responses")


def test_14_messages_thinking_blocks(client, rec):
    """Messages system/messages[]：思考块与签名按目标协议契约保留（未交付协议，SKIPPED）"""
    skip_protocol("Messages")
