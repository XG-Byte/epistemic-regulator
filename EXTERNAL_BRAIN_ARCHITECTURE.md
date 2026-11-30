# 外置大脑：框架设计

> 目标：把记忆、知识库、决策、输出做成**本地持久层**；会话只是显示，状态不依赖上下文窗口。

---

## 1. 分层

```
┌─────────────────────────────────────┐
│ 5. 输出层：answer / ask / action     │
├─────────────────────────────────────┤
│ 4. 决策层：约束 → EVOC → 验证        │
├─────────────────────────────────────┤
│ 3. 知识层：规则 / 事实 / 证据        │
├─────────────────────────────────────┤
│ 2. 记忆层：情景 / 语义 / 工作 / 日志 │
├─────────────────────────────────────┤
│ 1. 存储层：SQLite + 文件             │
└─────────────────────────────────────┘
```

**会话不在层里**：它只是调用方。

---

## 2. 存储层（SQLite）

| 表 | 内容 |
|---|---|
| `episodes` | 任务、摘要、结果、时间、meta |
| `facts` | 事实、来源、置信、有效期 |
| `rules` | 规则、来源、置信 |
| `logs` | 原始日志，隔离，默认不检索 |
| `sessions` | 会话指针（可选） |

**原则：先落盘，再回答；回答可丢，状态不丢。**

---

## 3. 记忆层

| 类型 | 内容 | 检索 |
|---|---|---|
| 工作 | 当前任务的假设/候选 | 会话内 |
| 情景 | 具体案例、结果 | 按相关度 |
| 语义 | 规则、不变量 | 按约束覆盖 |
| 日志 | 原始事件 | 默认不检索，审计用 |

**不是“遗忘”，是分层：日志全留、情景摘要、语义蒸馏。**

---

## 4. 知识层

- `fact`：可验证的陈述；
- `rule`：约束/规范；
- 每条带 `source`（observed/inferred/declared）、`confidence`、`valid_from/to`；
- **没有来源的规则，不进知识层。**

---

## 5. 决策层

```
任务 → 约束抽取 → 找漏 → 聚类选根 → EVOC
     → ask / verify / retrieve / sample / stop
```

复用：

- `constraint_extractor.py`
- `evoc_engine.py`
- `cognitive_graph.py`
- `verifiers.py`

**决策层不直接说话，只产出“动作 + 依据”。**

---

## 6. 输出层

| 类型 | 内容 |
|---|---|
| answer | 答案 + 假设 + 证据 |
| ask | 一个根约束问题（不超 1–2 条） |
| action | 工具调用/交易/任务 |
| stop | 预算不足或无正收益 |

**输出必须带“我假设了什么、我查了什么、我没查什么”。**

---

## 7. 预算、边界、反馈

| 模块 | 作用 |
|---|---|
| budget | 每日额度、三类基金、账本 |
| guard | 硬上限、kill switch、人工审批 |
| feedback | 结果写回，更新置信/κ |

---

## 8. 上下文超限怎么解决

1. 会话只传“当前任务 + 输出”；
2. 历史在 SQLite，不在 prompt；
3. 检索按“相关度 + 约束覆盖”，不按时间全塞；
4. 需要长历史时，取摘要，不取原文。

**会话是视图，数据库是本体。**

---

## 9. 插件边界

两种形态：

1. **本地服务/CLI**：`python -m brain.demo`，任何客户端可调；
2. **DSH 插件**：薄适配层，把 `brain.think` 暴露成工具。

先做 1，稳定后再包 2。

---

## 10. 最小可行

1. SQLite 三表：episodes / facts / rules；
2. `Memory.search`：bigram 相关度；
3. `ExternalBrain.think`：约束 → ask 或 answer；
4. 跨“会话”复用：重开进程仍能检索到旧事实；
5. 测试：持久化、检索、ask/answer 分支。

---

## 11. 不做什么

- 不声称“意识”；
- 不做未授权漏洞利用；
- 不做真实资金全自动；
- 不把日志当知识。

---

## 12. 骨架已实现（2026-11-24）

### 12.1 文件

