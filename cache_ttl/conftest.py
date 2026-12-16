"""cache_ttl pytest 配置：CLI 选项、公共 fixtures、缓存基线报告生成钩子。

复用 engineering.core（client/config/recorder），仅报告渲染与套件参数为本套件自有。
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

from engineering.core.client import VendorClient
from engineering.core.config import Settings, from_pytest_config
from engineering.core.recorder import CaseRecord, Collector, build_curl

from cache_ttl.core.prompts import get_cached_tokens
from cache_ttl.core.report import render_cache_html
from glm53selfcheck1.core.evidence import install_evidence_hook, write_evidence

# 会话级单例（在 pytest_configure 中初始化）
SETTINGS: Settings | None = None
COLLECTOR: Collector | None = None
# 原始证据收集（rec fixture 挂钩 attach_result/attach_raw 时追加，sessionfinish 统一落盘）
EVIDENCE: list[dict] = []


@dataclass
class CacheTuning:
    """缓存基线可调参数（CLI > 环境变量 > 默认值）。"""

    warm_tokens: int = 70000        # warm prompt 目标规模（tokens，字符级估算）
    probe_delay: float = 30.0       # 文档步骤②：warm 后等待秒数
    ttl_interval: float = 60.0      # CACHE-02：TTL 达标线间隔（≥60s）
    ttl_full_interval: float = 600.0  # CACHE-03(heavy)：TTL 基线参考间隔（600s）


# --------------------------------------------------------------------- options
def pytest_addoption(parser):
    group = parser.getgroup("gst-cache", "GLM Serving Test 缓存基线验收")
    group.addoption("--base-url", default=None, help="供应商 API base url（如 https://x/v1），或 KST_BASE_URL")
    group.addoption("--api-key", default=None, help="供应商 API key，或 KST_API_KEY")
    group.addoption("--model", default=None, help="供应商模型名（GLM-5.3），或 KST_MODEL")
    group.addoption("--timeout", type=float, default=None, help="单请求读超时秒数，默认 600")
    group.addoption("--include-heavy", action="store_true",
                    help="运行重负载用例（CACHE-03 TTL 600s 基线参考验证）")
    group.addoption("--report-dir", default=None, help="报告输出目录，默认 reports/")
    group.addoption("--warm-tokens", type=int, default=None,
                    help="warm prompt 目标 tokens 规模，默认 70000，或 KST_WARM_TOKENS")
    group.addoption("--probe-delay", type=float, default=None,
                    help="warm 后 probe 前等待秒数，默认 30，或 KST_PROBE_DELAY")
    group.addoption("--ttl-interval", type=float, default=None,
                    help="CACHE-02 TTL 间隔秒数，默认 60，或 KST_TTL_INTERVAL")
    group.addoption("--ttl-full-interval", type=float, default=None,
                    help="CACHE-03 TTL 间隔秒数，默认 600，或 KST_TTL_FULL_INTERVAL")


def pytest_configure(config):
    global SETTINGS, COLLECTOR
    SETTINGS = from_pytest_config(config)
    COLLECTOR = Collector()
    config.addinivalue_line("markers", "heavy: 重负载用例，需 --include-heavy 才运行")


# -------------------------------------------------------------------- fixtures
@pytest.fixture(scope="session")
def settings() -> Settings:
    assert SETTINGS is not None
    return SETTINGS


@pytest.fixture(scope="session")
def client(settings) -> VendorClient:
    problems = settings.validate()
    if problems:
        pytest.fail("配置不完整：\n  - " + "\n  - ".join(problems), pytrace=False)
    return VendorClient(settings.base_url, settings.api_key, settings.model, settings.timeout)


@pytest.fixture(scope="session")
def collector() -> Collector:
    assert COLLECTOR is not None
    return COLLECTOR


@pytest.fixture(scope="session")
def cache_tuning(request) -> CacheTuning:
    opt = request.config

    def _opt(name: str, env: str, default):
        val = opt.getoption(name)
        if val is not None:
            return val
        return type(default)(os.environ.get(env, default))

    return CacheTuning(
        warm_tokens=_opt("--warm-tokens", "KST_WARM_TOKENS", 70000),
        probe_delay=_opt("--probe-delay", "KST_PROBE_DELAY", 30.0),
        ttl_interval=_opt("--ttl-interval", "KST_TTL_INTERVAL", 60.0),
        ttl_full_interval=_opt("--ttl-full-interval", "KST_TTL_FULL_INTERVAL", 600.0),
    )


@pytest.fixture(scope="session")
def smoke_gate(client) -> dict:
    """会话级冒烟门禁：/models + 最小 chat（含 cached_tokens 字段检查）。

    CACHE-00 据此断言；CACHE-01/02/03 据此 skip（避免在不可用端点上烧大 token 请求）。
    """
    gate: dict = {}
    status, body, latency, err = client.get_models()
    gate.update({"models_status": status, "models_error": err,
                 "models_latency_s": round(latency, 3), "models_body": body[:2000]})

    req = {"model": client.model,
           "messages": [{"role": "user", "content": "Say OK and nothing else."}],
           "max_tokens": 8, "stream": False}
    result = client.chat(req, timeout=60)
    gate.update({
        "chat_request": req,
        "chat_ok": result.ok,
        "chat_status": result.status_code,
        "chat_error": result.error,
        "chat_latency_s": round(result.latency_s, 3),
        "chat_usage": result.usage,
        "chat_response": result.response_json if result.response_json is not None else result.raw_text[:2000],
        "has_cached_field": get_cached_tokens(result.usage) is not None,
        "chat_curl": build_curl("POST", client.chat_completions_url, client.masked_headers(), req),
    })
    gate["ok"] = (status == 200) and result.ok
    return gate


@pytest.fixture
def rec(request, collector) -> CaseRecord:
    """每个测试函数一个 CaseRecord；测试结束后自动入库。"""
    node = request.node
    module = node.module.__name__ if node.module else "unknown"
    param_id = node.callspec.id if hasattr(node, "callspec") else ""
    doc = (node.function.__doc__ or "").strip().splitlines()
    title = node.originalname or node.name
    if param_id:
        title = f"{title} [{param_id}]"
    record = CaseRecord(
        suite=module,
        case_id=node.nodeid,
        title=title,
        description=doc[0] if doc else "",
        started_at=time.strftime("%Y-%m-%d %H:%M:%S"),
    )
    install_evidence_hook(record, EVIDENCE)
    node._case_record = record
    yield record
    collector.add(record)


# ----------------------------------------------------------------------- hooks
@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    record: CaseRecord | None = getattr(item, "_case_record", None)
    if record is None:
        if report.when == "setup" and report.skipped:
            record = CaseRecord(
                suite=item.module.__name__ if item.module else "unknown",
                case_id=item.nodeid,
                title=item.name,
                outcome="skipped",
                error=str(report.longrepr)[:2000] if report.longrepr else "",
                started_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            )
            item._pending_skip_record = record
        return report
    if report.when == "call" or (report.when == "setup" and report.failed):
        if report.failed:
            record.outcome = "error" if report.when == "setup" else "failed"
            record.error = str(report.longrepr)[:8000]
        elif report.skipped:
            record.outcome = "skipped"
            if report.longrepr:
                record.error = str(report.longrepr)[:2000]
    return report


def pytest_sessionfinish(session, exitstatus):
    global COLLECTOR, SETTINGS
    collector, settings = COLLECTOR, SETTINGS
    if collector is None:
        return
    if session.config.option.collectonly or not collector.records:
        return
    for item in getattr(session, "items", []):
        pending = getattr(item, "_pending_skip_record", None)
        if pending is not None and not any(r.case_id == pending.case_id for r in collector.records):
            collector.add(pending)
    collector.finish()

    stamp = time.strftime("%Y%m%d_%H%M%S")
    out_dir = Path(settings.report_dir if settings else "reports") / f"cache_ttl_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)

    data_path = out_dir / "report_data.json"
    # 报告命名：<model>_cache_ttl_report_<yyyymmddhhmmss>.html
    safe_model = "".join(c if (c.isalnum() or c in "._-") else "_" for c in (settings.model if settings else "model"))
    file_stamp = stamp.replace("_", "")
    html_path = out_dir / f"{safe_model}_cache_ttl_report_{file_stamp}.html"

    meta = {
        "模型": settings.model if settings else "?",
        "Endpoint": settings.base_url if settings else "?",
        "开始时间": collector.started_at,
        "结束时间": collector.finished_at,
        "含重负载用例": "是" if (settings and settings.include_heavy) else "否",
    }

    payload = collector.to_dict()
    payload["meta"] = meta
    data_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    html_path.write_text(render_cache_html(collector, meta), encoding="utf-8")
    # 原始证据输出：完整请求体（含 70k prompt 全文）、非流式响应、执行日志
    write_evidence(out_dir, EVIDENCE, collector.records, suite="cache_ttl")

    summary = collector.summary()
    judged = [r for r in collector.records
              if r.outcome != "skipped" and (r.extra or {}).get("baseline_judgment")]
    met = sum(1 for r in judged if r.extra["baseline_judgment"].get("met"))
    print("\n" + "=" * 70)
    print("缓存基线验收报告已生成：")
    print(f"  HTML : {html_path}")
    print(f"  JSON : {data_path}")
    print(f"  汇总 : 共 {summary['total']} 例 | 通过 {summary['passed']} | "
          f"失败 {summary['failed']} | 错误 {summary['error']} | "
          f"跳过 {summary['skipped']} | 基线满足 {met}/{len(judged)}")
    print("=" * 70)
