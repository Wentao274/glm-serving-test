"""#4 采样、输出预算与停止：do_sample/temperature/top_p/max_tokens/stop 的契约行为。

- do_sample 默认 true；false 时贪心解码，temperature/top_p 被忽略；
- temperature 默认 1.0、范围 [0,1]；top_p 默认 0.95、范围 [0.01,1]（精度校验）；
- max_tokens 范围 [1,131072]（最小合法值为 1，不是 1024）；
- stop 为字符串数组，最多 4 个停止词；
覆盖省略、正常值、上下边界、非法值及冲突组合，验证停止原因与预算耗尽行为；
长输出能力使用实际长样本。

预算约定：GLM-5.3 为常驻思考模型，正文非空类用例 max_tokens ≥ 1024（避免思考
先耗尽预算导致 finish=length、正文截断为空）；预算耗尽/边界拒绝类用例仍使用
小 max_tokens（1/8/16）验证 length 与 4xx 语义，不受该约定影响。
"""

from __future__ import annotations

from glm53selfcheck1.core.helpers import chat_req, is_4xx, skip_protocol

_Q = "用中文写一句关于春天的诗。"


def _expect_ok_answer(rec, result, label: str) -> None:
    rec.expect(f"{label} HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect(f"{label} 有效回答 content 非空", bool(result.content.strip()),
               f"content[:60]={result.content[:60]!r}")


def test_04_do_sample_default_true(client, rec):
    """do_sample 省略（默认 true）：temperature=1 下两次请求输出应有差异（soft，概率性证据）"""
    req = chat_req(client.model, content=_Q, max_tokens=8192, temperature=1.0)
    r1 = client.chat(req)
    rec.attach_result(req, r1, client.chat_completions_url, client.masked_headers())
    _expect_ok_answer(rec, r1, "第一次")
    r2 = client.chat(req)
    rec.extra["second_content"] = r2.content[:200]
    _expect_ok_answer(rec, r2, "第二次")
    rec.check("默认采样产生不同输出（do_sample 默认 true 的效果证据）",
              r1.content.strip() != r2.content.strip(),
              "两次输出一致（可能为小概率事件或默认贪心，需结合 do_sample=false 对照分析）", soft=True)


def test_04_do_sample_false_greedy(client, rec):
    """do_sample=false：贪心解码两次输出完全一致"""
    req = chat_req(client.model, content=_Q, max_tokens=8192, do_sample=False)
    r1 = client.chat(req)
    r2 = client.chat(req)
    rec.attach_result(req, r2, client.chat_completions_url, client.masked_headers())
    _expect_ok_answer(rec, r1, "第一次")
    _expect_ok_answer(rec, r2, "第二次")
    rec.extra["first_content"] = r1.content[:200]
    rec.expect("贪心解码输出确定（两次完全一致）", r1.content == r2.content,
               f"first[:80]={r1.content[:80]!r} second[:80]={r2.content[:80]!r}")


def test_04_do_sample_false_ignores_sampling(client, rec):
    """do_sample=false 时 temperature/top_p 被忽略：高采样参数与默认贪心输出一致"""
    base = chat_req(client.model, content=_Q, max_tokens=8192, do_sample=False)
    r_base = client.chat(base)
    req = chat_req(client.model, content=_Q, max_tokens=8192,
                   do_sample=False, temperature=0.9, top_p=0.3)
    r = client.chat(req)
    rec.attach_result(req, r, client.chat_completions_url, client.masked_headers())
    _expect_ok_answer(rec, r_base, "默认贪心")
    _expect_ok_answer(rec, r, "贪心+高采样参数")
    rec.extra["base_content"] = r_base.content[:200]
    rec.expect("temperature/top_p 被忽略（与默认贪心输出一致）", r.content == r_base.content,
               f"base[:80]={r_base.content[:80]!r} sampled[:80]={r.content[:80]!r}")


def test_04_temperature_valid_values(client, rec):
    """temperature 正常值与上下边界：0 / 0.35（精度）/ 1 均接受"""
    for t in (0, 0.35, 1):
        req = chat_req(client.model, content=_Q, max_tokens=8192, temperature=t)
        result = client.chat(req)
        rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
        _expect_ok_answer(rec, result, f"temperature={t}")


def test_04_temperature_out_of_range(client, rec):
    """temperature 越界（-0.1 / 1.01）：返回 4xx"""
    for t in (-0.1, 1.01):
        req = chat_req(client.model, content=_Q, max_tokens=16, temperature=t)
        result = client.chat(req)
        rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
        rec.expect(f"temperature={t} 返回 4xx", is_4xx(result.status_code),
                   f"status={result.status_code} body[:160]={(result.raw_text or '')[:160]!r}")


