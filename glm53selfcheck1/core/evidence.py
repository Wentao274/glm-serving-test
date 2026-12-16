"""glm53selfcheck1 原始证据输出：完整请求体、原始 SSE、执行日志。

通过 rec fixture 安装 attach_result/attach_raw 挂钩，把每次调用的原始数据追加到
会话级 EVIDENCE 列表；sessionfinish 统一落盘：
  evidence/
    requests.jsonl          每次调用的完整记录（请求体、响应、usage、计时、错误）
    selfcheck.log           每用例/每请求/断言失败的执行日志
    prompts/<case>__req<i>.txt   大 content 全文（>200KB 时独立保存并记录引用）
    responses/<case>__req<i>.sse  原始 SSE 流（截断 256KB）
    README.txt              证据结构说明
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

_BIG_CONTENT = 200_000  # 大 content 独立保存阈值（字符）

_README_TEMPLATE = """{suite} 原始证据说明
==============================

1. requests.jsonl：每次 API 调用一条完整 JSON 记录：
   - case_id：pytest 用例 nodeid；seq：该用例内第几次调用（含多步/多轮）。
   - request：完整请求体（model/messages/max_tokens/stream/tools 等）。
     大 content（>200KB 字符）全文另存 prompts/<case>__req<seq>.txt，
     request 中以 prompt_file/chars/sha256 引用，可精确重建。
   - http_status / ok / finish_reason / error / latency_s / ttft_s。
   - usage：服务端原生计量；response_json：重组响应对象；
     response_headers：响应头（脱敏显示于报告，原始值见本文件）。
   - sse_file：原始 SSE 流文件路径（流式请求）。
   - prompt_file：大 content 全文路径（如有）。

2. {log_name}：每用例开始/结束、每请求指标、失败断言与错误详情的执行日志。

