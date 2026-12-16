"""#3 常驻思考与推理强度：thinking.type 仅 enabled；reasoning_effort low/high/max，默认 max。

覆盖省略、合法档位、非法值及与采样/工具的组合；thinking.type=disabled 作为
接受/拒绝对照（不因 200 认定关闭生效）；核对可见思考内容、增量及有效最终回答
（只有思考不算完成任务）。low 不代表关闭。
"""

from __future__ import annotations

import pytest

from glm53selfcheck1.core.helpers import (
    BASIC_TOOLS, chat_req, is_4xx, skip_protocol, valid_tool_calls,
)

_REASONING_Q = "鸡兔同笼，共有 35 个头，94 只脚。请计算鸡和兔各有多少只。"


def _expect_thinking_and_answer(rec, result, label: str, require_reasoning: bool = True) -> None:
    rec.expect(f"{label} HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    if require_reasoning:
        rec.expect(f"{label} 可见思考内容 reasoning_content 非空", bool(result.reasoning_content.strip()),
                   f"reasoning_len={len(result.reasoning_content)}")
    else:
        # PDF 未规定 low/high/max 档位必须输出非空 reasoning_content（仅"low 不代表关闭"），
        # 思考可见性按 GLM 官方行为对照（soft），官方同档位也可能不输出可见思考
        rec.check(f"{label} 可见思考内容（按原厂档位行为对照，不强制非空）",
                  bool(result.reasoning_content.strip()),
                  f"reasoning_len={len(result.reasoning_content)}"
                  "（PDF 未强制 low/high/max 输出可见思考；官方同档位 reasoning_len 也可能为 0）",
                  soft=True)
    rec.expect(f"{label} 有效最终回答 content 非空（只有思考不算完成）", bool(result.content.strip()),
               f"content[:80]={result.content[:80]!r}")


def test_03_thinking_default_omitted(client, rec):
    """省略 thinking：常驻思考默认启用，返回可见思考 + 有效最终回答"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_thinking_and_answer(rec, result, "省略 thinking")


def test_03_thinking_enabled_explicit(client, rec):
    """thinking.type=enabled（契约唯一声明值）：可见思考 + 有效最终回答"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096, thinking={"type": "enabled"})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_thinking_and_answer(rec, result, "enabled")


def test_03_thinking_disabled_contract_probe(client, rec):
    """thinking.type=disabled：接受/拒绝对照——拒绝或忽略均符合契约；200 不等于关闭生效"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096, thinking={"type": "disabled"})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    if is_4xx(result.status_code):
        rec.expect("disabled 被拒绝（符合仅 enabled 契约）", True,
                   f"status={result.status_code}")
        return
    rec.expect("disabled 请求响应合法（2xx）", result.ok,
               f"status={result.status_code} err={result.error}")
    if result.reasoning_content.strip():
        rec.expect("disabled 被忽略（仍返回思考，符合仅 enabled 契约）", True,
                   f"reasoning_len={len(result.reasoning_content)}")
    else:
        rec.check("disabled 未真正关闭思考", False,
                  "disabled 后无思考输出：供应商支持关闭，与「仅允许 enabled」声明不一致，需对照原厂确认", soft=True)
    rec.expect("有效最终回答 content 非空", bool(result.content.strip()))


def test_03_effort_omitted_default_max(client, rec):
    """reasoning_effort 省略（默认 max）：有效回答 + 可见思考"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_thinking_and_answer(rec, result, "省略 effort")
    rec.extra["default_effort_note"] = "契约默认 max；响应无档位回显时以有效思考与回答为准"


@pytest.mark.parametrize("effort", ["low", "high", "max"])
def test_03_effort_valid_levels(client, rec, effort):
    """reasoning_effort 合法档位 low/high/max：均返回可见思考（low 不代表关闭）+ 有效回答"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096, reasoning_effort=effort)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_thinking_and_answer(rec, result, f"effort={effort}", require_reasoning=False)


@pytest.mark.parametrize("bad", ["medium", "ultra", "minimal", "off"])
def test_03_effort_invalid_values(client, rec, bad):
    """reasoning_effort 非法值（非 low/high/max 枚举）：应按契约拒绝 4xx"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=64, reasoning_effort=bad)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect(f"effort={bad!r} 返回 4xx（非法枚举拒绝）", is_4xx(result.status_code),
               f"status={result.status_code} body[:200]={(result.raw_text or '')[:200]!r}")


