# 双库物理隔离与覆盖率账本

> 2026-11-30。改动范围：`brain/dualstore.py`（新）、`brain/retrieval.py`（新）、
> `brain/coverage.py`（追加）、`brain/core.py`（接线）、`evoc_engine.py`（门控）。

## 1. 为什么要拆

改动之前，`facts / rules / episodes / traces` 全在同一个 `Store` 里，
`KnowledgeBase` 和 `Memory` 只是同一个 SQLite 连接上的两个门面。
也就是说：**知识层与记忆层在物理上是同一个库**，只靠 `textutil.is_knowledge()`
区分 `approved / draft`。

后果不是性能问题，是**审计问题**：

- 一份客户 SOP 和一条模型自己归纳的"事实"在表里长得一样；
- 都只有 `source` 字段，没有"哪份文档的第几节、哪个版本"；
- 一旦发现某条知识错了，无法回答"它当时引的是哪一版原件"。

同时，检索只回一个 `coverage: float`（`ConstraintExtractor.coverage()` 里是
`min(1, 约束条数/2)`）。这个数说不出**缺的是知识还是记忆**，而这两者的修复动作
完全不同：补文档 vs 改检索。EVOC 拿着一个标量算不出该花哪笔钱。

## 2. 两个库的契约

| | KnowledgeStore（外部知识） | MemoryStore（内部记忆） |
|---|---|---|
| 强制字段 | `doc_id` + `section` + `version` | `source` |
| 写入口 | 只有 `ingest()`（人工/半自动导入） | `write()` / `append_episode()` |
| 对业务层 | **只读**（`update` / `delete` 直接抛 `ReadOnlyViolation`） | 可写，但过门 |
| 版本 | 同 `doc_id+section` 多版本共存，不覆盖 | `supersedes` 版本链，冲突未裁决不许覆盖 |
| 失效 | `effective_from / effective_to` | `valid_to` + `confidence` 衰减 |
| 物理形态 | 独立 SQLite 文件 | 独立 SQLite 文件 |
| 冲突裁决 | 按 `authority`（1–5） | 按 `confidence` + 来源 |

两者**不共享连接、不共享表、不共享事务**：一个库损坏不会污染另一个，
审计时可以单独导出。

## 3. CoverageResult

```python
CoverageResult(knowledge_hit: int, memory_hit: int, gap: tuple[str, ...])
```

统计口径：`knowledge_hit` / `memory_hit` 是**被该库回答的未知项数量**，
不是返回条目数；两者可以重叠（同一个未知项被两库同时回答）。

三个判据，正好对应 EVOC 的三条分支：

| 判据 | 含义 | EVOC 的动作 |
|---|---|---|
| `is_empty` | 两库零命中 | **Ask**：推理没有依据，问人最快最便宜 |
| `is_partial` | 有命中但仍有 `gap` | **Reason**：值得深挖，且只值得深挖 |
| `is_complete` | 有命中且无缺口 | **Sample**：直接作答 |

`gap` 存的是未知项 `key`（稳定标识），可直接回查是哪一条没答上。

## 4. EVOC 的决策改动

改动都在 `evoc_engine._evoc_base()` 与 `candidates()`，且**只在注入了
`state.coverage` 时生效**；`coverage is None` 时行为与改动前完全一致，
所以老的调用方（包括 274 个既有测试）不受影响。

| 动作 | 零命中 | 部分命中 | 覆盖完整 |
|---|---|---|---|
| `sample` | `-inf`（不许空转生成） | 正常 EV 竞标 | 正常 EV 竞标 |
| `reason` | `-inf`（没依据可推） | 可用，且 `gain` 随 `len(gap)` 增大 | `-inf`（已覆盖，重复劳动） |
| `retrieve` | `-inf` | 可用 | `-inf` |
| `ask` | **可用**（不再要求先采样） | 正常 EV 竞标 | `-inf`（没得问） |

`ask` 的旧规则是"没有采样证据前不许问"（`len(scores) < 1 → -inf`）。
零命中时这条规则恰好反了：正因为什么都没有，才更该先问。现在改成
`len(scores) < 1 and not no_evidence → -inf`。

## 5. 准入策略：空库 ≠ 缺知识

全新安装时两个库都是空的。如果按"零命中就问"直接生效，每个任务都会先反问一句，
用户体验会崩。所以门控由 `RetrievalBundle.provisioned` 控制：