| 文件 | 内容 |
|---|---|
| `brain/store.py` | SQLite：episodes / facts / rules / logs |
| `brain/memory.py` | 情景/语义记忆、bigram 检索 |
| `brain/knowledge.py` | 规则/事实、约束查询 |
| `brain/core.py` | `ExternalBrain.think`：记忆 → 约束 → ask/answer |
| `brain/demo.py` | 演示 |
| `brain/tests/` | 6 个测试 |

### 12.2 已跑通

```
记忆检索：
  [rule] 围菜地默认四面，靠墙时答案不同

[ask] 为了把答案做准，需要确认 1 个关键点：
1. 四面围 vs 一面靠墙
roots: ['四面围 vs 一面靠墙']
evidence: ['围菜地默认四面，靠墙时答案不同']

--- λ_h=0.9，问人很贵 ---
[answer] （演示答案：请接入真实 solver/answerer）
```

### 12.3 真实与占位

| 部分 | 状态 |
|---|---|
| SQLite 持久化 | 真实，跨进程可读 |
| 记忆检索 | 真实（bigram，后续换 embedding） |
| 约束抽取 | 默认 `MockLLM`（只认篱笆题），真实任务需注入 LLM |
| solver / answerer | 占位，需接真实模型/工具 |
| ask/answer 分支 | 真实，由 EVOC 决定 |

### 12.4 测试

- 6 个：持久化、跨会话检索、知识规则、ask、answer、记忆搜索；
- `python -m unittest discover -s brain/tests -t .` 全绿。

### 12.5 下一步

1. 接真实 `LLM`（约束抽取）与 `Solver/Answerer`；
2. 加 embedding 检索，替代 bigram；
3. 包成 DSH 插件或本地 HTTP 服务；
4. 加 budget/guard/feedback 三个模块。

---

## 13. 本地 HTTP 服务（2026-11-24）

### 13.1 启动

```bash
python -m brain.server --db brain.db --host 127.0.0.1 --port 8765 --lambda-h 0.4
```

### 13.2 接口

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/health` | 计数：facts / rules / episodes |
| GET | `/search?q=...&k=5` | 记忆检索 |
| POST | `/remember` | `{"kind":"fact"|"rule","text":"...","source":"...","confidence":0.8}` |
| POST | `/think` | `{"task":"...","task_id":"可选"}` → `{kind,text,roots,evidence,cost,choices,task_id}` |
| POST | `/feedback` | `{"task_id":"...","constraint_id":"...","choice":"..."}` → `{"ok":true}` |

### 13.3 客户端

```python
from brain.client import BrainClient
c = BrainClient("http://127.0.0.1:8765")
c.remember("fact", "用户偏好：答案要注明假设")
print(c.think("用20米篱笆围一块矩形菜地，最大面积是多少？"))
```

### 13.4 并发修复

SQLite 连接用 `check_same_thread=False` + 写锁；
HTTP 多线程请求下可安全读写。

### 13.5 测试

- `brain/tests/test_server.py`：health / remember+search / think ask；
- 全部 9 个 brain 测试通过。

### 13.6 与 DSH 插件的关系

- HTTP 服务是**稳定边界**；
- DSH 插件可以后续做一个薄工具，转发到 `/think`、`/remember`；
- 先不做插件，避免把服务逻辑绑死在某个宿主上。

### 13.7 结构化 choices

`/think` 在 `kind=ask` 时返回（本机实测）：

```json
{
  "kind": "ask",
  "text": "为了把答案做准，需要确认 1 个关键点：\n1. 菜地是否有一边利用墙或河岸等现成边界（没有现成边界，20米篱笆围四边 / 有一边利用现成边界，20米篱笆围三边）？",
  "roots": ["菜地是否有一边利用墙或河岸等现成边界？"],
  "evidence": [],
  "cost": 0.0,
  "choices": [
    {
      "question": "菜地是否有一边利用墙或河岸等现成边界？",
      "options": [
        "没有现成边界，20米篱笆围四边",
        "有一边利用现成边界，20米篱笆围三边"
      ]
    }
  ]
}
```

- `text` 与 `choices` 用同一套 `select_for_ask`；
- 去重：相似度 ≥0.5 的根只留一条；
- 最多 2 条；
- 没有 `options` 的问题返回空数组。

### 13.8 完整闭环：终端 + 网页

```
POST /think ──→ ask(choices, task_id)
      ↑                    │
      │             用户选一个 option
      │                    ↓
      └──── POST /feedback(task_id, constraint_id, choice)
                           │
                    POST /think(task_id)
                           ↓
                        answer
