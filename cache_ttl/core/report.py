"""cache_ttl 专用 HTML 报告渲染：两段式布局，不与官方比对。

第一部分：测试结果汇总（用例编号 / 测试标题 / 基线值 / 达标线 / 实测值 / 测试结果 / 是否满足基线）
第二部分：测试详情（缓存命中率与 TTL 满足基线的过程证据：warm/probe usage、
          命中率计算、等待时间线、断言明细、截断请求与 curl 复现命令）

数据源：每个用例将判定信息写入 rec.extra["baseline_judgment"]，
过程证据写入 rec.extra["phases"]（warm / 等待等阶段），probe 请求走标准 attach_result。
"""

from __future__ import annotations

import html
import json
from typing import Any

from engineering.core.recorder import Collector, CaseRecord

# HTML 中单个字段的最大展示字符数（完整内容见 report_data.json）
_MAX_HTML_FIELD = 65536

_CSS = """
* { box-sizing: border-box; }
body { font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif;
       margin: 0; background: #f3f4f6; color: #111827; }
.header { background: #111827; color: #f9fafb; padding: 20px 32px; }
.header h1 { margin: 0 0 8px; font-size: 20px; }
.header .meta { font-size: 12px; color: #9ca3af; line-height: 1.7; }
.header .meta code { color: #e5e7eb; background: #374151; padding: 1px 6px; border-radius: 4px; }
.container { padding: 16px 32px 48px; }
.verdict { border-radius: 8px; padding: 14px 20px; margin: 16px 0; color: #fff;
           font-size: 16px; font-weight: 700; }
.verdict.pass { background: #16a34a; }
.verdict.fail { background: #dc2626; }
.verdict small { display: block; font-size: 12px; font-weight: 400; margin-top: 4px; opacity: .92; }
.section-title { font-size: 17px; font-weight: 700; margin: 26px 0 10px; color: #111827; }
.section-desc { font-size: 12.5px; color: #6b7280; margin: 0 0 10px; }
table.baseline { width: 100%; border-collapse: collapse; background: #fff; font-size: 13px;
                 box-shadow: 0 1px 2px rgba(0,0,0,.06); }
table.baseline th, table.baseline td { border: 1px solid #d8dfeb; padding: 7px 12px;
                                       text-align: left; vertical-align: top; }
table.baseline th { background: #e3edfc; color: #1e3a8a; font-weight: 600; white-space: nowrap; }
td.met { color: #16a34a; font-weight: 700; white-space: nowrap; }
td.notmet { color: #dc2626; font-weight: 700; white-space: nowrap; }
td.na { color: #6b7280; white-space: nowrap; }
.badge { display: inline-block; min-width: 56px; text-align: center; font-size: 11px;
         font-weight: 700; color: #fff; border-radius: 4px; padding: 2px 8px; }
.badge.passed { background: #16a34a; } .badge.failed { background: #dc2626; }
.badge.error { background: #b45309; } .badge.skipped { background: #6b7280; }
.case { background: #fff; border-radius: 8px; margin-bottom: 10px;
        box-shadow: 0 1px 2px rgba(0,0,0,.06); overflow: hidden; }
.case-head { display: flex; align-items: center; gap: 10px; padding: 10px 14px; cursor: pointer; }
.case-head:hover { background: #f9fafb; }
.case-title { font-size: 13px; font-weight: 600; flex: 1; word-break: break-all; }
.case-time { font-size: 11px; color: #6b7280; white-space: nowrap; }
.case-body { display: none; border-top: 1px solid #e5e7eb; padding: 12px 16px; }
.case.open .case-body { display: block; }
.kv { font-size: 12px; color: #4b5563; margin-bottom: 8px; }
.kv b { color: #111827; }
.judge-box { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 6px;
             padding: 10px 14px; margin: 8px 0 12px; font-size: 12.5px; }
.judge-box table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
.judge-box th, .judge-box td { padding: 3px 10px 3px 0; text-align: left; vertical-align: top;
                               border: none; }
.judge-box th { color: #6b7280; font-weight: 600; white-space: nowrap; width: 72px; }
table.assertions { width: 100%; border-collapse: collapse; margin: 8px 0 12px; font-size: 12px; }
table.assertions th, table.assertions td { border: 1px solid #e5e7eb; padding: 5px 8px; text-align: left; }
table.assertions th { background: #f9fafb; }
td.ok { color: #16a34a; font-weight: 700; } td.ng { color: #dc2626; font-weight: 700; }
td.warn { color: #d97706; font-weight: 700; }
details { margin: 6px 0; }
details summary { cursor: pointer; font-size: 12px; font-weight: 600; color: #374151;
                  padding: 4px 0; user-select: none; }
.phase { border-left: 3px solid #93c5fd; padding: 2px 0 2px 12px; margin: 10px 0; }
.phase-name { font-size: 12.5px; font-weight: 700; color: #1e3a8a; }
pre { background: #0b1021; color: #d1e7ff; border-radius: 6px; padding: 10px 12px;
      font-size: 11px; line-height: 1.55; overflow: auto; max-height: 480px;
      white-space: pre-wrap; word-break: break-all; }
pre.error { background: #2d0a0a; color: #ffb4b4; }
.toolbar { margin: 12px 0 16px; }
.toolbar button { border: 1px solid #d1d5db; background: #fff; border-radius: 6px;
                  padding: 6px 14px; cursor: pointer; font-size: 13px; }
"""