```python
gate_active = (bundle.provisioned
               if self.assume_stores_provisioned is None
               else bool(self.assume_stores_provisioned))
if gate_active:
    engine.set_coverage(bundle.coverage)
```

- 两库都没数据 → 门控不启用，退回旧行为（这也是迁移期的默认值）；
- 只要有任意一条数据，门控立刻生效：从那一刻起"零命中"就是真的缺知识；
- 需要强制（例如压测、验收）时传 `ExternalBrain(assume_stores_provisioned=True)`。

## 6. 迁移

```python
from brain.dualstore import KnowledgeStore, MemoryStore, migrate_from_store
stats = migrate_from_store(brain.store, KnowledgeStore("knowledge.db"),
                           MemoryStore("memory.db"))
# {'facts': 12, 'rules': 3, 'episodes': 9, 'skipped': 2}
```

分流规则：旧库的 `facts` → 语义记忆、`rules` → 程序记忆、`episodes` → 情景记忆。
**一条都不进 KnowledgeStore** —— 旧库没有 `doc_id` 概念，这条规则本身就是
"知识层与记忆层曾经混库"的证据。没有 `source` 的旧条目会被挡下并计入 `skipped`，
而不是补一个假出处。

## 7. 文件

| 文件 | 改动 |
|---|---|
| `brain/dualstore.py` | 新增：两个库 + 异常 + 迁移 |
| `brain/retrieval.py` | 新增：`Need / Hit / RetrievalBundle / DualStoreRetriever` |
| `brain/coverage.py` | 追加 `CoverageResult` / `compute_coverage`，旧 `ensure()` 不动 |
| `brain/core.py` | 接线：构造两库 + 每次 think 产出 coverage + 零命中强制 Ask |
| `evoc_engine.py` | `State.coverage` + `set_coverage()` + 四个动作的门控 |
| `brain/tests/test_dualstore.py` | 15 个用例 |
| `brain/tests/test_retrieval_dual.py` | 14 个用例 |
| `test_evoc_coverage.py` | 11 个用例 |

## 8. 测试

- `brain/tests`：**152/152**（改动前 122，新增 30）
- 根目录引擎/检索/约束套件：**122/122**（含新增 10 个覆盖率用例）
- 关键回归：`test_p0_boundaries.test_spent_c_independent` —— 空库时门控不启用，
  引擎的花费行为与改动前逐分钱一致。

## 9. 还没做的

按重要性排序：

1. ~~**`Ingestor` 仍写旧 Store**~~ —— 已完成，见 §10。
2. **旧 Store 仍承担运行账本**（任务轮次、轨迹、金丝雀、策略版本）。这些是运行状态，
   不是知识也不是记忆，本次没有动它 —— 但它的名字还叫 `Store`，容易误读。
3. **文本匹配仍是 bigram 全表扫描**（`brain/textutil.similarity`）。
   参考实现够用，生产该换 FTS5 或向量索引；届时要决定"知识库与记忆库各自建索引"
   还是"统一索引、命中后回查库"。
4. **`gap` 还没有二分诊断**。`candidate_but_filtered` 钩子已落（§10.4），
   但还没接成策略：区分出「库里没有」与「有但过期/被挡」之后，要分别映射到
   补文档 / 重验证 / 改检索三条修复路径，EVOC 的 Ask 与 Reason 才真正算得准。


## 10. 摄取契约：doc_id 强制 + 段落锚点（2026-11-30 补）

### 10.1 契约

```python
ing.ingest(doc_id, text, *, chunk_index=1, version="v1",
           authority=3, max_claims=20) -> list[KnowledgeItem]
```

- **`doc_id` 必填**：空串/全空白 → `ProvenanceError`，**在调 LLM 之前**就拒——
  既不花冤枉钱，也不留下半条脏数据；
- **段落锚点**：`doc_id#chunk_NN`；同一段抽出多条原子知识时用 `claim_index`
  区分，形如 `doc_id#chunk_01/2`；
- **落库**：`KnowledgeStore.ingest(KnowledgeDoc(...))`。重复入库抛
  `DuplicateDocument`，Ingestor 计入 `last_duplicate` 并跳过（幂等）；