3. responses/<case>__req<seq>.sse：原始 SSE 流（data: chunk 原文，截断 256KB）。
"""


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)[:180]


def install_evidence_hook(record, evidence: list[dict]) -> None:
    """在 CaseRecord 上挂钩 attach_result/attach_raw，追加原始证据到会话列表。"""
    seq = {"n": 0}
    orig_result = record.attach_result
    orig_raw = record.attach_raw

    def attach_result(request_body, result, url, masked_headers):
        seq["n"] += 1
        evidence.append({
            "case_id": record.case_id, "seq": seq["n"], "kind": "chat",
            "request_body": request_body, "result": result,
            "url": url, "masked_headers": masked_headers,
        })
        return orig_result(request_body, result, url, masked_headers)

    def attach_raw(method, url, masked_headers, status, body_text, latency_s, error=None):
        seq["n"] += 1
        evidence.append({
            "case_id": record.case_id, "seq": seq["n"], "kind": "raw",
            "method": method, "url": url, "status": status,
            "body_text": body_text, "latency_s": latency_s, "error": error,
            "masked_headers": masked_headers,
        })
        return orig_raw(method, url, masked_headers, status, body_text, latency_s, error)

    record.attach_result = attach_result
    record.attach_raw = attach_raw


def _dump_request_body(body: dict, case_id: str, seq: int, ev: Path) -> tuple[dict, str | None]:
    """大 content 独立保存，返回 (body_for_json, prompt_file_or_None)。"""
    if not isinstance(body, dict):
        return body, None
    messages = body.get("messages")
    if not isinstance(messages, list):
        return body, None
    prompt_file = None
    new_messages = []
    for m in messages:
        m = dict(m)
        content = m.get("content")
        if isinstance(content, str) and len(content) > _BIG_CONTENT:
            if prompt_file is None:
                prompt_dir = ev / "prompts"
                prompt_dir.mkdir(exist_ok=True)
                prompt_file = f"prompts/{_safe(case_id)}__req{seq}.txt"
                (ev / prompt_file).write_text(content, encoding="utf-8")
            m["content"] = {
                "prompt_file": prompt_file,
                "chars": len(content),
                "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
                "head": content[:300],
                "tail": content[-300:],
            }
        new_messages.append(m)
    if prompt_file is not None:
        body = dict(body)
        body["messages"] = new_messages
    return body, prompt_file


def write_evidence(out_dir: Path, evidence: list[dict], records: list,
                   suite: str = "selfcheck1") -> None:
    ev = out_dir / "evidence"
    ev.mkdir(parents=True, exist_ok=True)
    log_name = f"{suite}.log"
    (ev / "README.txt").write_text(
        _README_TEMPLATE.format(suite=suite, log_name=log_name), encoding="utf-8")
    log_lines: list[str] = []

    with (ev / "requests.jsonl").open("w", encoding="utf-8") as jf:
        for item in evidence:
            case_id, seq = item["case_id"], item["seq"]
            if item["kind"] == "chat":
                body, prompt_file = _dump_request_body(item["request_body"], case_id, seq, ev)
                r = item["result"]
                sse_rel = None
                if r.stream:
                    resp_dir = ev / "responses"
                    resp_dir.mkdir(exist_ok=True)
                    sse_rel = f"responses/{_safe(case_id)}__req{seq}.sse"
                    (ev / sse_rel).write_text((r.raw_text or "")[:262144], encoding="utf-8")
                record = {
                    "case_id": case_id, "seq": seq,
                    "url": item["url"], "headers": item["masked_headers"],
                    "request": body,
                    "prompt_file": prompt_file,
                    "http_status": r.status_code, "ok": r.ok and not r.error,
                    "finish_reason": r.finish_reason, "error": r.error,
                    "latency_s": r.latency_s, "ttft_s": r.ttft_s,
                    "usage": r.usage, "response_json": r.response_json,
                    "response_headers": r.response_headers,
                    "sse_file": sse_rel,
                }
                log_lines.append(
                    f"{case_id} req#{seq} status={r.status_code} "
                    f"ttft={r.ttft_s}s latency={r.latency_s:.2f}s finish={r.finish_reason} "
                    f"usage={json.dumps(r.usage, ensure_ascii=False)} err={r.error}")
            else:
                record = {
                    "case_id": case_id, "seq": seq,
                    "method": item["method"], "url": item["url"],
                    "headers": item["masked_headers"],
                    "http_status": item["status"], "latency_s": item["latency_s"],
                    "error": item["error"], "body_text": item["body_text"][:20000],
                }
                log_lines.append(f"{case_id} raw#{seq} {item['method']} status={item['status']} err={item['error']}")
            jf.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

        # 补充 phases 阶段证据（缓存 warm/probe 等不走 attach_result 的阶段，完整请求体）
        for rec in records:
            for ph in (rec.extra or {}).get("phases") or []:
                req = ph.get("request")
                if not isinstance(req, dict):
                    continue
                body, prompt_file = _dump_request_body(
                    req, rec.case_id, f"phase_{ph.get('name', 'x')}", ev)
                record = {
                    "case_id": rec.case_id, "phase": ph.get("name"),
                    "ts": ph.get("ts"), "latency_s": ph.get("latency_s"),
                    "request": body, "prompt_file": prompt_file,
                    "usage": ph.get("usage"), "response": ph.get("response"),
                }
                jf.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
                log_lines.append(f"{rec.case_id} phase={ph.get('name')} "
                                 f"usage={json.dumps(ph.get('usage'), ensure_ascii=False)}")

    # 用例结果与失败断言日志
    for rec in records:
        log_lines.append(f"CASE {rec.case_id} outcome={rec.outcome} title={rec.title}")
        for a in rec.assertions:
            if not a.passed:
                log_lines.append(f"  ASSERT-FAIL{'(soft)' if a.soft else ''}: {a.name} | {a.detail[:300]}")
        if rec.error:
            log_lines.append(f"  ERROR: {rec.error[:500]}")

    (ev / log_name).write_text("\n".join(log_lines) + "\n", encoding="utf-8")