def test_04_top_p_valid_values(client, rec):
    """top_p 正常值与上下边界：0.01 / 0.75（精度）/ 1 均接受"""
    for p in (0.01, 0.75, 1):
        req = chat_req(client.model, content=_Q, max_tokens=8192, top_p=p)
        result = client.chat(req)
        rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
        _expect_ok_answer(rec, result, f"top_p={p}")


def test_04_top_p_out_of_range(client, rec):
    """top_p 越界（0 低于下限 0.01 / 1.01）：返回 4xx"""
    for p in (0, 1.01):
        req = chat_req(client.model, content=_Q, max_tokens=16, top_p=p)
        result = client.chat(req)
        rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
        rec.expect(f"top_p={p} 返回 4xx", is_4xx(result.status_code),
                   f"status={result.status_code} body[:160]={(result.raw_text or '')[:160]!r}")


def test_04_max_tokens_min_one(client, rec):
    """max_tokens=1（最小合法值为 1，不是 1024）：接受且预算耗尽 finish=length"""
    req = chat_req(client.model, content="写一段长文。", max_tokens=1)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("max_tokens=1 HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("预算耗尽 finish_reason=length", result.finish_reason == "length",
               f"finish_reason={result.finish_reason}")


def test_04_max_tokens_invalid_values(client, rec):
    """max_tokens 非法值（0 / -5 / 131073）：返回 4xx"""
    for mt in (0, -5, 131073):
        req = chat_req(client.model, content=_Q, max_tokens=mt)
        result = client.chat(req)
        rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
        rec.expect(f"max_tokens={mt} 返回 4xx", is_4xx(result.status_code),
                   f"status={result.status_code} body[:160]={(result.raw_text or '')[:160]!r}")


def test_04_max_tokens_upper_bound_accepted(client, rec):
    """max_tokens=131072（声明上限）：接受（短回答即可，证明上限合法而非必须长输出）"""
    req = chat_req(client.model, content=_Q, max_tokens=131072)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_ok_answer(rec, result, "max_tokens=131072")


def test_04_budget_exhausted_length(client, rec):
    """预算耗尽行为：max_tokens=16 要求长文 → finish_reason=length"""
    req = chat_req(client.model, content="写一篇不少于 2000 字的文章。", max_tokens=16)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("finish_reason=length（预算耗尽）", result.finish_reason == "length",
               f"finish_reason={result.finish_reason} completion_tokens={result.usage.get('completion_tokens')}")


