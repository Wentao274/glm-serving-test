"""#10 超时时间：模型最长返回时长 1 小时。

- test_10_long_stream_alive：中等时长（数分钟）流式生成不断流（日常校验）；
- test_10_one_hour_stream（heavy）：单响应可持续 1 小时不被中断（--include-heavy）。
"""

from __future__ import annotations

import time

import pytest


def _counting_req(model: str, target: int) -> dict:
    return {
        "model": model,
        "messages": [{"role": "user", "content":
                      f"请从 1 开始数到 {target}，每个数字独占一行，不要输出任何其他内容，中途不要停止。"}],
        "thinking": {"type": "enabled"},
        "temperature": 0.6,
        "stream": True,
        "stream_options": {"include_usage": True},
    }


def _long_form_req(model: str) -> dict:
    """1 小时长流专用请求：让模型愿意持续生成到 cap，而非主动提前 stop。

    不用"数到 99999999"类不可能完成的计数目标（实测模型 ~10s/1342 tokens 即
    finish=stop 主动结束）。改为超长篇技术写作：任务可持续、内容可验证地长，
    配合 reasoning_effort=max 拉长思考，max_tokens 顶到 cap=131072。
    """
    return {
        "model": model,
        "messages": [{"role": "user", "content":
                      "请完成一项超长篇技术写作任务：撰写《分布式系统完整技术手册》。"
                      "要求：1) 至少 200 个章节，覆盖共识算法、复制、分区、事务、一致性模型、缓存、"
                      "消息队列、流处理、容灾与监控等主题；2) 每章包含概念定义、工作原理、伪代码或"
                      "配置示例、生产环境案例、常见误区与排查清单；3) 内容详实连贯，不得使用"
                      "“省略/略/同上”等敷衍表述；4) 持续输出直到达到系统允许的输出长度上限，"
                      "不要提前收尾或总结。"}],
        "thinking": {"type": "enabled"},
        "reasoning_effort": "max",
        "temperature": 0.6,
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": _CAP_TOKENS,
    }


def test_10_long_stream_alive(client, rec):
    """数分钟级流式生成：连接不中断、无中途超时（日常校验）"""
    req = _counting_req(client.model, 2000)
    started = time.monotonic()
    result = client.chat(req, timeout=1800)
    duration = time.monotonic() - started
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.extra["duration_s"] = round(duration, 1)
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("流式收到内容（连接保活）", bool(result.content.strip()),
               f"n_chunks={result.n_chunks}, duration={duration:.1f}s")
    rec.expect("finish_reason 存在（流正常收尾）", result.finish_reason is not None,
               f"finish_reason={result.finish_reason}")


# 网关读超时上限判定常量
_ONE_HOUR_S = 3600          # 上限：允许 ≤1h，超过才截
_TOL_S = 3                  # 容忍窗口（±3s）：3597~3603 截止均判为"截于 1h"
_LOWER_S = _ONE_HOUR_S - _TOL_S
_UPPER_S = _ONE_HOUR_S + _TOL_S
_CAP_TOKENS = 131072        # 供应商 max_tokens 上限（build8 实测 [1, 131072]）


@pytest.mark.heavy
def test_10_one_hour_stream(client, rec, settings):
    """heavy：网关读超时上限为 1h（允许 ≤1h，超过才截；容忍窗 ±3s）。

    判定（实测时长均注明）：
    - 3597 ≤ 截止/自然结束 ≤ 3603（±3s 窗口内）→ 通过（截于 1h）；
    - <3597 因 cap 自然结束（finish=length/stop）→ SKIPPED 并注明：
      "未触达 1h 边界：流于 {t}s 因 completion 上限自然结束，上限 ≥ {t}s"；
    - <3597 被非自然断流（连接重置/5xx）→ 失败（提前中断）；
    - >3603 仍在流未被截断 → 失败（超过上限未被截断）。
    """
    if not settings.include_heavy:
        pytest.skip("需 --include-heavy 运行")
    req = _long_form_req(client.model)
    started = time.monotonic()
    # 客户端超时须大于 3900 以便观测网关是否在 1h 处截断
    result = client.chat(req, timeout=_UPPER_S + 600)
    duration = time.monotonic() - started
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    completion = result.usage.get("completion_tokens", 0)
    rec.extra["duration_s"] = round(duration, 1)
    rec.extra["completion_tokens"] = completion
    rec.extra["finish_reason"] = result.finish_reason
    rec.extra["note"] = f"判定窗口：允许 ≤{_ONE_HOUR_S}s，超过才截；容忍 ±{_TOL_S}s"

    err = result.error
    err_text = str(err).lower() if err else ""
    is_timeout_cut = bool(err) and any(k in err_text for k in ("timeout", "timed out", "protocol", "read"))

    # 分支 1：<3597 结束（区分 cap 截断与主动提前 stop）
    if not err and result.finish_reason in ("length", "stop") and duration < _LOWER_S:
        if result.finish_reason == "length" or completion >= 0.8 * _CAP_TOKENS:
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

    # 分支 2：<3597 被非自然断流 → 失败
    if err and duration < _LOWER_S:
        rec.expect("3597s 前未被提前断流", False,
                   f"duration={duration:.1f}s 即断流（提前中断）: {err}")
        return

    # 分支 3：3597~3603 之间被截断或自然结束 → 通过（截于 1h）
    if _LOWER_S <= duration <= _UPPER_S:
        how = "被网关超时截断" if is_timeout_cut else "自然结束于 cap"
        rec.expect("网关读超时上限为 1h（3597~3603 窗口内截止/截断）", True,
                   f"duration={duration:.1f}s, {how}, finish={result.finish_reason}, "
                   f"completion_tokens={completion}")
        return

    # 分支 4：>3603 仍在流未被截断 → 失败
    rec.expect("超过 1h+容忍窗(3603s)未被截断",
               duration <= _UPPER_S,
               f"duration={duration:.1f}s 仍在流未被截断（超过上限未被截断）, "
               f"finish={result.finish_reason}, error={err}")