```

- `/think` 首次生成 `task_id`；每个 choice 带 `constraint_id`；
- `/feedback` 写入 SQLite `feedback` 表；
- 再带 `task_id` 调 `/think`：有反馈就直接 `answer`（`--real` 时用 LLM 生成）；
- `brain/client_demo.py`：终端菜单，可选 `rich` 高亮；
- `brain/web_demo.html`：输入框 + 选项按钮，`fetch` 调用；服务已开 CORS。

**本机实测（真实 DeepSeek）：**

```
问题：用20米篱笆围一块矩形菜地，最大面积是多少？
→ ask：2 个关键点
→ 选择：2 / 1
→ 最终答案：25 平方米
```

---

## 14. 真实 LLM 接入：DeepSeek（2026-11-24）

### 14.1 适配器

`brain/llm.py`：

| 类 | 作用 |
|---|---|
| `DeepSeekLLM` | OpenAI 兼容的 `/chat/completions` 调用 |
| `LLMJudge` | 给答案打 0–1 分（JSON） |
| `LLMSolver` | 生成候选 + 评分，供 EVOC 采样 |
| `LLMAnswerer` | 返回最高分候选 |

### 14.2 配置（只读环境变量）

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
$env:DEEPSEEK_BASE_URL = "https://api.deepseek.com"
$env:DEEPSEEK_MODEL = "deepseek-chat"
```

**不要把 Key 写进代码、配置文件或对话。**

### 14.3 运行

```bash
python -m brain.live_demo "用20米篱笆围一块矩形菜地，最大面积是多少？"
```

流程：DeepSeek 抽约束 → 找漏 → 聚类选根 → EVOC 决定 ask/answer
→ answer 时生成候选 + 评分 → 选最高分。

### 14.4 成本

- 每次 `sample` 2 次调用（生成 + 评分）；
- `max_samples=2` 时，一次 think 约 4 次调用；
- 约束抽取另有 2 次（extract + missing）。

### 14.5 安全

- Key 只从环境变量读；
- 如果 Key 曾出现在聊天/日志/截图中，**去控制台轮换**；
- 代码不写 key，不提交 `.env`。

### 14.6 测试

- 13 个 brain 测试全绿（含 FakeLLM 的 solver/judge/answerer）；
- 未发起真实网络请求。

### 14.7 真实 DeepSeek 实测（2026-11-24）

**第一次**：直接答 25，没有触发 ask。

原因：

1. DeepSeek 返回字段是 `constraint` / `item`，解析器只认 `text` → 根约束为空；
2. `impact/uncertainty/resolvable` 是“高/中/低、是/否”的定性字符串，`float()` 失败；
3. 模型把“四面围”当默认，uncertainty 只给 0.1~0.2，过滤时被丢掉。

**修复**：

- 解析兼容 `text / constraint / item / description`；
- 定性值映射：高→0.85、中→0.5、低→0.2；是→0.9、否→0.1；
- 默认假设（“默认/通常/不考虑/四边均由”等）uncertainty **至少 0.6**；
- 聚类选根：**问题句 > 找漏项 > 分数**；陈述句在 ask 时转成“请确认…是否成立？”。

**第二次**：触发 ask，2 条：

1. “围一块矩形菜地”是否要求篱笆构成完整闭合矩形，还是可以贴墙形成矩形区域；
2. “矩形”是否包括正方形。

**结论：真实链路跑通；但抽取有随机性，重要任务建议抽 2 次取并集。**

---

## 15. 组件化与知识摄取（2026-11-24）

### 15.1 可移动部件

`brain/contracts.py`：

| Port | 作用 |
|---|---|
| `MemoryPort` | 检索、写情景/事实/规则 |
| `KnowledgePort` | 事实/规则读取 |
| `ModelPort` | `complete(prompt)` |
| `DecisionPort` | `think(task)` |