- **版本**：`version="v2"` 重新摄取 → 新旧版本共存、不覆盖（知识库只读契约）；
- **不进库的三类**：`scope=environment`（现场事实，只进 `raw_events`）、
  被元认知门拦下（无 quote / 无来源）、超出 `max_claims`。

### 10.2 表结构变化

`documents` 主键从 `(doc_id, section, version)` 扩成
`(doc_id, section, version, claim_index)`：一段话抽出三条知识不再互相覆盖。
**旧库文件需要重建**——`dualstore` 是 2026-11-30 新建的，尚无存量数据。

### 10.3 CLI

```bash
python -m brain.run_ingest --knowledge-db knowledge.db \
                           --db brain_knowledge.db --version v1 --authority 4
```

- `doc_id` 由源文件的相对路径自动提供（如 `sop/refund-and-tax.md`）；
- `--db` 只存运行账本（日志/审计），`--knowledge-db` 才是知识库；
- 重新摄取同一份文档时换 `--version`，旧版本保留。

### 10.4 candidate_but_filtered 钩子

`DualStoreRetriever.retrieve()` 额外扫一遍**已失效**的候选：文本上命中、
但被 `is_effective` / `is_valid` 挡下的，记进
`bundle.diagnostics["candidate_but_filtered"]`、打一条 INFO 日志，
并写进 `core.py` 的 trace meta。

```json
{"need": "fee", "store": "knowledge", "ref": "old.md#chunk_01", "reason": "expired"}
```

下一步用它把 `gap` 二分：**库里没有**（补文档）vs **有但过期/被挡**
（重验证或改检索）。

### 10.5 测试

- 新增 `brain/tests/test_knowledge_ingest.py`（13 例）：doc_id 校验、锚点、
  幂等、版本共存、端到端检索、过期候选诊断；
- 改写 `test_ingest.py` / `test_scope_policy.py` 中原本断言"写进旧库"的用例；
- 结果：brain **162/162**、根目录 **124/124**。

### 10.6 踩到的坑（值得记住）

`KnowledgeStore` / `MemoryStore` 都定义了 `__len__`，所以**空库是 falsy**。
`knowledge or KnowledgeStore()` 会把调用方传进来的空库悄悄换成另一个空库——
写入全丢，而测试可能全绿（因为断言的是新库）。这类 bug 的排查成本极高，
已全部改成 `if x is not None`。

同样的坑适用于任何"容器型"依赖注入：`retriever or Retriever(...)` 也要小心。


## 11. 诊断驱动的动作路由（2026-12-01）

### 11.1 三种缺口

`CoverageResult` 增加 `diagnosis: GapKind` 与 `severity: float`：

| 缺口类型 | 判定条件 | 语义 |
|---|---|---|
| `MISSING` | 有效候选里零分，且无失效候选 | 库里压根没有 |
| `EXPIRED` | 失效候选里最高分 ≥ 门槛 | 有，但已过期 |
| `FILTERED` | 有效候选里有分但 `0 < score < 门槛` | 有且有效，只是没过门槛 |

多个缺口混合时取主诊断，优先级 **EXPIRED > FILTERED > MISSING**：
过期项是最接近可修的（只差一次重新验证），先把这条路点亮。

严重度 `severity = min(1, 过期天数 / 30)`：刚过期≈0，30 天及以上封顶 1。

### 11.2 算账偏置

| 动作 | MISSING | EXPIRED | FILTERED |
|---|---|---|---|
| `ask` | **+0.20** | −0.15 | −0.15 |
| `reason` | **−inf** | +0.30 × severity | +0.10（无图退路） |
| `tool` | — | +0.30 × severity | — |
| `retrieve` | **−inf** | −inf（过期要重验证，不是再搜） | **+0.25** |
| `sample` | 无有效命中即 −inf | 同左 | 同左 |

`sample` 的规则是「没有任何**有效**命中就不许生成」——过期的、没过门槛的都算
没有依据。这条规则在小节 4 里已经存在，这里只是把口径说清楚。

有检索图时 FILTERED 走 `retrieve`；没有图时退到 `reason`——两者都是
「放宽条件再查一次」，只是引擎里 `retrieve` 绑定在图上。

### 11.3 决策 trace

```python
format_diagnosis(coverage)   # → "[诊断] 缺口类型：EXPIRED -> 偏好动作：reason"
preferred_action(coverage)   # → "reason"
```