_JS = """
function toggleCase(el) { el.closest('.case').classList.toggle('open'); }
function expandAll(open) {
  document.querySelectorAll('.case').forEach(c => c.classList.toggle('open', open));
}
"""


def _esc(s: Any) -> str:
    return html.escape(str(s))


def _pretty(obj: Any) -> str:
    if isinstance(obj, (dict, list)):
        text = json.dumps(obj, ensure_ascii=False, indent=2)
    else:
        text = str(obj)
    if len(text) > _MAX_HTML_FIELD:
        text = text[:_MAX_HTML_FIELD] + (
            f"\n\n... [已截断，原始长度 {len(text)} 字符，完整内容见 report_data.json]"
        )
    return text


def _judgment(rec: CaseRecord) -> dict | None:
    j = (rec.extra or {}).get("baseline_judgment")
    return j if isinstance(j, dict) else None


def _met_cell(j: dict | None, outcome: str) -> str:
    if outcome == "skipped":
        return "<td class='na'>⏭ 未执行（跳过）</td>"
    if j is None:
        return "<td class='na'>—</td>"
    if j.get("met"):
        return "<td class='met'>✅ 满足基线</td>"
    return "<td class='notmet'>❌ 不满足基线</td>"


def _render_summary_table(records: list[CaseRecord]) -> str:
    """第一部分：测试结果汇总。"""
    rows = []
    for rec in records:
        j = _judgment(rec) or {}
        case_no = j.get("case_no") or rec.title.split(" ", 1)[0]
        rows.append(
            "<tr>"
            f"<td style='white-space:nowrap'>{_esc(case_no)}</td>"
            f"<td>{_esc(j.get('metric') or rec.title)}</td>"
            f"<td style='white-space:nowrap'>{_esc(j.get('baseline', '—'))}</td>"
            f"<td style='white-space:nowrap'>{_esc(j.get('threshold', '—'))}</td>"
            f"<td>{_esc(j.get('measured', '—'))}</td>"
            f"<td><span class='badge {rec.outcome}'>{rec.outcome.upper()}</span></td>"
            f"{_met_cell(j, rec.outcome)}"
            "</tr>"
        )
    return (
        "<table class='baseline'>"
        "<tr><th>用例编号</th><th>测试标题</th><th>基线值</th><th>达标线</th>"
        "<th>实测值</th><th>测试结果</th><th>是否满足基线</th></tr>"
        f"{''.join(rows)}</table>"
    )


