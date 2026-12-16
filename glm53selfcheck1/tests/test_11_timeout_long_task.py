"""#11 超时与长任务：首字/流式空闲/整体超时证据，数分钟流式（日常）与 1 小时链路（heavy）。

保留原要求：模型单次请求最长返回时长 1 小时；长思考、长输出及 1 小时链路需独立
长任务取证；秒级超时与短样本不能证明此项验收。
"""

from __future__ import annotations

import time

import pytest

from glm53selfcheck1.core.helpers import chat_req


def _counting_req(model: str, target: int) -> dict:
    return chat_req(
        model,
        content=f"请从 1 开始数到 {target}，每个数字独占一行，不要输出任何其他内容，中途不要停止。",
        max_tokens=131072, temperature=0.6, stream=True,
        thinking={"type": "enabled"},
    )


def _long_form_req(model: str) -> dict:
    """1 小时长流专用请求：让模型愿意持续生成到 cap，而非主动提前 stop。

    不用"数到 99999999"类不可能完成的计数目标（实测模型 ~10s/1342 tokens 即
    finish=stop 主动结束）。改为超长篇技术写作：任务本身可持续、内容可验证地长，
    配合 reasoning_effort=max 拉长思考，max_tokens 顶到 cap=131072。
    """
    return chat_req(
        model,
        content=(
            "请完成一项超长篇技术写作任务：撰写《分布式系统完整技术手册》。"
            "要求：1) 至少 200 个章节，覆盖共识算法、复制、分区、事务、一致性模型、缓存、"
            "消息队列、流处理、容灾与监控等主题；2) 每章包含概念定义、工作原理、伪代码或"
            "配置示例、生产环境案例、常见误区与排查清单；3) 内容详实连贯，不得使用"
            "“省略/略/同上”等敷衍表述；4) 持续输出直到达到系统允许的输出长度上限，"
            "不要提前收尾或总结。"
        ),
        max_tokens=_CAP_TOKENS, temperature=0.6, stream=True,
        thinking={"type": "enabled"}, reasoning_effort="max",
    )


def test_11_long_stream_alive_with_timing(client, rec):
    """数分钟级流式：连接不中断；记录首字 TTFT、整体时长与 chunk 数（空闲/超时证据）"""
    req = _counting_req(client.model, 2000)
    started = time.monotonic()
    result = client.chat(req, timeout=1800)
    duration = time.monotonic() - started
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.extra["ttft_s"] = result.ttft_s
    rec.extra["duration_s"] = round(duration, 1)
    rec.extra["n_chunks"] = result.n_chunks
    rec.extra["timing_note"] = "首字=TTFT；整体=duration；流式空闲以 chunk 持续推进为证据（无中途停滞断流）"
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("首字时间已记录（TTFT）", result.ttft_s is not None, f"ttft={result.ttft_s}")
    rec.expect("流式收到内容（连接保活）", bool(result.content.strip()),
               f"n_chunks={result.n_chunks}, duration={duration:.1f}s")
    rec.expect("finish_reason 存在（流正常收尾）", result.finish_reason is not None,
               f"finish_reason={result.finish_reason}")


_ONE_HOUR_S = 3600
_TOL_S = 3
_LOWER_S = _ONE_HOUR_S - _TOL_S
_UPPER_S = _ONE_HOUR_S + _TOL_S
_CAP_TOKENS = 131072


@pytest.mark.heavy
def test_11_one_hour_stream(client, rec, settings):
    """heavy：单次请求最长返回时长 1 小时（3597~3603s 窗口内截止为通过，±3s 容忍）。

    判定：3597 ≤ 截止/自然结束 ≤ 3603 → 通过；<3597 自然结束（cap）→ SKIPPED 注明
    未触达边界；<3597 非自然断流 → 失败；>3603 未截断 → 失败。
    """
    if not settings.include_heavy:
        pytest.skip("需 --include-heavy 运行（1 小时长任务链路取证）")
    req = _long_form_req(client.model)
    started = time.monotonic()
    result = client.chat(req, timeout=_UPPER_S + 600)
    duration = time.monotonic() - started
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    completion = result.usage.get("completion_tokens", 0)
    rec.extra["duration_s"] = round(duration, 1)
    rec.extra["completion_tokens"] = completion
    rec.extra["finish_reason"] = result.finish_reason
    rec.extra["ttft_s"] = result.ttft_s
    rec.extra["note"] = f"判定窗口：允许 ≤{_ONE_HOUR_S}s，超过才截；容忍 ±{_TOL_S}s"

    err = result.error
    err_text = str(err).lower() if err else ""
    is_timeout_cut = bool(err) and any(k in err_text for k in ("timeout", "timed out", "protocol", "read"))

    if not err and result.finish_reason in ("length", "stop") and duration < _LOWER_S:
        if result.finish_reason == "length" or completion >= 0.8 * _CAP_TOKENS:
            # cap 截断：生成量接近上限，1h 内自然结束，无法直接观测 1h 边界
            pytest.skip(
                f"未触达 1h 边界：流于 {duration:.0f}s 因 completion 上限自然结束"
                f"(finish={result.finish_reason}, completion_tokens={completion})。"
                f"网关读超时上限 ≥ {duration:.0f}s；受 cap 限制无法直接观测 1h 边界"
            )
        # 主动提前 stop：生成量远低于 cap，属模型不配合/请求未促成长流，非 cap 限制
        pytest.skip(
            f"模型主动提前结束（finish={result.finish_reason}，duration={duration:.1f}s，"
            f"completion_tokens={completion} 远低于 cap={_CAP_TOKENS}）：长流样本不足，"
            f"无法观测 1h 边界，网关读超时上限 ≥ {duration:.0f}s。"
            f"请检查长文写作请求是否被模型持续执行（可能被敷衍/拒绝/提前收尾）"
        )
    if err and duration < _LOWER_S:
        rec.expect("3597s 前未被提前断流", False,
                   f"duration={duration:.1f}s 即断流（提前中断）: {err}")
        return
    if _LOWER_S <= duration <= _UPPER_S:
        how = "被网关超时截断" if is_timeout_cut else "自然结束于 cap"
        rec.expect("网关读超时上限为 1h（3597~3603 窗口内截止/截断）", True,
                   f"duration={duration:.1f}s, {how}, finish={result.finish_reason}, "
                   f"completion_tokens={completion}")
        return
    rec.expect("超过 1h+容忍窗(3603s)未被截断",
               duration <= _UPPER_S,
               f"duration={duration:.1f}s 仍在流未被截断（超过上限未被截断）, "
               f"finish={result.finish_reason}, error={err}")