`EVOCEngine.step()` 在同一种诊断第一次出现时打一条 INFO 日志；
`ExternalBrain` 还会写进 `store.log("evoc.diagnosis", ...)` 与 trace meta，
事后复盘时能直接看到「当时为什么选了这个动作」。

### 11.4 三次实测

```
[诊断] 缺口类型：MISSING -> 偏好动作：ask        → 实际动作 ask
[诊断] 缺口类型：EXPIRED -> 偏好动作：reason     → 实际动作 reason
[诊断] 缺口类型：FILTERED -> 偏好动作：retrieve  → 实际动作 retrieve
```

### 11.5 测试

- 新增 `test_diagnosis_routing.py`（13 例）：三种诊断的判定、三种路由、
  混合缺口优先级、严重度单调性、无图退路、trace 文案、无缺口不打印；
- 结果：brain **162/162**、根目录 **137/137**。


## 12. Tool 闭环：过期知识真的能被修好（2026-12-01）

### 12.1 三层职责

| 层 | 组件 | 负责 |
|---|---|---|
| 接口 | `contracts.Verifier` / `VerificationResult` | `verify(need, expired_ref) -> {is_updated, new_content, new_ref, cost}` |
| 外部 | `brain/verify.py: MockExternalVerifier` | 去源头问「现在是什么」，sleep 模拟网络，计 0.05 成本 |
| 落库 | `brain/verify.py: KnowledgeRefresher` | 旧版本标记失效 + 追加新版本 + 返回带版本号的新引用 |

`KnowledgeRefresher` 同时满足 `contracts.Verifier`，所以引擎只需要一个
「能拿 need + ref 换回结果」的对象，**不需要知道 KnowledgeStore 的存在**。

### 12.2 知识库的两个新写入口

```python
deprecate(doc_id, section, claim_index=..., when=...)  # 只关有效期，行保留
refresh(doc_id, section, text, claim_index=..., ...)   # deprecate + ingest 新版本
```

这没有破坏「只读契约」：`update()` / `delete()` 仍然抛 `ReadOnlyViolation`，
而 `deprecate` 只是把 `effective_to` 设成现在 —— **只追加、不销毁**。

顺带修了一个边界 bug：有效期改成半开区间 `[from, to)`。原来 `now > effective_to`
才失效，导致「刚刚被标记废弃」的条目在同一个时间戳下仍然算有效，刷新后旧版本
还能被检索到（测试直接抓到了）。

### 12.3 引擎里的 tool

```python
engine.set_verification_targets([(need, ref, severity), ...])   # 由 core 注入
```

- 有验证器 + EXPIRED：`tool` 拿 `+0.35 × severity` 的加成，`reason` 被压到
  `+0.12 × severity`（有工具时推理只做兜底，不许盖过修复）；
- 没有验证器：维持原策略（`reason +0.30 × severity`，tool 不加成）；
- 没有待验证目标：`tool` 直接 `-inf`（空转没有意义）；
- 验证器抛异常：只记 warning，退回通用工具价，不炸掉整轮决策。

执行后打日志：

```
[Tool] 验证成功，旧版本已废弃，新版本已入库，消耗 0.05
```

### 12.4 core 的两处路由修正

1. `force_ask` 只在 `MISSING` 时生效 —— 过期 / 没过门槛说明东西是有的，
   该让引擎去修，而不是回头问人；
2. `EXPIRED` / `FILTERED` 时跳过「ask 快路径」，把决策交给 EVOC（它会选 tool / reason）。

没有这两处修正，EXPIRED 在 `think()` 里仍然会被 ask 截胡，tool 永远跑不到。

### 12.5 闭环实测

```
[诊断] 缺口类型：EXPIRED -> 偏好动作：tool
[Tool] 验证成功，旧版本已废弃，新版本已入库，消耗 0.05
[sop/fees.md#chunk_02  v1  已废弃  手续费按万分之三收取]
[sop/fees.md#chunk_02  v2  生效    手续费按万分之五收取]

—— 第二次询问 ——
CoverageResult(k=1, m=0, gap=0)   diagnosis=none
实际选择动作：sample
```

### 12.6 测试

- 新增 `test_tool_verify.py`（12 例）：引用解析、mock 外部源、旧版本废弃/新版本
  生效、tool 胜出与无验证器的退路、目标为空时禁用、验证器异常不崩、两轮闭环；