def _render_judge_box(rec: CaseRecord) -> str:
    j = _judgment(rec)
    if not j:
        return ""
    met_text = "✅ 满足基线" if j.get("met") else "❌ 不满足基线"
    if rec.outcome == "skipped":
        met_text = "⏭ 未执行（跳过）"
    return (
        "<div class='judge-box'><table>"
        f"<tr><th>用例编号</th><td>{_esc(j.get('case_no', '—'))}</td></tr>"
        f"<tr><th>指标</th><td>{_esc(j.get('metric', '—'))}</td></tr>"
        f"<tr><th>基线值</th><td>{_esc(j.get('baseline', '—'))}</td></tr>"
        f"<tr><th>达标线</th><td>{_esc(j.get('threshold', '—'))}</td></tr>"
        f"<tr><th>实测值</th><td>{_esc(j.get('measured', '—'))}</td></tr>"
        f"<tr><th>判定</th><td>{_esc(met_text)}</td></tr>"
        "</table></div>"
    )


def _render_assertions(rec: CaseRecord) -> str:
    if not rec.assertions:
        return ""
    rows = []
    for a in rec.assertions:
        if a.soft and not a.passed:
            cls, mark = "warn", "警告"
        elif a.passed:
            cls, mark = "ok", "通过"
        else:
            cls, mark = "ng", "失败"
        soft_tag = " <small>[soft]</small>" if a.soft else ""
        rows.append(
            f"<tr><td class='{cls}'>{mark}</td><td>{_esc(a.name)}{soft_tag}</td>"
            f"<td>{_esc(a.detail)}</td></tr>"
        )
    return (
        "<table class='assertions'><tr><th style='width:56px'>结果</th>"
        f"<th style='width:340px'>断言</th><th>明细</th></tr>{''.join(rows)}</table>"
    )


def _render_phase(ph: dict) -> str:
    """warm / 等待 等过程阶段（证据）。"""
    head = f"<div class='phase-name'>{_esc(ph.get('name', '阶段'))}</div>"
    bits = []
    if ph.get("ts"):
        bits.append(f"时间 {ph['ts']}")
    if ph.get("latency_s") is not None:
        bits.append(f"耗时 {ph['latency_s']}s")
    meta = f"<div class='kv'>{_esc(' | '.join(bits))}</div>" if bits else ""
    body = []
    if ph.get("detail"):
        body.append(f"<div class='kv'>{_esc(ph['detail'])}</div>")
    if ph.get("usage"):
        body.append(
            "<details open><summary>usage（服务端计量）</summary>"
            f"<pre>{_esc(_pretty(ph['usage']))}</pre></details>"
        )
    if ph.get("curl"):
        body.append(
            "<details><summary>复现命令 (curl，prompt 已截断)</summary>"
            f"<pre>{_esc(ph['curl'])}</pre></details>"
        )
    if ph.get("request") is not None:
        body.append(
            "<details><summary>请求 (Request，prompt 已截断)</summary>"
            f"<pre>{_esc(_pretty(ph['request']))}</pre></details>"
        )
    if ph.get("response") is not None:
        body.append(
            "<details><summary>响应 (Response)</summary>"
            f"<pre>{_esc(_pretty(ph['response']))}</pre></details>"
        )
    return f"<div class='phase'>{head}{meta}{''.join(body)}</div>"


