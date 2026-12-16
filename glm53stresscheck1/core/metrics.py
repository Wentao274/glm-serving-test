"""TTFT/TPOT 统计：avg/P50/P90、成功率、prompt/cached tokens 汇总。"""

from __future__ import annotations

from .stress import ReqResult


def percentile(values: list[float], p: float) -> float | None:
    """线性插值百分位（p ∈ [0,100]），空列表返回 None。"""
    if not values:
        return None
    vs = sorted(values)
    if len(vs) == 1:
        return vs[0]
    k = (len(vs) - 1) * p / 100.0
    lo, hi = int(k), min(int(k) + 1, len(vs) - 1)
    frac = k - lo
    return vs[lo] + (vs[hi] - vs[lo]) * frac


def summarize(results: list[ReqResult]) -> dict:
    ok = [r for r in results if r.ok]
    failed = [r for r in results if not r.ok]
    ttfts = [r.ttft_s * 1000 for r in ok if r.ttft_s is not None]
    tpots = [r.tpot_ms for r in ok if r.tpot_ms is not None]
    avg = (lambda xs: sum(xs) / len(xs) if xs else None)
    pt = [r.prompt_tokens for r in ok if r.prompt_tokens]
    cached = [r.cached_tokens for r in ok]
    return {
        "total": len(results),
        "succeeded": len(ok),
        "failed": len(failed),
        "ttft_avg_ms": round(avg(ttfts), 1) if ttfts else None,
        "ttft_p90_ms": round(percentile(ttfts, 90), 1) if ttfts else None,
        "tpot_avg_ms": round(avg(tpots), 2) if tpots else None,
        "tpot_p50_ms": round(percentile(tpots, 50), 2) if tpots else None,
        "tpot_p90_ms": round(percentile(tpots, 90), 2) if tpots else None,
        "prompt_tokens_min": min(pt) if pt else None,
        "prompt_tokens_max": max(pt) if pt else None,
        "prompt_tokens_avg": round(avg(pt), 0) if pt else None,
        "cached_tokens_avg": round(avg(cached), 0) if cached else None,
        "errors": [{"index": r.index, "status": r.status, "error": (r.error or "")[:300]}
                   for r in failed],
    }
