# Roadmap

> 当前版本 **1.0.0**（见 `VERSION`）。
> 内核与 shell 已闭环，362 个测试全绿。下面三项是已知缺口，欢迎提 PR。

---

## 1. 版本抽取靠正则 —— 应改为结构化字段

**现状**：`brain/versions.py:extract_version()` 用三条正则从正文里抠
`版本：2024-11` / `Version: 3.2`。`LocalStandardVerifier` 抽不到就返回空版本，
再由 `KnowledgeRefresher` 按「缺版本 = 不可比较」处理（拒绝覆盖有版本的条目）。

**为什么不行**：

- 中文日期写法的「2024 年 11 月」抠不出来；
- 版本藏在页脚、表格、PDF 元数据里时同样失效；
- 抽取失败会静默降级成「无版本」，进而让**所有**更新都被拒（安全但不实用）。

**期望方案**：

采集端（Ingestor / 外部适配器）负责解析版本并**结构化传入**，不要让 refresher 猜：

```python
VerificationResult(..., version="2024-11", version_source="structured")
KnowledgeDoc(..., doc_version="2024-11")
```

内核只做比较，不做提取。`extract_version()` 降级为「采集端的兜底工具」。

**验收**：

- [ ] `VerificationResult` 有显式的 `version_source`（`structured` / `regex` / `unknown`）
- [ ] `regex` 与 `unknown` 来源的版本在日志里可区分
- [ ] 新增测试：正则失败时不会把「无版本」当成「更旧」静默放行

**难度**：小（半天）。**收益**：接真实知识源的前提。

---

## 2. 同版本的内容修订一律拒绝 —— 需要 content_hash

> **进度**：`content_hash` 与「跨 doc_id 内容去重」已完成（见 ARCHITECTURE §0.6.3）。
> 剩余的「同版本内容修订 → 待人工确认队列」仍未做。

**现状**：`KnowledgeRefresher._verdict()` 在 `外部版本 == 库内版本` 时直接
`refuse`，理由是「同版本 = 同一份文档」。

**为什么不行**：真实规范库经常在**同一版本号内**修错别字、补脚注。现在的行为是
把这类修订全部丢掉，且没有提示——正确但不透明。

**期望方案**：

1. `KnowledgeDoc` 增加 `content_hash`（SHA-256 前 16 位）；
2. 同版本 + hash 不同 → 不自动写，进入 `pending_review` 队列；
3. 提供一个最小的审核动作（CLI 或 API）：`accept / reject`，接受时以
   「同版本的修订版」写入（库内 `version` 照常递增，`doc_version` 不变）；
4. 审核记录进 trace，可回放。

**验收**：

- [ ] `content_hash` 入库并由 `refresh()` 维护
- [ ] 同版本不同 hash → `is_updated=False` 且 `note` 明确是「待人工确认」而非「拒绝」
- [ ] 审核后能查到「这条是谁、什么时候、基于哪个 hash 放行的」
- [ ] 不破坏现有规则：低版本仍然直接拒绝，不进队列

**难度**：中（1–2 天）。**风险**：引入「人工」环节，别让它变成默认路径。

---

## 3. 签名是对称共享密钥 —— 生产应改非对称

**现状**：`brain/trust.py` 的 `sign()` 是 HMAC-SHA256，发信方与收信方共享同一个
`signature_key`。demo 里两边都用 `DEMO_KEY = "demo-hmac-key-2026"`。

**为什么不行**：共享密钥意味着**任何能校验的人也能伪造**。它能防「传输中被改」，
防不了「发信方本身就是假的」——而这正是投毒攻击最常见的形态。

**期望方案**：

- 发布方用私钥签名（Ed25519 或 RSA-PSS），消费方只持有公钥验签；
- 公钥从可信渠道分发（配置文件 / KMS / 内部 CA），不以环境变量裸传；
- 或直接改用 mTLS：来源身份由证书链保证，签名只负责完整性；
- `TrustPolicy` 抽成协议，允许注入 `SignatureVerifier` 实现。

**验收**：

- [ ] `TrustPolicy(signature_key=...)` 仍可用（向后兼容，demo 不破）
- [ ] 新增 `TrustPolicy(public_key=..., algorithm="ed25519")` 路径
- [ ] 测试覆盖：私钥签名→公钥验签通过；换密钥后拒绝；篡改版本号后拒绝
- [ ] 文档明确写清「共享密钥只用于本地演示」

**难度**：中（1 天，标准库无 Ed25519，需要 `cryptography` 依赖或手写曲线实现——
这会是本项目**第一个**真正的第三方依赖，需要在 README 的「零依赖」声明里同步修改）。

---

## 怎么提 PR

### 先跑通

```bash
python -m unittest discover -s brain/tests -t .      # 181
python -m unittest test_evoc_engine test_retrieval test_constraint_extractor \
  test_retrieval_calibration test_cognitive_graph test_graph_integration \
  test_evoc_coverage test_diagnosis_routing test_tool_verify test_real_world \
  test_version_guard test_trust_gate test_verifiers test_verify_tools \
  test_boundary test_environment_infer test_graph_feedback   # 175
```

### 三条硬要求

1. **不许破坏五条设计不变量**（见 README）：无来源不入库 / 只追加不销毁 /
   出处强制 / 失败必留痕 / 零命中不许推理。
2. **新增的每一条「放行」路径，都要配一条「拒绝」路径的测试** ——
   这个项目的价值一半在拒绝里。
3. **不要引入新的第三方依赖**，除非像 Roadmap #3 那样写入 README 并说明原因。

### 适合上手的 first issue

- `extract_version` 支持「2024 年 11 月」等中文日期写法（含测试）
- `TrustPolicy` 支持从配置文件加载白名单（YAML/JSON 任选，标准库 `json` 即可）
- `AgentController` 支持 `async def chat()`（不改内核，只加外壳）
- `demo_real_world` 增加第二个场景：配置文件审计

### 讨论渠道

开 issue 描述场景 + 你期望的拒绝路径，比直接提大 PR 更容易合并。