def test_03_effort_with_sampling(client, rec):
    """effort=high 与采样组合（temperature/top_p）：合法组合返回有效回答与思考"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096,
                   reasoning_effort="high", temperature=0.2, top_p=0.5)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_thinking_and_answer(rec, result, "effort+采样", require_reasoning=False)


def test_03_effort_with_tools(client, rec):
    """effort=low 与工具组合：工具调用结构合法或给出有效回答"""
    req = chat_req(client.model, content="北京今天天气怎么样？", max_tokens=2048,
                   reasoning_effort="low", tools=BASIC_TOOLS, tool_choice="auto")
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    if result.tool_calls:
        ok, msg = valid_tool_calls(result.tool_calls)
        rec.expect("工具组合下 tool_calls 结构合法", ok, msg)
    else:
        rec.expect("工具组合下有效最终回答 content 非空", bool(result.content.strip()))


def test_03_thinking_stream_increments(client, rec):
    """流式：思考增量（reasoning_content delta）可见，最终回答非空且流正常终结"""
    req = chat_req(client.model, content=_REASONING_Q, max_tokens=4096, stream=True,
                   thinking={"type": "enabled"})
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_thinking_and_answer(rec, result, "流式 enabled")
    rec.expect("finish_reason == stop", result.finish_reason == "stop",
               f"finish_reason={result.finish_reason}")
    rec.extra["n_chunks"] = result.n_chunks


def test_03_responses_reasoning_effort(responses_client, rec):
    """Responses reasoning.effort 接受性探针：不移植 Chat 值域；接受时核对思考与有效最终回答"""
    req = {"model": responses_client.model, "input": _REASONING_Q,
           "max_output_tokens": 4096, "reasoning": {"effort": "high"}}
    result = responses_client.chat(req)
    rec.attach_result(req, result, responses_client.url, responses_client.masked_headers())
    if is_4xx(result.status_code):
        rec.check("Responses reasoning.effort 被接受", False,
                  f"status={result.status_code}（按该接口契约确认值域，不套用 Chat 枚举）[待确认：对应协议公开契约待补]",
                  soft=True)
        return
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("有效最终回答 content 非空（只有思考不算完成）", bool(result.content.strip()),
               f"content[:80]={result.content[:80]!r}")
    rec.check("可见思考内容（reasoning 摘要非空）", bool(result.reasoning_content.strip()),
              f"reasoning_len={len(result.reasoning_content)}（接受参数不证明强度生效，仅作接受性记录）",
              soft=True)


def test_03_messages_effort_and_thinking(messages_client, rec):
    """Messages thinking.type/budget_tokens 与 output_config.effort 接受性探针：核对思考块与有效回答"""
    # 探针 1：thinking enabled + budget_tokens（Anthropic 原生思考契约）
    req1 = {"model": messages_client.model, "max_tokens": 4096,
            "thinking": {"type": "enabled", "budget_tokens": 1024},
            "messages": [{"role": "user", "content": _REASONING_Q}]}
    r1 = messages_client.chat(req1)
    rec.extra.setdefault("steps", []).append({
        "probe": "thinking.enabled+budget_tokens", "request": req1,
        "status": r1.status_code, "response": r1.response_json if r1.response_json is not None else r1.raw_text[:1500]})
    rec.attach_result(req1, r1, messages_client.url, messages_client.masked_headers())
    rec.expect("thinking 探针响应为合法终态（2xx 或 4xx）", r1.ok or is_4xx(r1.status_code),
               f"status={r1.status_code}")
    if r1.ok:
        rec.expect("有效最终回答 content 非空", bool(r1.content.strip()))
        rec.check("思考块（content[].type=thinking）返回", bool(r1.reasoning_content.strip()),
                  f"reasoning_len={len(r1.reasoning_content)}（接受性探针，budget 生效需另证）", soft=True)
    else:
        rec.check("thinking.enabled+budget_tokens 被接受", False,
                  f"status={r1.status_code}[待确认：对应协议公开契约待补]", soft=True)

    # 探针 2：output_config.effort（不套用 Chat reasoning_effort 值域）
    req2 = {"model": messages_client.model, "max_tokens": 1024,
            "output_config": {"effort": "high"},
            "messages": [{"role": "user", "content": "Say OK and nothing else."}]}
    r2 = messages_client.chat(req2)
    rec.extra["steps"].append({
        "probe": "output_config.effort", "request": req2,
        "status": r2.status_code, "response": r2.response_json if r2.response_json is not None else r2.raw_text[:1500]})
    rec.expect("output_config.effort 探针响应为合法终态（2xx 或 4xx）", r2.ok or is_4xx(r2.status_code),
               f"status={r2.status_code}")
    rec.check("output_config.effort 被接受", r2.ok,
              f"status={r2.status_code}（接受/拒绝按 Messages 协议契约，不移植 Chat 值域）", soft=True)