`ExternalBrain` 支持注入：

```python
ExternalBrain(
    memory=..., knowledge=..., solver=..., answerer=...,
    extractor=..., extract_samples=2,
)
```

默认实现可替换；已有测试用 `FakeMemory` 验证换记忆不换决策。

### 15.2 知识摄取

`brain/ingest.py`：

```python
Ingestor(store, llm).ingest(source, text, max_claims=20)
```

- LLM 只负责“抽 claim”；
- **没有 `quote` 的条目直接丢弃**；
- `kind=rule` 写 rules，其余写 facts；
- 状态一律 `draft`，不能直接 `approved`。

### 15.3 内容建设

见 `KNOWLEDGE_BASE_CONTENT.md`：

- 七类知识：entity / concept / fact / rule / procedure / example / constraint；
- 字段：source + quote + confidence + status；
- 冷启动先做 3 个领域，每域 50–100 条；
- 摄取流水线：解析 → 分块 → 抽 claim → 去重 → 分类 → 审核 → 入库。

### 15.4 自学习

见 `SELF_LEARNING_ARCHITECTURE.md`：

- **机制学，模型换**；
- 权重层/机制层/数据层分开；
- 模型 profile + 评估门 + 回滚。

### 15.5 测试

- brain 17 个；
- 全项目 **204/204** 通过。


## 16. 双库物理隔离与覆盖率账本（2026-11-30）

详见 `DUAL_STORE_REFACTOR.md`。要点：

- `brain/dualstore.py`：`KnowledgeStore`（`doc_id` 强制、对业务层只读）与
  `MemoryStore`（`source` 强制、版本化可写）各自独立 SQLite 文件，不共享连接；
- `brain/coverage.py`：新增 `CoverageResult(knowledge_hit, memory_hit, gap)`，
  与旧的六维 `ensure()` 并存，两者语义不同、不可混用；
- `brain/retrieval.py`：`DualStoreRetriever` 一次问两个库，产出覆盖率账本；
- `evoc_engine.py`：零命中封死 `sample/reason/retrieve`、只留 `ask`；
  部分命中放开 `reason`；覆盖完整把 `ask/reason` 一起封死；
- 空库不启用门控（`provisioned`），避免全新安装对每个任务都追问；
- 迁移：旧 `facts/rules/episodes` 全部落 `MemoryStore`，**一条都不进知识库**
  （旧库没有 `doc_id`）；
- 摄取：`Ingestor.ingest(doc_id, text, ...)` 强制 `doc_id` + 段落锚点
  `doc_id#chunk_NN`，写入 `KnowledgeStore`；空 `doc_id` 在调 LLM 之前就被拒；
- 检索诊断：`candidate_but_filtered` 记录「字面命中但已失效」的候选；
- 诊断路由：`CoverageResult.diagnosis` 区分 MISSING / EXPIRED / FILTERED，
  EVOC 按类型偏置动作（ask / reason / retrieve），并打印决策 trace；
- Tool 闭环：`contracts.Verifier` → `MockExternalVerifier`（外部查证）→
  `KnowledgeRefresher`（旧版本废弃 + 新版本入库），EXPIRED 第一次走 tool，
  修完再问即直接作答；
- 外层：`brain/agent_loop.py: AgentController.chat()` 把多轮原子 think
  收成一次对话（熔断 3 轮、中间态不外露、只有真的核对才打印进度）；
- 会话：`brain/session_store.py` 独立存放多轮原文（不写 MemoryStore、
  不进检索），`AgentController` 自动拼接最近 N 轮；
- 真实业务：`demo_real_world.py` 审计 `demo_real_world/vulnerable_app.py`，
  `LocalStandardVerifier` 现场读规范目录，把过期规范换成 2024-11 版；
- 版本语义：`doc_version` 与库内 `version` 分离，`KnowledgeRefresher`
  在写入前做版本裁决，低版本一律拒绝（防静默回滚）；
- 信任门：`brain/trust.py` 在写库前校验来源白名单与内容签名，
  版本更高但来源不可信的内容一律拒绝（防投毒）；
- 测试：brain **181/181**、根目录 **175/175**。