- 结果：brain **162/162**、根目录 **149/149**。


## 13. 外层 AgentController：一次对话 = 一个答案（2026-12-01）

### 13.1 为什么不改 think()

`think()` 的价值就在于「一次调用 = 一个可复现的原子回合」：给定同样的库和同样的
输入，它的输出是确定的，审计和回放都靠这个性质。把「直到答得出」的循环塞进去，
它会变成一个不可复现的黑盒 —— 一次调用的花费、往返次数都不再可预期。

所以循环放在外面：内核保持原子，外壳负责体验。

```python
from brain.agent_loop import AgentController
reply = AgentController(brain).chat("手续费按多少收取？")
reply.text      # 给用户的那一句话
reply.loops     # 内部跑了几轮（审计用）
reply.degraded  # 是否降级
```

### 13.2 循环条件

| 这一轮的情况 | 动作 |
|---|---|
| 没改写知识库（`refreshed` 为空） | 终态，直接返回 |
| 改写了库，且 `kind in (ask, reframe)` | 终态（已经决定问人/重构问题） |
| 改写了库，且还有余量 | 打印核对日志，悄悄再来一轮 |
| 改写了库，但已到 `max_loops` | 熔断，降级输出 |

判据是**「库有没有真的变」**，不是「有没有调用过 tool」——
tool 报错时库不会变，重试也只会再错一次，所以不循环。

### 13.3 体验日志

```
[Agent Loop] 正在为您核对最新数据...
[Agent Loop] 核对完成，生成最终答案...
```

只有真的发生核对才打印，普通问题一句都不刷屏。

### 13.4 熔断

`max_loops=3`（可配）。超限后返回最后一轮的答案 + 降级说明：

> [降级] 这条答案可能基于旧数据：内部核对未能在 3 轮内完成。

另外，如果最终诊断仍是 `EXPIRED`（数据没修好），即使没超限也标 `degraded=True`。
**宁可标记，不可假装**。

### 13.5 实测

```
用户：手续费按多少收取？
[Agent Loop] 正在为您核对最新数据...
[Agent Loop] 核对完成，生成最终答案...
AI：手续费按万分之五收取（依据：SOP v2，2026-12-01 核对）

审计：内部循环 2 轮，degraded=False
  第1轮 text=（数据待核对）暂按旧值万分之三      ← 用户看不到
  第2轮 text=手续费按万分之五收取（依据：SOP v2） ← 用户看到的
知识库：v1 已废弃 / v2 生效

用户（第二天再问）：手续费按多少收取？
AI：手续费按万分之五收取（依据：SOP v2）
内部循环 1 轮（数据已是最新，不再核对）
```

### 13.6 测试

- 新增 `brain/tests/test_agent_loop.py`（7 例）：
  单轮不刷日志、刷新后重试且隐藏中间态、熔断降级、ask 终态不循环、
  自定义上限、真实 brain 的两轮闭环、第二次提问单轮；
- 结果：brain **169/169**、根目录 **149/149**。

### 13.7 已知取舍

- **延迟**：两轮 = 两次检索 + 一次外部调用。真实外部验证器慢的话，
  用户会等得久；缓解办法是把核对做成流式提示（当前只有两条日志）。
- **无跨调对话状态**：`chat()` 每次独立，多轮对话的上下文由调用方维护。
- **没有并发保护**：同一个 brain 被多个 controller 同时调用时，
  `engine.state` 会互相覆盖（`think()` 本身也不是并发安全的）。

### 13.8 配图

两张图分工明确，不要合并：

| 图 | 文件 | 回答的问题 |
|---|---|---|
| 内核 | `diagrams/evoc-architecture.svg` | 一次 `think()` 内部发生了什么 |
| 外壳 | `diagrams/agent-shell.svg` | 一次 `chat()` 如何把多轮 `think()` 收成一个答案 |

外壳图右侧刻意只列了**四个契约面**（`think()` / `last_coverage` /
`last_diagnosis` / `engine.state.refreshed`）。接缝做窄，换内核不用动外壳。


## 14. SessionStore 与真实业务落地（2026-12-01）

### 14.1 SessionStore：会话是原文，不是记忆

`brain/session_store.py` 独立存 `session_id / role / content / created_at`，
默认 `:memory:`，传路径即可跨进程续聊。三条硬约束：

