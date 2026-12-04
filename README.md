# Epistemic Regulator（认知调节器） <sub>v1.0.0</sub>

[![secret scan](https://github.com/XG-Byte/epistemic-regulator/actions/workflows/secrets.yml/badge.svg)](https://github.com/XG-Byte/epistemic-regulator/actions/workflows/secrets.yml)
[![Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

> **这是一个完全不依赖特定大模型的本地认知控制内核。**
>
> LLM 只是它调度的一个执行器：换 DeepSeek、换本地模型、甚至换成一个模板函数，
> 内核的检索、诊断、算账、验证、写入逻辑一行都不用改。

| 层 | 名字 | 回答什么 |
|---|---|---|
| 机制层 | **Epistemic Regulator**（认知调节器） | 面对有缺口的信念，下一步做什么 |
| 存储层 | **Dual Store**（凭据双库） | 记忆与知识凭什么进库、什么时候失效 |

一句话：**以「缺了什么」为控制信号、以「凭什么」为写入门槛、以「有效期」为失效依据的信念调节器。**
它不存东西，它记的是「凭什么」这笔账。

> 完整机制见 [ARCHITECTURE_FULL.md §0](ARCHITECTURE_FULL.md#0-这是什么命名与机制总述)——
> 那一章是独立的，读完它不需要读后面的任何章节。

`416 tests passed` · `python 3.12` · `零第三方依赖`（`rich` 仅用于可选的演示客户端，且有降级分支）

---

## 30 秒看懂

一次提问进来，内核做四件事：

1. **检索**：同时问两个物理隔离的库（外部知识 `doc_id` 强制 / 内部记忆 `source` 强制）；
2. **诊断**：把「缺了什么」拆成 `MISSING / EXPIRED / FILTERED`，而不是扔一个 `coverage=0.4`；
3. **算账**：按缺口类型给动作定价（问人 / 深挖 / 重查 / 生成 / 止损），零命中时不烧推理；
4. **自愈**：知识过期就去源头重验证，过版本门与信任门才回写，然后自动重答。

外面套一层 `AgentController`，把「多轮原子 think」收成「一次对话」——用户只看到
两行进度日志和一份最终答案。

---

## 三张图

### ① 内核：一次 `think()` 内部发生了什么

![内核机制架构图](docs/figures/kernel.png)

七个层次：输入感知 → 元认知（公理 + 双门）→ 双库存储 → 覆盖率账本 → EVOC 算账 →
五动作空间 → 执行输出，外加一个自学习飞轮。

### ② 双库：知识与记忆物理隔离

![双库物理隔离](docs/figures/dual-store.png)

一个外部知识库（只读、`doc_id` 强制、人工导入）+ 四类记忆（工作/语义/程序/情景），
两套出处契约、三条通道——其中「导入」这条**没有门**，因为人工入的是权威资料，
不能让蒸馏产物写进去。

### ③ 外壳：一次对话 = 一个答案

![Agent Shell](docs/figures/shell.png)

准入 → 循环 → 熔断 → 降级。外壳只依赖内核的四个契约面，
中间态只进审计、不进用户视野。

---

## 测试

![416 tests passed](docs/figures/tests-green.png)

```bash
# 1) 门面层（brain/）
python -m unittest discover -s brain/tests -t .        # 227

# 2) 引擎层（根目录 18 个模块）
python -m unittest test_evoc_engine test_retrieval test_constraint_extractor \
  test_retrieval_calibration test_cognitive_graph test_graph_integration \
  test_evoc_coverage test_diagnosis_routing test_tool_verify test_real_world \
  test_version_guard test_trust_gate test_gap_mix test_verifiers test_verify_tools \
  test_boundary test_environment_infer test_graph_feedback   # 183

# 3) 扫描器契约测试（Python 与 PowerShell 两份实现必须逐条一致）
python -m unittest discover -s tests -t .              # 6
```

**416 passed / 0 failed / 0 skipped。**

> `trading/`（BTCUSDT 1m 策略回测，75 个测试）是独立的交易研究子项目，
> 含具体策略参数与交易所数据派生物，**不随本仓库开源**。

---

## 评测：修，还是不修 —— 以及一个对我不利的结论

`eval/` 里有一套可复现的对照实验（合成任务、固定种子、不调模型）：

| 严重度 | `ours` coverage | `repair_scalar`（同回路·盲选） | `no_repair` | `scalar_rag` |
|---|---|---|---|---|
| 0.2 | 1.000 | 1.000 | 0.953 | 0.833 |
| 0.6 | 0.912 | 0.913 | 0.498 | 0.333 |
| 1.0 | 0.796 | 0.800 | 0.167 | 0.000 |

**有修复回路 vs 没有**：严重度 1.0 时 0.796 vs 0.167 —— 差 4.8 倍。这是真实的收益。

**分型 vs 盲选**：在宽松预算下没有差别（动作都能做完，顺序无关）；
但在**稀缺预算**下（只够做一次动作）分型在每个严重度都高于盲选（+0.013 ~ +0.051）。
**分型的价值是预算稀缺度的函数，不是普适的。**

而当前实现（按主导类型）在高严重度下是错的：0.197 vs 盲选 0.316。

为什么分型会失效：动作成本是唯一区分因素（`tool` 0.05 < `ask` 0.20），
而「永远先做最便宜的可行动作」这个固定顺序，恰好等价于按类型选。
分型要产生价值，需要成本顺序与用途顺序不一致、且预算稀缺——**稀缺预算实验正是造出了这两个条件**，
结果见 `eval/README.md` §7：分型在每个严重度都高于盲选（+0.013 ~ +0.051）。

```bash
python eval/run.py --tasks 200   # → eval/out/metrics.csv
python eval/plot.py              # → eval/out/fig{1,2,3}-*.png
```

稀缺预算下（只够做一次动作）出现了差别，而且**当前实现是错的**：

| 严重度 1.0 | `per_need`（逐 need 定价） | `ours`（主导类型） | `blind`（盲选） |
|---|---|---|---|
| coverage | 0.287 | **0.197** | **0.316** |

`_dominant()` 只要存在一个过期项，就整轮按 EXPIRED 定价——高严重度时比完全不用类型还差 38%。
逐 need 定价能把 0.197 提到 0.287（+46%），验证了修法方向；但仍不如盲选，
因为「一次 retrieve 修一整批」这种批量收益没被建模。**这是已知缺陷，不是结论。**

**这是机制验证，不是 benchmark**；设计细节、消融、稀缺实验与边界见 [eval/README.md](eval/README.md)。

## 安全链路：每一环都能拒绝

```
检索 → 诊断 → 重验证 → 版本裁决 → 信任门
```

- [x] **检索** —— `DualStoreRetriever` 同时查双库，产出 `CoverageResult(knowledge_hit, memory_hit, gap, diagnosis)`
- [x] **诊断** —— 缺口分三类：`MISSING`（库里没有）/ `EXPIRED`（有但过期）/ `FILTERED`（有但没过门槛）
- [x] **重验证** —— `tool` 动作调用 `Verifier`；`KnowledgeRefresher` 把旧版本标记废弃、写入新版本
- [x] **版本裁决** —— 外部版本必须**严格高于**库内版本，否则拒绝回滚（`v1(2021)` 不会被 `2021` 覆盖）
- [x] **信任门** —— 写入前校验来源白名单 + 内容签名（HMAC）；不可信来源即使自称「2099 版」也进不来

每一环的拒绝路径都**不写库、不假装成功**，而是返回 `is_updated=False` + 理由，
最终由外壳标 `degraded=True` 如实告诉用户。

实测（`python demo_real_world.py`）：

```
回滚防护试跑：假装外部源只剩下 2021 旧版
   裁决 : 拒绝写入    理由 : 外部源版本 2021 低于库内 2024-11，拒绝回滚

投毒防护试跑
   不可信来源（自称 2099 版）  → 拒绝写入：来源「evil-hub」不在白名单
   可信来源名 + 伪造签名      → 拒绝写入：签名校验失败
```

---

## 快速开始

纯标准库，不需要装任何东西（Python ≥ 3.10）：

```bash
# 真实业务演示：审计一个真有漏洞的脚本，并自动把过期的安全规范升级到最新版
python demo_real_world.py

# 灰度观测：把后果账本落盘，再看来源可靠性快照
python demo_real_world.py --ledger ./state/consequence.db
python tools/source_snapshot.py ./state/consequence.db

# 单步原子回合（可复现、可审计）
python -c "from brain.core import ExternalBrain; b = ExternalBrain(':memory:'); print(b.think('解释机会成本').text)"

# 一次对话（自动吞掉中间态，含熔断）
python -c "from brain.agent_loop import AgentController; from brain.core import ExternalBrain; b = ExternalBrain(':memory:'); print(AgentController(b).chat('解释机会成本').text)"
```

配了 `DEEPSEEK_API_KEY` 就用真 LLM 写报告，没配就用确定性模板——**两种情况下
规范版本都来自知识库**，不是硬编码。

---

## 接入你自己的数据

这个仓库开源的是**机制与流程**，不是数据。这不是缺失，是分工：

> **数据你多半已经有了，难的是判断它该不该用、还成不成立、值不值得去查。**
> 这个仓库负责后者。

两个库已经建好了 —— schema、出处契约、有效期、写入闸门全都在，你只需要往里灌：

| 你想接的东西 | 入口 | 灌进去之后它帮你做什么 |
|---|---|---|
| 公司文档 / 规范 / Wiki / 手册 | `Ingestor(store, llm, knowledge=kb).ingest(doc_id, text)` | 切成带 `doc_id#chunk_NN` 锚点的条目，带有效期与权威度；过期后能被 `tool` 自动去源头重验证 |
| 结构化事实 / 偏好 / 人设 | `MemoryStore.write(MemoryRecord(...))` | 带 `source`、置信度、有效性区间；冲突时按权威度裁决，而不是「最后一条赢」 |
| 任务历史 / 运行结果 | `MemoryStore.append_episode(task, content, source)` | 只追加、永不覆盖，可回放 |
| 你自己的外部系统（内网 wiki、Confluence、工单、数据库） | 实现 `Verifier.verify(need, expired_ref) -> VerificationResult` | 知识过期时，内核会去**你指定的地方**查证；只有版本更高、来源可信才回写 |

接完之后你立刻得到的能力：

- **缺口分型** —— 不是「没命中」，而是「没有 / 过期 / 被过滤」，三种缺口对应三种动作；
- **自动修复** —— 过期知识去源头重验证，过版本门与信任门才写回，拒绝回滚、拒绝投毒；
- **降级而非编造** —— 核不上就明说核不上，而不是编一个看起来完整的答案；
- **成本可算** —— 值不值得去查、要不要问人，由 EVOC 定价，可以算出「这钱不值得花」。

`ExternalBrain(':memory:')` 启动时两个库都是空的，仓库里也没有任何 `.db` 或知识条目随行 ——
`demo_real_world.py` 自己种一条「已过期的安全规范」到内存库，跑完即销毁。

换句话说：**它给你的是「怎么判断该不该信」，不是「信什么」。**

---

## 目录

```
brain/
  core.py           门面：记忆 → 约束 → 决策 → 输出
  agent_loop.py     外壳：把多轮原子 think 收成一次对话
  session_store.py  会话原文（不写记忆库、不参与检索）
  dualstore.py      KnowledgeStore / MemoryStore 双库物理隔离
  retrieval.py      DualStoreRetriever + 覆盖率账本
  coverage.py       CoverageResult + 缺口分类 + 维度补齐
  verify.py         过期知识重验证：外部查证 → 旧的废弃 → 新的入库
  versions.py       版本解析与比较
  trust.py          来源白名单 + 内容签名（防投毒）
evoc_engine.py      EVOC 算账引擎（动作定价、覆盖门控、tool 调度）
constraint_extractor.py  任务 → 根约束 → 假设/问题
demo_real_world/    真实审计演示（目标脚本 + 现行安全规范）
docs/figures/       三张架构图 + 测试截图
SECURITY_AUDIT.md   开源前的安全与隐私审查报告（含三个踩过的坑）
scan_secrets.ps1    本地密钥扫描：TruffleHog v3 + 正则召回
.secretsignore      密钥扫描白名单（唯一来源，改这里就够）
tools/              白名单解析（Python + PowerShell 各一份）+ CI 扫描器
tests/              契约测试：两份实现必须逐条给出相同判定
.github/workflows/  CI：push / PR 时两段扫描，命中即失败
```

---

## 五条设计不变量

这五条比任何功能都重要，改动请先确认没破坏它们：

1. **无来源不入库** —— 知识缺 `doc_id`、记忆缺 `source`，直接抛 `ProvenanceError`。
2. **只追加不销毁** —— 修订 = 旧版本标记失效 + 新版本入库；`delete()` 永远抛异常。
3. **出处强制** —— 每条知识可回引到 `doc_id#chunk_NN`，每条记忆可回答「谁说的、多可信、还成立吗」。
4. **失败必留痕** —— 拒绝写入、拒绝回滚、拒绝投毒、工具报错，都有日志与返回值，不吞异常。
5. **零命中不许推理** —— 没有有效依据时，`sample / reason / retrieve` 一律 `-inf`，只剩 `ask` 或 `stop`。

---

## Roadmap

三个已知未完成项写在 [ROADMAP.md](ROADMAP.md) 里，欢迎社区开发者提 PR。

---

## License

**Apache License 2.0** —— 全文见 [LICENSE](LICENSE)。

- 可商用、可修改、可再分发；再分发时保留版权声明与许可证副本；
- 附带明确的**专利授权**：贡献者不会用专利反过来限制使用者；
- 若修改后分发，请在修改过的文件中标注变更。

```
Copyright 2026 The Epistemic Regulator Authors
```

第三方依赖：核心链路零第三方依赖（仅标准库）；`rich` 仅用于可选的演示客户端，
其许可证随包分发，与本项目无关。