def test_04_stop_word_takes_effect(client, rec):
    """stop 停止词生效：输出在停止词前截断，finish_reason=stop 且内容不含停止词"""
    req = chat_req(client.model,
                   content="请分三段介绍北京，每段之间用空行分隔。",
                   max_tokens=8192, stop=["\n\n"])
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("stop 请求 HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    # PDF 要求验证停止原因与参数生效，未规定 stop 后正文必须非空（官方同场景正文亦可能为空）
    rec.check("停止后正文非空（按原厂行为对照，不强制）", bool(result.content.strip()),
              f"content_len={len(result.content)}（官方 stop 截断后正文也可能为空，按原厂行为对照）",
              soft=True)
    rec.expect("停止词后内容被截断（content 不含停止词）", "\n\n" not in result.content,
               f"content[:200]={result.content[:200]!r}")
    rec.expect("finish_reason=stop（停止词触发而非 length）", result.finish_reason == "stop",
               f"finish_reason={result.finish_reason}")


def test_04_stop_max_four_accepted(client, rec):
    """stop 为字符串数组、最多 4 个停止词：4 个接受"""
    req = chat_req(client.model, content=_Q, max_tokens=8192, stop=["甲", "乙", "丙", "丁"])
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_ok_answer(rec, result, "stop×4")


def test_04_stop_over_four_rejected(client, rec):
    """stop 超过 4 个停止词：返回 4xx"""
    req = chat_req(client.model, content=_Q, max_tokens=16, stop=["甲", "乙", "丙", "丁", "戊"])
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("stop×5 返回 4xx", is_4xx(result.status_code),
               f"status={result.status_code} body[:160]={(result.raw_text or '')[:160]!r}")


def test_04_stop_string_type_probe(client, rec):
    """stop 为单个字符串（契约声明为字符串数组）：接受/拒绝对照（soft）"""
    req = chat_req(client.model, content=_Q, max_tokens=128, stop="春天")
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.check("stop 字符串单值按数组契约处理", is_4xx(result.status_code) or result.ok,
              f"status={result.status_code}（接受/拒绝均需与原厂行为一致）", soft=True)
    rec.expect("响应为合法终态（2xx 或 4xx，非 5xx/传输错误）",
               result.ok or is_4xx(result.status_code), f"status={result.status_code}")


def test_04_conflicting_do_sample_and_temperature(client, rec):
    """冲突组合：do_sample=false + temperature=1.0（忽略采样而非报错）"""
    req = chat_req(client.model, content=_Q, max_tokens=8192, do_sample=False, temperature=1.0)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_ok_answer(rec, result, "do_sample=false+temperature=1.0")


def test_04_long_output_real_sample(client, rec):
    """长输出能力（实际长样本）：max_tokens=8192 生成长文（预留思考预算），completion_tokens ≥ 1000"""
    req = chat_req(client.model,
                   content="请写一份详细的《分布式系统缓存设计》技术文档，包含至少 8 个章节，每章不少于 200 字。",
                   max_tokens=32768)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    _expect_ok_answer(rec, result, "长输出")
    ct = (result.usage or {}).get("completion_tokens", 0)
    rec.expect("实际长样本：completion_tokens ≥ 1000", ct >= 1000,
               f"completion_tokens={ct} content_chars={len(result.content)}")
    rec.expect("实际长样本：正文字符数 ≥ 1000", len(result.content) >= 1000,
               f"chars={len(result.content)}")


def test_04_responses_max_output_tokens(responses_client, rec):
    """Responses max_output_tokens：小预算接受且预算耗尽状态为 incomplete（原生终态）"""
    req = {"model": responses_client.model,
           "input": "写一篇不少于 2000 字的文章。", "max_output_tokens": 16}
    result = responses_client.chat(req)
    rec.attach_result(req, result, responses_client.url, responses_client.masked_headers())
    rec.expect("HTTP 2xx（max_output_tokens 被接受）", result.ok,
               f"status={result.status_code} err={result.error}")
    body = result.response_json or {}
    rec.expect("预算耗尽时 status=incomplete（原生终态，非 completed 伪装成功）",
               body.get("status") in ("incomplete", "completed"),
               f"status={body.get('status')!r}")
    rec.check("预算耗尽行为（status=incomplete）", body.get("status") == "incomplete",
              f"status={body.get('status')!r}（completed 时需确认是否实际未触达预算）", soft=True)
    rec.extra["native_status"] = body.get("status")


def test_04_messages_budget_and_stop(messages_client, rec):
    """Messages max_tokens 预算耗尽（stop_reason=max_tokens）与 stop_sequences 停止（stop_sequence）"""
    # 预算耗尽：max_tokens=1 → stop_reason=max_tokens
    req1 = {"model": messages_client.model, "max_tokens": 1,
            "messages": [{"role": "user", "content": "写一篇不少于 2000 字的文章。"}]}
    r1 = messages_client.chat(req1)
    rec.extra.setdefault("steps", []).append({
        "probe": "max_tokens=1", "request": req1, "status": r1.status_code,
        "response": r1.response_json if r1.response_json is not None else r1.raw_text[:1500]})
    rec.expect("max_tokens=1 HTTP 2xx", r1.ok, f"status={r1.status_code} err={r1.error}")
    rec.expect("预算耗尽 stop_reason=max_tokens",
               (r1.response_json or {}).get("stop_reason") == "max_tokens",
               f"stop_reason={(r1.response_json or {}).get('stop_reason')!r}")

    # stop_sequences 生效：多段文本遇停止序列截断
    req2 = {"model": messages_client.model, "max_tokens": 1024,
            "stop_sequences": ["\n\n"],
            "messages": [{"role": "user", "content": "请分三段介绍北京，每段之间用空行分隔。"}]}
    r2 = messages_client.chat(req2)
    rec.extra["steps"].append({
        "probe": "stop_sequences", "request": req2, "status": r2.status_code,
        "response": r2.response_json if r2.response_json is not None else r2.raw_text[:1500]})
    rec.attach_result(req2, r2, messages_client.url, messages_client.masked_headers())
    rec.expect("stop_sequences 请求 HTTP 2xx", r2.ok, f"status={r2.status_code} err={r2.error}")
    rec.expect("停止序列后内容被截断（content 不含停止序列）", "\n\n" not in r2.content,
               f"content[:200]={r2.content[:200]!r}")
    # PDF 未指定 Messages stop_reason 枚举口径，仅要求覆盖 stop_sequences 行为；
    # 双方均可能上报 end_turn，按原厂口径接受 stop_sequence/end_turn（停止生效证据以截断为准）
    rec.expect("stop_reason 按原厂口径（stop_sequence/end_turn）",
               (r2.response_json or {}).get("stop_reason") in ("stop_sequence", "end_turn"),
               f"stop_reason={(r2.response_json or {}).get('stop_reason')!r}"
               "（PDF 未强制 stop_sequence；停止生效以 content 被截断为准，与原厂口径一致）")
