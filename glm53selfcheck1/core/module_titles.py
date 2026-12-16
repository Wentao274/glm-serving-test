"""glm53selfcheck1 模块名 → 中文标题（对应 1201 文档五、功能兼容性要求 16 个检查项）。"""

from __future__ import annotations

MODULE_TITLES = {
    "test_00_smoke_connectivity": "前置冒烟",
    "test_01_protocol_formats": "#1 三协议与响应格式",
    "test_02_usage_metering": "#2 usage 与缓存计量",
    "test_03_thinking_effort": "#3 常驻思考与推理强度",
    "test_04_sampling_budget_stop": "#4 采样、输出预算与停止",
    "test_05_stream_state_machine": "#5 流式状态机与工具流",
    "test_06_structured_output": "#6 结构化输出",
    "test_07_tool_multi_turn": "#7 工具调用与多步闭环",
    "test_08_error_codes": "#8 错误码与异常响应",
    "test_09_input_boundaries": "#9 参数及输入边界",
    "test_10_observability": "#10 可观测性与复现证据",
    "test_11_timeout_long_task": "#11 超时与长任务",
    "test_12_text_modality": "#12 文本模态与交付范围",
    "test_13_input_token_alignment": "#13 输入 Token 专项对齐",
    "test_14_history_thinking_replay": "#14 消息历史与思考回填",
    "test_15_cache_lifecycle": "#15 缓存控制与生命周期",
    "test_16_builtin_tools_extensions": "#16 内置工具与扩展能力",
}


def suite_title(suite: str) -> str:
    name = suite.rsplit(".", 1)[-1]
    return MODULE_TITLES.get(name, name)