1. **不写 MemoryStore**。会话是原文，记忆是提炼物 —— 只有 Distiller 提炼后的
   事实/规则才配进 MemoryStore。把聊天原文写进记忆，等于给未来某次检索埋雷：
   用户随口一句吐槽会变成「事实」。
2. **不参与检索**。SessionStore 不进覆盖率、不进检索门。
3. **按会话隔离**。不同 `session_id` 互不可见。

`AgentController` 改动：

```python
ctl = AgentController(brain, sessions=SessionStore(),
                      session_id="audit-001", history_turns=4)
ctl.chat("...")            # 自动拼接最近 4 条做上下文
```

- 拼进 `think()` 的是「历史 + 【本次问题】」；
- **进 SessionStore 的是用户原话与助手原话**，不是拼过的 prompt ——
  否则历史会一轮轮自我复制，第二次的 prompt 里出现三份第一次的问题；
- `context_mode="off"` 可关（对照实验用）。

### 14.2 真实业务：代码审计 + 知识自愈

文件：

```
demo_real_world/
  vulnerable_app.py                 # 真的含 6 处漏洞
  standards/security_standard.md    # 现行《应用安全规范》2024-11
demo_real_world.py                  # 运行入口
```

链路（全部真实文件、真实扫描）：

1. 知识库里只有 **2021 版规范，且已过期 30 天**；
2. 用户要求审计 → 抽取出一条「需要现行规范」的约束 → 检索命中过期条目；
3. 诊断 `EXPIRED` → EVOC 选 `tool` → `LocalStandardVerifier` 扫 `standards/`
   目录，读到 2024-11 版 → 旧版本废弃、新版本入库；
4. 外壳自动重跑一轮 → 用户看到一次「核对完成」+ 按新规范判级的报告。

`LocalStandardVerifier` 就是 `contracts.Verifier` 的一个真实实现（本地文件检索），
换成 web search / Confluence API 只需换这一个类。

### 14.3 实测输出

```
[Agent Loop] 正在为您核对最新数据...
[Agent Loop] 核对完成，生成最终答案...
审计报告（依据：《应用安全规范》2024-11）
共 6 处风险：高危 5 / 中危 1   ← 硬编码凭据 / SQL 拼接 / eval / pickle / shell=True / MD5

后台：缺口诊断 expired → none
      Tool 调用 是 → security_standard.md
      知识库回写 v1 已废弃 / v2 生效
      会话存储 4 条，记忆库 0 条
```

### 14.4 测试

