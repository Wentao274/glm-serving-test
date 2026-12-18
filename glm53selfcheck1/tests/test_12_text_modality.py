"""#12 文本模态与交付范围：GLM-5.3 原厂仅支持文本模态。

图片、视频、文件视觉理解及音频输入不纳入本模型的原生功能验收；共享图片用例不
代表本模型已具备或通过视觉能力。本模块以纯文本正例 + 图片输入的范围对照探针
（soft，不判视觉能力）覆盖该检查项。
"""

from __future__ import annotations

from glm53selfcheck1.core.helpers import chat_req, is_4xx

# 1x1 透明 PNG（最小合法图片，仅作模态范围探针）
_TINY_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def test_12_text_modality_positive(client, rec):
    """文本模态正例：纯文本输入（含中英混合）返回有效回答"""
    req = chat_req(client.model, content="请用中文回答：GLM 模型的文本处理能力包括哪些？一句话即可。",
                   max_tokens=8192)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("HTTP 2xx", result.ok, f"status={result.status_code} err={result.error}")
    rec.expect("有效回答 content 非空", bool(result.content.strip()))


def test_12_image_input_scope_probe(client, rec):
    """图片输入范围对照探针：GLM-5.3 仅文本模态，图片不纳入原生功能验收（soft 记录）"""
    req = chat_req(client.model, messages=[{
        "role": "user",
        "content": [
            {"type": "text", "text": "这张图片里有什么？"},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{_TINY_PNG_B64}"}},
        ],
    }], max_tokens=256)
    result = client.chat(req)
    rec.attach_result(req, result, client.chat_completions_url, client.masked_headers())
    rec.expect("响应为合法终态（2xx 或 4xx，非 5xx）", result.ok or is_4xx(result.status_code),
               f"status={result.status_code}")
    rec.extra["modality_scope"] = "GLM-5.3 仅文本模态（官方 2026-11-10 声明）；图片输入不纳入原生功能验收"
    if is_4xx(result.status_code):
        rec.expect("图片输入被拒绝（与文本-only 交付范围一致）", True,
                   f"status={result.status_code}")
        return
    rec.check("图片输入的处理方式记录", False,
              "图片输入被接受：仅作范围对照记录，不代表本模型已具备或通过视觉能力验收"
              f"（content[:120]={result.content[:120]!r}）", soft=True)
