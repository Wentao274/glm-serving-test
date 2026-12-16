"""GLM-5.3 供应商自测基线标准 1201 — 五、功能兼容性要求（自测二）验收套件。

判定语义：
- rec.expect（硬断言）：文档明确声明的 GLM-5.3 Chat 契约；
- rec.check(..., soft=True)（观察项）：契约待确认 / 接受性对照 / 未声明扩展字段；
- SKIPPED：Responses/Messages 协议未交付（按文档须事前确认不适用，不以 Chat 结果替代）、
  #13 缺少官方对照端、heavy 用例未开启。
"""
