"""glm53selfcheck1 pytest 配置：CLI 选项、公共 fixtures、报告生成钩子。

复用 engineering.core（client/config/recorder/report），报告目录与模块标题为本套件自有。
报告包含每 case 的描述、预期、脱敏请求、HTTP、具体返回内容、原生 usage、
完整错误、流式终态与多步证据（对应检查项 #10 的交付要求）。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from engineering.core.client import VendorClient
from engineering.core.config import Settings, from_pytest_config
from engineering.core.recorder import CaseRecord, Collector
from engineering.core.report import render_html

from glm53selfcheck1.core.module_titles import MODULE_TITLES
from glm53selfcheck1.core.protocols import MessagesClient, ResponsesClient, endpoints
from glm53selfcheck1.core.evidence import install_evidence_hook, write_evidence

# 会话级单例（在 pytest_configure 中初始化）
SETTINGS: Settings | None = None
COLLECTOR: Collector | None = None
# 原始证据收集（rec fixture 挂钩 attach_result/attach_raw 时追加，sessionfinish 统一落盘）
EVIDENCE: list[dict] = []


# --------------------------------------------------------------------- options
def pytest_addoption(parser):
    group = parser.getgroup("gst-selfcheck1", "GLM-5.3 自测二（1201 五、功能兼容性要求）")
    group.addoption("--base-url", default=None, help="供应商 API base url（如 https://x/v1），或 KST_BASE_URL")
    group.addoption("--api-key", default=None, help="供应商 API key，或 KST_API_KEY")
    group.addoption("--model", default=None, help="供应商模型名（GLM-5.3），或 KST_MODEL")
    group.addoption("--official-base-url", default=None,
                    help="原厂 API base url（#13 输入 Token 专项对齐对照端，未配置则 #13 SKIPPED）")
    group.addoption("--official-api-key", default=None, help="原厂 API key（可选）")
    group.addoption("--official-model", default=None, help="原厂模型名（可选）")
    group.addoption("--timeout", type=float, default=None, help="单请求读超时秒数，默认 600")
    group.addoption("--include-heavy", action="store_true",
                    help="运行重负载用例（#11 完整 1 小时流式保活验证）")
    group.addoption("--report-dir", default=None, help="报告输出目录，默认 reports/")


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
def official_client(settings) -> VendorClient | None:
    """#13 输入 Token 对齐的官方对照端（未配置时相关用例 SKIPPED）。"""
    if not settings.has_official:
        return None
    return VendorClient(settings.official_base_url, settings.official_api_key,
                        settings.official_model, settings.timeout)


# ---------------------------------------------------- Responses / Messages 协议
@pytest.fixture(scope="session")
def responses_client(settings) -> ResponsesClient:
    """供应商 OpenAI Responses 协议客户端（端点由 base_url 自动拼接）。"""
    eps = endpoints(settings.base_url)
    return ResponsesClient(eps["responses"], settings.api_key, settings.model, settings.timeout)


@pytest.fixture(scope="session")
def messages_client(settings) -> MessagesClient:
    """供应商 Anthropic Messages 协议客户端（端点由 base_url 自动拼接）。"""
    eps = endpoints(settings.base_url)
    return MessagesClient(eps["messages"], settings.api_key, settings.model, settings.timeout)


@pytest.fixture(scope="session")
def official_responses_client(settings) -> ResponsesClient | None:
    if not settings.has_official:
        return None
    eps = endpoints(settings.official_base_url)
    return ResponsesClient(eps["responses"], settings.official_api_key,
                           settings.official_model, settings.timeout)


@pytest.fixture(scope="session")
def official_messages_client(settings) -> MessagesClient | None:
    if not settings.has_official:
        return None
    eps = endpoints(settings.official_base_url)
    return MessagesClient(eps["messages"], settings.official_api_key,
                          settings.official_model, settings.timeout)


@pytest.fixture(scope="session")
def collector() -> Collector:
    assert COLLECTOR is not None
    return COLLECTOR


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
    out_dir = Path(settings.report_dir if settings else "reports") / f"glm53selfcheck1_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)

    data_path = out_dir / "report_data.json"
    # 报告命名：<model>_selfcheck1_report_<yyyymmddhhmmss>.html
    safe_model = "".join(c if (c.isalnum() or c in "._-") else "_" for c in (settings.model if settings else "model"))
    file_stamp = stamp.replace("_", "")
    lane_prefix = "official_" if os.environ.get("KST_LANE") == "official" else ""
    html_path = out_dir / f"{safe_model}_{lane_prefix}selfcheck1_report_{file_stamp}.html"

    _eps = endpoints(settings.base_url) if settings else {}
    meta = {
        "套件": "glm53selfcheck1（1201 五、功能兼容性要求 16 检查项）",
        "模型": settings.model if settings else "?",
        "Endpoint": settings.base_url if settings else "?",
        "协议范围": "Chat / Responses / Messages 三协议（端点由 base_url 自动拼接）",
        "Chat 端点": _eps.get("chat", "?"),
        "Responses 端点": _eps.get("responses", "?"),
        "Messages 端点": _eps.get("messages", "?"),
        "部署版本": os.environ.get("KST_DEPLOY_VERSION", "未提供（以 /models 与响应回显为准）"),
        "官方对照端": (settings.official_base_url if settings and settings.has_official else "未配置（#13 SKIPPED）"),
        "开始时间": collector.started_at,
        "结束时间": collector.finished_at,
        "含重负载用例": "是" if (settings and settings.include_heavy) else "否",
    }

    payload = collector.to_dict()
    payload["meta"] = meta
    data_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    html_path.write_text(render_html(collector, meta, module_titles=MODULE_TITLES), encoding="utf-8")
    # 原始证据输出：完整请求体、原始 SSE、执行日志（供客户复核与审计）
    write_evidence(out_dir, EVIDENCE, collector.records)

    summary = collector.summary()
    print("\n" + "=" * 70)
    print("GLM-5.3 自测二（功能兼容性要求）报告已生成：")
    print(f"  HTML : {html_path}")
    print(f"  JSON : {data_path}")
    print(f"  汇总 : 共 {summary['total']} 例 | 通过 {summary['passed']} | "
          f"失败 {summary['failed']} | 错误 {summary['error']} | "
          f"跳过 {summary['skipped']} | 软性警告 {summary['soft_warnings']}")
    print("=" * 70)