- 新增 `brain/tests/test_session_store.py`（12 例）：存取/截断/会话隔离/
  上下文注入/**不污染记忆库**；
- 新增 `test_real_world.py`（6 例）：扫描器（含「文档字符串不误报」）、
  本地规范 Verifier、过期→自愈闭环；
- 结果：brain **181/181**、根目录 **155/155**。

### 14.5 这一层的边界

demo 里有两处「非生产」的妥协，必须写清楚：

1. **约束抽取是确定性的 mock**。真实 LLM 抽取会产出多变体，路由就不再可复现；
   demo 要证明的是「库过期 → 自愈 → 一次答复」这条链路，所以把它固定住了。
2. **未配 `DEEPSEEK_API_KEY` 时报告走模板**。配了 key 才会真调模型写报告；
   两种情况下**规范版本都来自知识库**，不是硬编码。


## 15. 版本语义与回滚防护（2026-12-01）

### 15.1 两个「版本」不能混

| 字段 | 含义 | 谁维护 | 管什么 |
|---|---|---|---|
| `version` | 库内修订号 `v1/v2/v3` | `refresh()` 递增 | 取代链、审计回溯 |
| `doc_version` | 文档自己声明的版本 `2024-11` | 外部源 / `ingest` 时给 | **谁更新** |

之前 `LocalStandardVerifier` 只看文件 `mtime` 挑「最新」：谁碰一下旧文件，
它就被当成新版本，知识库被**静默回滚**。现在改成读文档里的版本号。

### 15.2 裁决规则

写入前由 `KnowledgeRefresher._verdict()` 判一次：

| 外部源 | 库内 | 裁决 | 理由 |
|---|---|---|---|
| 2024-11 | 2021 | **accept** | 严格更新 |
| 2021 | 2024-11 | **refuse** | 拒绝回滚 |
| 2024-11 | 2024-11 | **refuse** | 版本一致，无需改写 |
| （空） | 2024-11 | **refuse** | 无法证明更新，不敢覆盖 |
| 2024-11 | （空） | **accept** | 库内没有版本可保护 |

拒绝时不写库、不改有效期，只返回 `is_updated=False` + 理由；
EVOC 的 tool 会打 `[Tool] 未更新：外部源版本 2021 低于库内 2024-11，拒绝回滚`，
`refreshed` 保持为空 → 外壳不会重试 → 最终 `degraded=True`，如实告诉用户。

### 15.3 版本比较

`brain/versions.py`：按非字母数字切段，数字段按数值比（`1.10 > 1.9`），
字符串段按字典序比；缺版本按最小处理。`extract_version()` 从正文里抠
`版本：xxx` / `Version: xxx`。

### 15.4 平滑加列

`documents` 表新增 `doc_version`。老库不会因为
`CREATE TABLE IF NOT EXISTS` 而缺列 —— 启动时用 `PRAGMA table_info`
检查并 `ALTER TABLE ADD COLUMN` 补齐（`_ensure_columns`）。

### 15.5 实测

```
回滚防护试跑：假装外部源只剩下 2021 旧版
   裁决 : 拒绝写入
   理由 : 外部源版本 2021 低于库内 2024-11，拒绝回滚
   库内 : v1(2021) / v2(2024-11)
```

### 15.6 测试

- 新增 `test_version_guard.py`（10 例）：比较器、版本抽取、回滚拒绝、
  同版拒绝、缺版本拒绝、升级接受、外部失败透传；
- 结果：brain **181/181**、根目录 **165/165**。


## 16. 来源信任门：防回滚之外，还要防投毒（2026-12-01）

### 16.1 防回滚管不住的场景

版本裁决只保证「别变旧」。但**版本号是外部源自己声明的**：

- 一个不可信的源完全可以说自己「2099 版」，于是顺利覆盖掉真正的现行规范；
- 或者它冒用可信源的名字，塞进一段被篡改的正文。

这两件事都不是「变旧」，而是「变坏」。所以写入知识库之前还要再过一道门。

### 16.2 两道检查（`brain/trust.py`）

| 检查 | 拦什么 | 依赖什么 |
|---|---|---|
| 来源白名单 | 谁能写 | `VerificationResult.source` |
| 内容签名 | 写进来的就是它签的 | HMAC-SHA256(版本 + 正文) |

顺序是**先身份、后完整性**：白名单不过就直接拒，连版本比较都不做（也不花 CPU 验签）。

`TrustPolicy(sources=..., signature_key=...)`，缺省不启用 = 保持旧行为；
`sources=()` 表示「谁都不许写」（可用于冻结期）。

### 16.3 裁决链路

```
tool → external.verify()
     → [信任门] 来源白名单? 签名?
     → [版本门] 外部版本 > 库内版本?
     → refresh(): 旧版本废弃 + 新版本入库
```

任何一关拒绝：不写库、不动有效期，`is_updated=False` + 理由；
EVOC 打 `[Tool] 未更新：…`，`refreshed` 为空 → 外壳不重试 → `degraded=True`。

### 16.4 实测

```
投毒防护试跑
   不可信来源（自称 2099 版）  → 拒绝写入：来源「evil-hub」不在白名单，拒绝写入
   可信来源名 + 伪造签名      → 拒绝写入：签名校验失败：内容或版本与签名不符
   库内 : v1(2021) / v2(2024-11)      ← 两次都进不来
```

注：demo 里发信方与收信方共享密钥，只是把**管道**跑通。
生产应当发布方私钥签名、消费方公钥验签，或者直接走 mTLS + 内部 CA。

### 16.5 测试

- 新增 `test_trust_gate.py`（10 例）：签名往返、白名单、空白名单全拒、
  未签名拒绝、伪造签名拒绝、可信+签名接受、**信任门先于版本门**、
  demo Verifier 的签名与策略对得上；
- 结果：brain **181/181**、根目录 **175/175**。

### 16.6 一个实现细节

`TrustPolicy.check()` 接收的是 `VerificationResult`，不是外部源对象。
传错对象时签名分支会拿不到 `new_content`，从而**fail-closed**（拒绝）。
我在写测试时就踩了这个坑 —— 这是我自己想要的方向：宁可误拒，不可误放。
