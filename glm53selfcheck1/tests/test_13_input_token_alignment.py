"""#13 输入 Token 专项对齐：同协议、同有效输入下供应商 vs 官方的 prompt_tokens 零容差对比。

覆盖系统提示、角色、轮次、工具定义/结果、思考历史与 Schema；比较绝对值及成对
增量（输入矩阵强校验零容差）。缺少官方对照端时全部 SKIPPED（缺比较端不能算通过）。
Chat 口径：usage.prompt_tokens（不重复加缓存子集）。
"""

from __future__ import annotations

import json

import pytest

from glm53selfcheck1.core.helpers import BASIC_TOOLS, skip_protocol

_BASE_USER = "请用一句话介绍杭州。"


def _matrix(model: str) -> list[tuple[str, dict]]:
    """输入矩阵：名称 → 请求体（max_tokens=1，prompt_tokens 与生成长度无关）。"""
    cases: list[tuple[str, dict]] = [
        ("base", {
            "model": model,
            "messages": [{"role": "user", "content": _BASE_USER}],
            "max_tokens": 1,
        }),
        ("with_system", {
            "model": model,
            "messages": [{"role": "system", "content": "你是资深中文导游。"},
                         {"role": "user", "content": _BASE_USER}],
            "max_tokens": 1,
        }),
        ("multi_turn", {
            "model": model,
            "messages": [{"role": "user", "content": "推荐一个城市。"},
                         {"role": "assistant", "content": "推荐杭州。"},
                         {"role": "user", "content": _BASE_USER}],
            "max_tokens": 1,
        }),
        ("with_tools", {
            "model": model,
            "messages": [{"role": "user", "content": _BASE_USER}],
            "tools": BASIC_TOOLS,
            "tool_choice": "auto",
            "max_tokens": 1,
        }),
        ("tool_result", {
            "model": model,
            "messages": [
                {"role": "user", "content": "北京今天天气怎么样？"},
                {"role": "assistant", "content": None, "tool_calls": [{
                    "id": "call_gst_token_matrix_01", "type": "function",
                    "function": {"name": "get_weather", "arguments": '{"city": "北京"}'},
                }]},
                {"role": "tool", "tool_call_id": "call_gst_token_matrix_01",
                 "content": json.dumps({"city": "北京", "temperature": 25}, ensure_ascii=False)},
                {"role": "user", "content": "用一句话总结。"},
            ],
            "tools": BASIC_TOOLS,
            "max_tokens": 1,
        }),
        ("thinking_history", {
            "model": model,
            "messages": [
                {"role": "user", "content": "鸡兔同笼，35 个头 94 只脚，各多少只？"},
                {"role": "assistant", "content": "鸡 23 只，兔 12 只。",
                 "reasoning_content": "设鸡 x 兔 y：x+y=35，2x+4y=94，解得 x=23，y=12。"},
                {"role": "user", "content": "再验证一遍。"},
            ],
            "thinking": {"type": "enabled", "clear_thinking": False},
            "max_tokens": 1,
        }),
        ("structured_output", {
            "model": model,
            "messages": [{"role": "user", "content": "生成一个虚构人物，只输出 JSON。"}],
            "response_format": {"type": "json_object"},
            "max_tokens": 1,
        }),
    ]
    return cases


def test_13_input_token_matrix(client, rec, official_client):
    """输入矩阵零容差：7 组输入的 prompt_tokens 绝对值与成对增量两端一致（无官方端 SKIPPED）"""
    if official_client is None:
        pytest.skip("缺少官方对照端（OFFICIAL_BASE_URL/OFFICIAL_API_KEY/OFFICIAL_MODEL），"
                    "输入 Token 强校验无法形成有效比较，不能算通过")
    rows = []
    deltas = []
    for name, vreq in _matrix(client.model):
        oreq = dict(vreq)
        oreq["model"] = official_client.model
        vr = client.chat(vreq)
        orr = official_client.chat(oreq)
        rec.extra.setdefault("steps", []).append({
            "case": name,
            "vendor": {"status": vr.status_code, "usage": vr.usage},
            "official": {"status": orr.status_code, "usage": orr.usage},
        })
        rec.expect(f"[{name}] 供应商请求 2xx", vr.ok,
                   f"status={vr.status_code} err={vr.error}")
        rec.expect(f"[{name}] 官方请求 2xx（比较端有效）", orr.ok,
                   f"status={orr.status_code} err={orr.error}")
        vp = (vr.usage or {}).get("prompt_tokens")
        op = (orr.usage or {}).get("prompt_tokens")
        rec.expect(f"[{name}] prompt_tokens 为整数", isinstance(vp, int) and isinstance(op, int),
                   f"vendor={vp!r} official={op!r}")
        rows.append((name, vp, op))
        rec.expect(f"[{name}] 输入 Token 绝对值零容差一致", vp == op,
                   f"vendor={vp} official={op} diff={None if vp is None or op is None else vp - op}")
    base_vp, base_op = rows[0][1], rows[0][2]
    for name, vp, op in rows[1:]:
        dv, do = vp - base_vp, op - base_op
        deltas.append({"case": name, "vendor_delta": dv, "official_delta": do})
        rec.expect(f"[{name}] 成对增量零容差一致（Δvendor={dv} == Δofficial={do}）", dv == do,
                   f"vendor {base_vp}→{vp}（Δ{dv}），official {base_op}→{op}（Δ{do}）")
    rec.extra["matrix"] = [{"case": n, "vendor": vp, "official": op} for n, vp, op in rows]
    rec.extra["pair_deltas"] = deltas
    # 矩阵证据：请求/响应逐 case 见 extra.steps，汇总表见 extra.matrix / pair_deltas
    rec.response = {"matrix": rec.extra["matrix"], "pair_deltas": deltas}


