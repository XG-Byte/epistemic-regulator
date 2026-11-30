# 反事实敏感度：用测量替代 impact 估计

> 不问“这道题通常缺什么”，问“改变哪个未知量会让结论翻转”。

---

## 1. 为什么

- checklist 是枚举，换题型就漏；
- 模型估 `impact` 不可靠；
- 多轮对话没有停止条件，会变成纠缠。

敏感度把“承重假设”从主观标签变成可测量。

---

## 2. 流程

```
1 现有信息 → 临时结论骨架
2 列出机制需要的未确认量
3 每个量取 low/high 扰动
4 看结论是否翻转/显著变化
5 变了 → 必须问；没变 → 假设
6 问最敏感项，回答后重算；全部低于阈值则停
```

---

## 3. 数据结构

`brain/sensitivity.py`：

```python
Unknown(name, question, low, high, base=None)
Sensitivity(name, base_outcome, low_outcome,
            high_outcome, delta, flips, kind)
```

分析：

```python
engine = CounterfactualSensitivity(
    flip_threshold=0.2, ask_threshold=0.15)
results = engine.analyze(unknowns, evaluator, interactions=True)
next_q = engine.next_question(results)
assumptions = engine.assumptions(results)
```

- `evaluator(assignment) -> float`：临时结论的分数；
- `flips`：符号翻转或相对变化超过阈值；
- `kind=interaction`：两两联合扰动。

### 3.1 evaluator 必须是廉价骨架

**不要跑完整答案。** 6 个 unknown × 单变量/交互 = 70+ 次结论生成，
每次一次 LLM 调用，成本会炸。

`brain/skeleton.py`：

```python
Skeleton(required_capital, available_capital, survival_cost,
         expected_return, ruin_probability,
         time_required, time_available, legal_ok)

SkeletonEvaluator(skeleton)(assignment) -> float
```

- 资本/时间/存活/风险用算式；
- 法律/技能匹配只走 LLM 输出方向，不写答案；
- 骨架信息量 `info_score` 用于停止 guard。

### 3.2 级联，不并行

```
全部候选 → 粗筛（资本/时间/非法）→ top 2-3 → 敏感度
```

`coarse_filter(options, capital, time_hours)`：
宁可多留，不误杀可行项；不对 7 个候选都跑敏感度。

---

## 4. 交互

对每一对未知量做 `low×low` / `high×high`：

- 联合变化 > 单个变化 → 标记 `A×B`；
- 不需要手写 `depends_on`。

---

## 5. 停止条件与 guard

```
反复问 delta 最大的未知量
回答后重算
直到所有 delta < ask_threshold
```

但如果所有 delta 都低，**不能直接停**：

```
if delta 全低 and skeleton_info < info_threshold:
    强制问 delta 最大的项
    trace 记 skeleton_low_info
```

否则一个“永远输出可以尝试”的粗骨架，能刷出 0 次提问的假通过。

### 5.1 阈值

- `delta = |Δ| / max(|基线|, scale, ε)`；
- `ε=1e-6`；
- `scale` 由 unknown 自带，避免货币/概率量级不同；
- `flip_threshold=0.2`，`ask_threshold=0.15`。

---

## 6. 机制 schema 补充

`MechanismOption` 已加：

- `payback_period`：回本周期（时间，不是金额）；
- `financing_path`：自有/贷款/分期/合伙/预付；
- `min_viable_scale`：缩到多小还能成立；
- `risk_adjusted_return`：最坏情况年化/存活概率调整后的收益。

这些字段是下一步“约束重构器”的输入。

---

## 7. 测试

- 资本 vs 时间：资本敏感度更高，`next_question=capital`；
- 二值结论：资本低/高翻转；
- 交互：联合扰动被识别；
- 低信息骨架：强制问 + `skeleton_low_info`；
- 粗筛：资本明显不符/非法被砍；
- 全项目 **309/309**。

---

## 8. 下一步

把门禁从二值改成三值：

1. 直接可行；
2. 在 X 条件下可行（贷款 N / 回本 M 月 / 规模缩到 Z）；
3. 不可行。

先做敏感度，再做门禁——顺序不能反。

---

## 9. 验收

一个真实目标走完，敏感度驱动的提问次数应落在 **1–3 次**：

- 0 次：guard 没生效，或骨架信息量太低；
- 7 次：阈值太松，或 evaluator 噪声太大。

这个数比单测更能说明引擎是否在工作。

---

## 10. 接入架构（2026-11-26）

**串联，不并列：**

```
Sensitivity.delta
  → Constraint.delta_u
  → Assumption.delta_u
  → EVOC ask 估值
  → 单个决策点
```

- `apply_to_constraints(constraints, results)` 写入 `delta_u`；
- EVOC 只读这一字段；
- 未测时回退 `impact` 是过渡态，接完 producer 后必须删掉。

**task 级状态：**

- `task_unknowns(task_id, unknown_key, value, source, round, ts)`；
- `task_rounds(task_id, round, status)`；
- 已问/已答的 key 从 roots 过滤，避免重复问。

**轮数保险：**

- 逻辑停止：delta 全低；
- 硬上限：`round > 3` 强制回答，trace 记 `round_cap_hit`。

**feedback 拆分：**

```json
{"kind": "choice", ...}
{"kind": "unknown_value", "unknown_key": "capital", "value": "5000"}
```

**每轮 trace：**

```
round / sensitivity[{key,delta}] / ask_evoc
decision / question / round_cap_hit
```

测试：**309/309**。

---

## 11. 真实目标验收（2026-11-26）

任务：`1000 元 → 10000 元，两个月`。

```text
round 1  ask   4 问
  delta_source: measured=6 fallback=0 unmeasured=0
  ask_evoc=0.9046
  asked keys: capital / survival / skills

round 2  ask   2 问
  delta_source: measured=2 fallback=0 unmeasured=0
  asked keys: 路径类型 / legal
  resolved: capital=0 / skills=0 / survival=0

round 3  ask   1 问
  delta_source: measured=2 fallback=0 unmeasured=0
  asked keys: risk
  resolved: legal=0 等

round 4  answer
  delta_source: measured=1 fallback=0 unmeasured=0
  round_cap_hit=True
```

判据：

- **提问次数 3 次**，落在 1–3（边界）；
- 第二轮问的是新 key（路径类型/legal），没有重复 capital/skills/survival；
- 已答 key 在 trace 里以 `delta=0` 的 resolved 行出现；
- `delta_source` 没有 `impact_fallback`。

### 第二个目标：三个月英语日常交流

```text
round 1  ask   4 问
  delta_source: measured=8 fallback=0 unmeasured=0
  asked keys: baseline / time / skills / 语伴

round 2  ask   4 问
  delta_source: measured=5 fallback=0 unmeasured=0
  asked keys: resources / risk / legal / target
  # 全是新 key，没有重复 baseline/time/skills/语伴

round 3  answer
  delta_source: measured=0 fallback=0 unmeasured=0
```

判据：

- **提问次数 2 次**，落在 1–3；
- 第二轮问的全是新 key；
- 已答 key 从 roots 移除，未再出现；
- `delta_source` 没有 `impact_fallback`。

**结论：** 两个目标、两条路径 fallback 都是 0；
语义槽 key 也验证了“换文本不换 key”。仍建议再跑 3–5 个目标再删回退。

---

## 12. 一句话

> **不要猜哪个假设重要；扰动它，看结论翻不翻。**