def _render_case(rec: CaseRecord) -> str:
    """第二部分：单用例详情卡片。"""
    j = _judgment(rec) or {}
    title = f"{j.get('case_no', '')} {rec.title}".strip()
    timing = []
    if rec.latency_s is not None:
        timing.append(f"Probe 耗时 {rec.latency_s}s")
    if rec.usage:
        usage_bits = ", ".join(
            f"{k}={rec.usage[k]}" for k in
            ("prompt_tokens", "cached_tokens", "completion_tokens", "total_tokens")
            if k in rec.usage
        )
        if usage_bits:
            timing.append(usage_bits)

    parts = [
        f"<div class='case' data-status='{rec.outcome}'>",
        f"<div class='case-head' onclick='toggleCase(this)'>",
        f"<span class='badge {rec.outcome}'>{rec.outcome.upper()}</span>",
        f"<span class='case-title'>{_esc(title)}</span>",
        f"<span class='case-time'>{_esc(' | '.join(timing))}</span>",
        "</div><div class='case-body'>",
    ]
    if rec.description:
        parts.append(f"<div class='kv'><b>说明：</b>{_esc(rec.description)}</div>")
    parts.append(f"<div class='kv'><b>用例：</b>{_esc(rec.case_id)}</div>")
    parts.append(_render_judge_box(rec))
    if rec.extra.get("compute"):
        parts.append(f"<div class='kv'><b>判定计算：</b>{_esc(rec.extra['compute'])}</div>")
    if rec.extra.get("timeline"):
        parts.append(f"<div class='kv'><b>时间线：</b>{_esc(rec.extra['timeline'])}</div>")
    parts.append(_render_assertions(rec))
    for ph in rec.extra.get("phases") or []:
        parts.append(_render_phase(ph))
    if rec.error and rec.outcome in ("failed", "error", "skipped"):
        label = "跳过原因" if rec.outcome == "skipped" else "错误信息"
        parts.append(
            f"<details open><summary>{label}</summary>"
            f"<pre class='error'>{_esc(_pretty(rec.error))}</pre></details>"
        )
    if rec.request is not None:
        curl_cmd = rec.request.get("curl") if isinstance(rec.request, dict) else None
        if curl_cmd:
            parts.append(
                "<details><summary>Probe 复现命令 (curl，prompt 已截断)</summary>"
                f"<pre>{_esc(curl_cmd)}</pre></details>"
            )
        parts.append(
            "<details><summary>Probe 请求 (Request，prompt 已截断)</summary>"
            f"<pre>{_esc(_pretty(rec.request))}</pre></details>"
        )
    if rec.response is not None:
        parts.append(
            "<details open><summary>Probe 响应 (Response)</summary>"
            f"<pre>{_esc(_pretty(rec.response))}</pre></details>"
        )
    parts.append("</div></div>")
    return "".join(parts)


def render_cache_html(collector: Collector, meta: dict[str, Any]) -> str:
    records = collector.records
    summary = collector.summary()

    judged = [r for r in records if r.outcome != "skipped" and _judgment(r) is not None]
    met_n = sum(1 for r in judged if _judgment(r).get("met"))
    overall_pass = (
        summary.get("failed", 0) == 0
        and summary.get("error", 0) == 0
        and all(_judgment(r).get("met") for r in judged)
    )
    verdict_cls = "pass" if overall_pass else "fail"
    verdict_text = "总体判定：满足缓存基线要求" if overall_pass else "总体判定：不满足缓存基线要求"
    verdict_sub = (
        f"硬性基线项满足 {met_n}/{len(judged)}；"
        f"用例 通过 {summary.get('passed', 0)} / 失败 {summary.get('failed', 0)} / "
        f"错误 {summary.get('error', 0)} / 跳过 {summary.get('skipped', 0)}"
    )

    meta_rows = " &nbsp; ".join(
        f"<span>{_esc(k)}: <code>{_esc(v)}</code></span>" for k, v in meta.items()
    )
    _model = str(meta.get("模型") or "?")
    case_cards = "".join(_render_case(r) for r in records)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>{_esc(_model)} - 缓存基线测试报告</title>
<style>{_CSS}</style>
</head>
<body>
<div class="header">
  <h1>{_esc(_model)} - 缓存基线测试报告</h1>
  <div class="meta">{meta_rows}</div>
</div>
<div class="container">
  <div class="verdict {verdict_cls}">{_esc(verdict_text)}<small>{_esc(verdict_sub)}</small></div>

  <div class="section-title">第一部分：测试结果汇总</div>
  <p class="section-desc">依据《GLM-5.3 供应商自测基线标准》三、缓存基线：缓存命中率（90% 前缀重复）基线 87–90%、达标线 ≥ 80%；TTL 基线 ~10min（600s 仍命中）、达标线 ≥ 60s。</p>
  {_render_summary_table(records)}

  <div class="section-title">第二部分：测试详情（缓存命中率 / TTL 基线证据）</div>
  <p class="section-desc">每个用例的 Warm/Probe 过程、服务端 usage 计量、命中率计算与 TTL 时间线证据（70k tokens prompt 原文不入报告，统一截断展示）。</p>
  <div class="toolbar">
    <button onclick="expandAll(true)">全部展开</button>
    <button onclick="expandAll(false)">全部收起</button>
  </div>
  {case_cards}
</div>
<script>{_JS}</script>
</body>
</html>"""