def test_13_responses_input_tokens(responses_client, rec, official_responses_client):
    """Responses 输入 Token 对齐：同一 input 两端 usage.input_tokens 零容差（不重复加缓存子集）"""
    if official_responses_client is None:
        pytest.skip("缺少官方对照端（OFFICIAL_*），Responses 输入 Token 强校验无法形成有效比较")
    req_v = {"model": responses_client.model,
             "instructions": "你是资深中文导游。",
             "input": _BASE_USER, "max_output_tokens": 16}
    req_o = dict(req_v, model=official_responses_client.model)
    vr = responses_client.chat(req_v)
    orr = official_responses_client.chat(req_o)
    rec.extra["steps"] = [
        {"side": "vendor", "request": req_v, "status": vr.status_code, "usage": vr.usage},
        {"side": "official", "request": req_o, "status": orr.status_code, "usage": orr.usage},
    ]
    rec.attach_result(req_v, vr, responses_client.url, responses_client.masked_headers())
    rec.expect("供应商 Responses 请求 2xx", vr.ok, f"status={vr.status_code} err={vr.error}")
    rec.expect("官方 Responses 请求 2xx（比较端有效）", orr.ok, f"status={orr.status_code} err={orr.error}")
    vp = (vr.usage or {}).get("input_tokens")
    op = (orr.usage or {}).get("input_tokens")
    rec.expect("input_tokens 为整数（不重复加缓存子集）",
               isinstance(vp, int) and isinstance(op, int), f"vendor={vp!r} official={op!r}")
    rec.expect("Responses 输入 Token 绝对值零容差一致", vp == op,
               f"vendor={vp} official={op} diff={None if vp is None or op is None else vp - op}")
    rec.extra["vendor_usage"] = vr.usage
    rec.extra["official_usage"] = orr.usage


def test_13_messages_input_tokens(messages_client, rec, official_messages_client):
    """Messages 输入 Token 对齐：input_tokens + cache_read_input_tokens 口径两端零容差"""
    if official_messages_client is None:
        pytest.skip("缺少官方对照端（OFFICIAL_*），Messages 输入 Token 强校验无法形成有效比较")
    req_v = {"model": messages_client.model, "max_tokens": 16,
             "system": "你是资深中文导游。",
             "messages": [{"role": "user", "content": _BASE_USER}]}
    req_o = dict(req_v, model=official_messages_client.model)
    vr = messages_client.chat(req_v)
    orr = official_messages_client.chat(req_o)
    rec.extra["steps"] = [
        {"side": "vendor", "request": req_v, "status": vr.status_code, "usage": vr.usage},
        {"side": "official", "request": req_o, "status": orr.status_code, "usage": orr.usage},
    ]
    rec.attach_result(req_v, vr, messages_client.url, messages_client.masked_headers())
    rec.expect("供应商 Messages 请求 2xx", vr.ok, f"status={vr.status_code} err={vr.error}")
    rec.expect("官方 Messages 请求 2xx（比较端有效）", orr.ok, f"status={orr.status_code} err={orr.error}")
    vu, ou = vr.usage or {}, orr.usage or {}

    def total_input(u: dict) -> int | None:
        it = u.get("input_tokens")
        if not isinstance(it, int):
            return None
        # 仓库 Messages 比较口径：input_tokens + cache_read_input_tokens（不把缺失记为 0）
        return it + (u.get("cache_read_input_tokens") or 0)

    vp, op = total_input(vu), total_input(ou)
    rec.expect("Messages 总输入口径可计算（input_tokens + cache_read_input_tokens）",
               vp is not None and op is not None,
               f"vendor_usage={vu} official_usage={ou}")
    rec.expect("Messages 输入 Token（含 cache_read）绝对值零容差一致", vp == op,
               f"vendor={vp} official={op}（input={vu.get('input_tokens')}/{ou.get('input_tokens')}，"
               f"cache_read={vu.get('cache_read_input_tokens')}/{ou.get('cache_read_input_tokens')}）")
    rec.extra["vendor_usage"] = vu
    rec.extra["official_usage"] = ou
    rec.extra["metering_note"] = "如目标另计缓存写入，须补交原始分项（cache_creation_input_tokens）并对齐完整计量口径"
