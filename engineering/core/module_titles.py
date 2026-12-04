"""GLM 工程验收模块名 → 中文标题（用于报告分组头展示；未映射时回退原模块名）。"""

from __future__ import annotations

MODULE_TITLES = {
    "test_00_smoke_connectivity": "前置冒烟",
    "test_01_protocol_format": "协议格式",
    "test_01_thinking_mode": "Thinking Mode",
    "test_02_usage_fields": "usage 字段",
    "test_02_param_defaults": "参数默认值",
    "test_03_thinking_mode": "thinking 模式",
    "test_03_max_tokens_default": "max_tokens 默认值",
    "test_04_sampling_params": "采样参数",
    "test_04_no_system_prompt": "System Prompt",
    "test_05_streaming_metering": "流式与计量",
    "test_05_image_cases": "图片输入用例",
    "test_06_structured_output": "结构化输出",
    "test_06_trace_id": "Trace ID",
    "test_07_tool_calls": "工具调用",
    "test_07_token_statistics": "Token 统计分类",
    "test_08_error_codes": "错误码",
    "test_08_provider_deploy_id": "X-Msh-ProviderDeployId",
    "test_09_observability": "可观测性",
    "test_09_streaming_output_spec": "Streaming Output Spec",
    "test_10_timeout": "超时时长",
    "test_10_new_model_spec": "New Model Spec",
}


def suite_title(suite: str) -> str:
    """engineering.tests.test_x → 中文标题（未映射回退原名）。"""
    name = suite.rsplit(".", 1)[-1]
    return MODULE_TITLES.get(name, name)
