"""压测证据输出：原始请求数据（requests.jsonl）、执行日志（stress.log）、
共享 prompt 全文（shared_prompts/）、每请求原始 SSE（responses/）。

证据结构（可完整重建每个原始请求）：
  evidence/
    requests.jsonl          每请求完整记录（请求体、tail、响应、计时、usage、错误、响应头）
    stress.log              每档预热/正式/逐请求/统计的执行日志
    shared_prompts/<tier>.txt  共享主体 prompt 全文（每档一份，配合 tail 重建原始 prompt）
    responses/<tier>/req_<i>.sse  每请求原始 SSE 流（截断 256KB）
    responses/<tier>/warmup_<i>.sse 预热请求原始 SSE（如有）
    README.txt              本说明
"""

from __future__ import annotations

import json
from pathlib import Path

_README = """glm53stresscheck1 压测证据说明
================================

1. requests.jsonl：每行一个请求的完整 JSON 记录，字段：
   - tier / index / warmup：所属档位、请求序号、是否预热请求
   - request：完整请求体（model / messages / max_tokens / stream / stream_options）
   - tail_text：该请求的随机尾部文本
   - http_status / ok / finish_reason / error：HTTP 状态、成功标记、结束原因、错误详情
   - usage：服务端原生计量（prompt_tokens / completion_tokens / total_tokens /
     prompt_tokens_details.cached_tokens 等）
   - ttft_s / latency_s / tpot_ms / cached_tokens：首 token 时间、总耗时、TPOT、缓存读取
   - response_headers：响应头（可追溯标识等）
   - sse_file：该请求原始 SSE 流文件路径（相对 evidence/）

2. 原始 prompt 重建：
   - 共享前缀模式（默认）：原始 prompt = shared_prompts/<tier>.txt 全文 + 该请求 tail_text。
     主体只存一份，tail 逐请求记录，避免重复存储大 prompt。
   - 独立 prompt 模式（--stress-no-shared-prefix）：原始 prompt 见各请求 request.messages[0].content
     （该模式下请求体已含完整 prompt）。

3. responses/<tier>/req_<i>.sse：每请求原始 SSE 流（data: chunk 原文，截断 256KB/请求），
   用于复核流式状态机、首 chunk、usage 所在事件与 [DONE] 终结。

4. stress.log：每档开始/预热/逐请求指标/统计汇总的执行日志。
"""


def write_evidence(out_dir: Path, tiers: list[dict]) -> None:
    ev = out_dir / "evidence"
    ev.mkdir(parents=True, exist_ok=True)
    (ev / "README.txt").write_text(_README, encoding="utf-8")
    log_lines: list[str] = []

    with (ev / "requests.jsonl").open("w", encoding="utf-8") as jf:
        for t in tiers:
            label = t["label"]
            log_lines.append(
                f"===== tier {label}（{t['interval']}）target={t['target']} tokens，"
                f"输出 {t['output_tokens']}，并发 {t['concurrency']}，正式请求 {t['requests']} =====")
            if t.get("shared_body"):
                sp = ev / "shared_prompts"
                sp.mkdir(exist_ok=True)
                (sp / f"{label}.txt").write_text(t["shared_body"], encoding="utf-8")
                log_lines.append(f"shared prompt 全文：shared_prompts/{label}.txt"
                                 f"（{len(t['shared_body'])} 字符）")

            resp_dir = ev / "responses" / label
            resp_dir.mkdir(parents=True, exist_ok=True)

            def _dump(r, warmup: bool) -> None:
                fname = f"warmup_{r.index}.sse" if warmup else f"req_{r.index}.sse"
                (resp_dir / fname).write_text(r.raw_sse, encoding="utf-8")
                record = {
                    "tier": label, "index": r.index, "warmup": warmup,
                    "request": r.request,
                    "tail_text": r.tail_text,
                    "http_status": r.status, "ok": r.ok,
                    "finish_reason": r.finish_reason, "error": r.error,
                    "usage": r.raw_usage,
                    "ttft_s": r.ttft_s, "latency_s": r.latency_s, "tpot_ms": r.tpot_ms,
                    "cached_tokens": r.cached_tokens,
                    "response_headers": r.response_headers,
                    "response_json": r.response_json,
                    "sse_file": f"responses/{label}/{fname}",
                }
                jf.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
                log_lines.append(
                    f"  {'[warmup] ' if warmup else ''}req#{r.index} status={r.status} "
                    f"ttft={r.ttft_s}s latency={r.latency_s:.2f}s tpot={r.tpot_ms}ms "
                    f"completion={r.completion_tokens} prompt={r.prompt_tokens} "
                    f"cached={r.cached_tokens} finish={r.finish_reason} err={r.error}")

            for r in t.get("warmup_results") or []:
                _dump(r, True)
            for r in t["results"]:
                _dump(r, False)
            log_lines.append(f"  stats: {json.dumps(t['stats'], ensure_ascii=False, default=str)}")

    (ev / "stress.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")
