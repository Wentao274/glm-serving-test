"""glm53stresscheck1 专用报告：TTFT 表 + TPOT 表（达标绿/不达标红）+ 每档明细。"""

from __future__ import annotations

import html
import json
from typing import Any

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
.section-title { font-size: 17px; font-weight: 700; margin: 26px 0 10px; }
.section-desc { font-size: 12.5px; color: #6b7280; margin: 0 0 10px; }
table.stress { width: 100%; border-collapse: collapse; background: #fff; font-size: 12.5px;
               box-shadow: 0 1px 2px rgba(0,0,0,.06); }
table.stress th, table.stress td { border: 1px solid #d8dfeb; padding: 6px 9px;
                                   text-align: center; vertical-align: middle; white-space: nowrap; }
table.stress th { background: #e3edfc; color: #1e3a8a; font-weight: 600; }
table.stress td:first-child { text-align: left; }
td.pass { color: #16a34a; font-weight: 700; }
td.fail { color: #dc2626; font-weight: 700; }
td.dim { color: #6b7280; }
details { margin: 10px 0; background: #fff; border-radius: 8px; box-shadow: 0 1px 2px rgba(0,0,0,.06); }
details summary { cursor: pointer; font-size: 13px; font-weight: 700; color: #374151;
                  padding: 10px 14px; user-select: none; }
details .inner { padding: 0 14px 12px; }
table.reqs { width: 100%; border-collapse: collapse; font-size: 11.5px; margin-top: 6px; }
table.reqs th, table.reqs td { border: 1px solid #e5e7eb; padding: 3px 8px; text-align: center; }
table.reqs th { background: #f9fafb; }
"""


def _esc(x: Any) -> str:
    return html.escape(str(x))


def _ms(v: float | None, digits: int = 1) -> str:
    return f"{v:.{digits}f}ms" if v is not None else "—"


def _conclusion(ok: bool, fail_reason: str = "") -> str:
    if ok:
        return "<td class='pass'>达标</td>"
    return f"<td class='fail'>不达标{_esc(fail_reason)}</td>"


def _ttft_row(t: dict) -> str:
    b = t["baseline"]
    s = t["stats"]
    reason = ""
    if s["failed"] > 0:
        reason = f"（{s['failed']} 失败）"
    elif not t["ttft_pass"]:
        reason = "（超线）"
    interval_label = f"{t['label']}（{t['interval']}）" if t.get("label") else t["interval"]
    return (
        "<tr>"
        f"<td>{_esc(interval_label)}</td><td>{t['output_tokens']}</td>"
        f"<td>{t['concurrency']}</td><td>{s['succeeded']}/{s['total']}</td>"
        f"<td>{_ms(s['ttft_avg_ms'])}</td><td>{_ms(s['ttft_p90_ms'])}</td>"
        f"<td class='dim'>{b['ttft_avg']}ms</td><td class='dim'>≤{b['threshold_avg']}ms</td>"
        f"<td class='dim'>{b['ttft_p90']}ms</td><td class='dim'>≤{b['threshold_p90']}ms</td>"
        f"{_conclusion(t['ttft_pass'], reason)}"
        "</tr>"
    )


def _tpot_row(t: dict) -> str:
    s = t["stats"]
    reason = ""
    if s["failed"] > 0:
        reason = f"（{s['failed']} 失败）"
    elif not t["tpot_pass"]:
        reason = "（超线）"
    interval_label = f"{t['label']}（{t['interval']}）" if t.get("label") else t["interval"]
    return (
        "<tr>"
        f"<td>{_esc(interval_label)}</td><td>{t['output_tokens']}</td>"
        f"<td>{t['concurrency']}</td><td>{s['succeeded']}/{s['total']}</td>"
        f"<td>{_ms(s['tpot_avg_ms'], 2)}</td><td>{_ms(s['tpot_p50_ms'], 2)}</td><td>{_ms(s['tpot_p90_ms'], 2)}</td>"
        "<td class='dim'>10ms</td><td class='dim'>≤13ms</td>"
        "<td class='dim'>12ms</td><td class='dim'>≤16ms</td>"
        "<td class='dim'>15ms</td><td class='dim'>≤18ms</td>"
        f"{_conclusion(t['tpot_pass'], reason)}"
        "</tr>"
    )


def _tier_detail(t: dict) -> str:
    rows = []
    for r in t["results"]:
        rows.append(
            "<tr>"
            f"<td>{r.index}</td>"
            f"<td class='{'pass' if r.ok else 'fail'}'>{'OK' if r.ok else 'FAIL'}</td>"
            f"<td>{r.status}</td>"
            f"<td>{_ms(r.ttft_s * 1000 if r.ttft_s is not None else None)}</td>"
            f"<td>{r.latency_s:.2f}s</td>"
            f"<td>{r.completion_tokens}</td>"
            f"<td>{_ms(r.tpot_ms, 2)}</td>"
            f"<td>{r.prompt_tokens}</td><td>{r.cached_tokens}</td>"
            f"<td>{_esc(r.finish_reason)}</td>"
            f"<td style='text-align:left;max-width:360px;white-space:normal'>{_esc((r.error or '')[:160])}</td>"
            "</tr>"
        )
    s = t["stats"]
    warmup = t.get("warmup") or {}
    warmup_note = f"，预热 {warmup.get('requests', 0)} 请求（{warmup.get('succeeded', 0)} 成功，不计入统计）" if warmup.get("requests") else ""
    return (
        f"<details><summary>{_esc(t['interval'])} 明细（{s['succeeded']}/{s['total']} 成功，"
        f"prompt_tokens {s['prompt_tokens_min']}~{s['prompt_tokens_max']}，"
        f"平均缓存读取 {s['cached_tokens_avg']}{warmup_note}）</summary><div class='inner'>"
        "<table class='reqs'><tr><th>#</th><th>结果</th><th>HTTP</th><th>TTFT</th><th>总耗时</th>"
        "<th>completion</th><th>TPOT</th><th>prompt_tokens</th><th>cached_tokens</th>"
        "<th>finish</th><th>错误</th></tr>"
        f"{''.join(rows)}</table></div></details>"
    )


def render_stress_html(tiers: list[dict], meta: dict[str, Any]) -> str:
    total = sum(t["stats"]["total"] for t in tiers)
    failed = sum(t["stats"]["failed"] for t in tiers)
    ttft_ok = sum(1 for t in tiers if t["ttft_pass"])
    tpot_ok = sum(1 for t in tiers if t["tpot_pass"])
    all_pass = ttft_ok == len(tiers) and tpot_ok == len(tiers)
    verdict_cls = "pass" if all_pass else "fail"
    verdict_text = "总体判定：TTFT / TPOT 全部档位达标" if all_pass else "总体判定：存在未达标档位"
    verdict_sub = (f"TTFT 达标 {ttft_ok}/{len(tiers)} 档；TPOT 达标 {tpot_ok}/{len(tiers)} 档；"
                   f"请求 {total}（失败 {failed}）")
    meta_rows = " &nbsp; ".join(
        f"<span>{_esc(k)}: <code>{_esc(v)}</code></span>" for k, v in meta.items()
    )
    _model = str(meta.get("模型") or "?")
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>{_esc(_model)} - TTFT / TPOT 性能基线测试报告</title>
<style>{_CSS}</style>
</head>
<body>
<div class="header">
  <h1>{_esc(_model)} - TTFT / TPOT 性能基线测试报告</h1>
  <div class="meta">{meta_rows}</div>
</div>
<div class="container">
  <div class="verdict {verdict_cls}">{_esc(verdict_text)}<small>{_esc(verdict_sub)}</small></div>

  <div class="section-title">第一部分：TTFT 基线测试结论（按输入长度分档）</div>
  <p class="section-desc">判定规则：TTFT avg ≤ 达标线 avg（基线×1.3）且 TTFT p90 ≤ 达标线 P90（基线×1.5），且该档全部请求成功。测试条件：stream=true、max_tokens={tiers[0].get('output_tokens', 512)}、并发={tiers[0].get('concurrency', 10)}、每档请求数={tiers[0].get('requests', 50)}。</p>
  <table class="stress">
    <tr><th>输入长度区间</th><th>输出长度</th><th>并发数</th><th>成功/总请求数</th>
        <th>TTFT avg（实测）</th><th>TTFT p90（实测）</th>
        <th>TTFT 基线 avg</th><th>TTFT 达标线 avg</th>
        <th>TTFT 基线 p90</th><th>TTFT 达标线 P90</th><th>测试结论</th></tr>
    {''.join(_ttft_row(t) for t in tiers)}
  </table>

  <div class="section-title">第二部分：TPOT 基线测试结论（按输入长度分档）</div>
  <p class="section-desc">判定规则：TPOT avg ≤ 13ms 且 P50 ≤ 16ms 且 P90 ≤ 18ms（基线×1.3），且该档全部请求成功。TPOT 口径：(总耗时 − TTFT) / (completion_tokens − 1)。</p>
  <table class="stress">
    <tr><th>输入长度区间</th><th>输出长度</th><th>并发数</th><th>成功/总请求数</th>
        <th>TPOT avg（实测）</th><th>TPOT P50（实测）</th><th>TPOT P90（实测）</th>
        <th>TPOT 基线 avg</th><th>TPOT 达标线 avg</th>
        <th>TPOT 基线 P50</th><th>TPOT 达标线 P50</th>
        <th>TPOT 基线 P90</th><th>TPOT 达标线 P90</th><th>测试结论</th></tr>
    {''.join(_tpot_row(t) for t in tiers)}
  </table>

  <div class="section-title">第三部分：每档请求明细（TTFT / TPOT / 缓存命中 / 错误）</div>
  {''.join(_tier_detail(t) for t in tiers)}
</div>
</body>
</html>"""


def build_summary(tiers: list[dict]) -> dict:
    """gen_stats 兼容的 summary.json（judgments 按档判定，total_requests 为实际请求数）。"""
    return {
        "total_requests": sum(t["stats"]["total"] for t in tiers),
        "quality_incident_count": sum(t["stats"]["failed"] for t in tiers),
        "judgments": {
            "ttft": [{"tier": t["label"], "passed": bool(t["ttft_pass"])} for t in tiers],
            "tpot": [{"tier": t["label"], "passed": bool(t["tpot_pass"])} for t in tiers],
        },
    }
