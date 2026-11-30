# 公理修改：用户提案 + 强制验证门

> 用户不能直接改 I。只能提交候选；候选必须过决策层的漏洞检查。
> “充分验证”不是问一句“你确定吗”，而是五道门。

---

## 1. 适用范围

- 适用：用户要新增/修改 `internal_rules` 里的 axiom / invariant；
- 不适用：environment 限定条件、universal 知识；
- 原则：**用户有提案权，没有直接生效权。**

---

## 2. 五道门

```
用户提案
  → 1 形式化
  → 2 一致性
  → 3 反例搜索（决策层）
  → 4 影响评估（dry-run）
  → 5 人类签名
  → candidate → active
```

### 门 1：形式化

必须写成一条可判定语句：

- 明确主体、条件、动作；
- 禁止“总是/所有/必须”这类无限定词，除非写明边界；
- 必须列出：适用域、例外、失效条件。

**形式化不过 → rejected。**

### 门 2：一致性

- 与现有 axiom / invariant 是否矛盾；
- 与已有 rule 的优先级是否冲突；
- 是否与已有定义循环依赖。

**直接矛盾 → rejected；优先级冲突 → needs_human。**

### 门 3：反例搜索（决策层）

把候选公理放进决策层，让对抗审查生成**至少 3 个反例场景**：

- 按这条公理行动，会不会导致明显错误/伤害/荒谬结果？
- 在什么边界条件下它不成立？
- 它是否隐含了用户没说的假设？

**任一反例成立 → needs_human 或 rejected，不能直接升 axiom。**

### 门 4：影响评估

在留出任务上 dry-run：

- 有/无这条公理，决策和答案是否变化；
- 是否引入回归；
- 是否增加不可接受的成本/风险。

**没有跑过影响评估 → 不能 active。**

### 门 5：人类签名

- axiom 必须 `human=True`；
- invariant 至少人类确认；
- 提案人不能自动签名。

---

## 3. 判定

| 结果 | 含义 |
|---|---|
| `rejected` | 形式化失败、直接矛盾、反例致命 |
| `needs_human` | 有反例/优先级冲突，需人判断 |
| `ready` | 五门通过，可进入 candidate |
| `active` | 人类签名后生效 |

---

## 4. 必须暴露“用户没说的因素”

提案必须附带：

- 隐含假设；
- 适用边界；
- 失败模式；
- 与现有规则的冲突点。

**验证器的职责不是替用户补全，而是把缺失项逼出来。**

---

## 5. 例子

用户提案：

> “任何情况下都应该优先存钱。”

反例：

- 失业且无现金流；
- 医疗急用；
- 高息负债。

结论：`needs_human`，要求改写为：

> “在应急金未覆盖 6 个月支出前，优先存钱；医疗/高息负债除外。”

---

## 6. 与现有代码的接口

- `MetaCognition` 只接受 `candidate`，不直接 `active`；
- 新增 `AxiomVetter.review(proposal)`：
  - `formalize`；
  - `check_consistency`；
  - `find_counterexamples`（LLM/决策层）；
  - `impact_check`（EvalRunner dry-run）；
  - `verdict`；
- `promote(..., human=True)` 仍保留，但只有 `ready` 提案能走到这一步；
- 所有提案与结论写 `trace` / `meta_rules` 版本。

---

## 7. 验收

1. 用户直接改 axiom → 被拒绝，只能生成 candidate；
2. 矛盾提案 → `rejected`；
3. 有反例提案 → `needs_human`；
4. 无反例 + 影响评估通过 + 人类签名 → `active`；
5. 任何 active axiom 都能追溯：谁提的、过了哪些门、反例是什么。

---

## 8. 已实现（2026-11-25）

`brain/axiom_vetting.py`：

- `AxiomProposal` / `VettingResult`；
- `formalize`：过短、无边界全称 → rejected；
- `check_consistency`：与 active 公理矛盾 → rejected；
- `find_counterexamples`：LLM 对抗审查，返回反例 → needs_human；
- `impact_check`：可注入 runner；未跑 → needs_human；负影响 → rejected；
- `commit`：只有 `ready + human=True` 才写 candidate，不直接 active。

测试：**309/309**。

**当前限制：**

- `impact_runner` 需外部注入，默认 `needs_human`；
- 反例依赖 LLM 质量；
- `commit` 只落 candidate，正式 active 仍需 `MetaCognition.promote`。

---

## 8. 一句话

> **用户能改宪法，但必须先证明这条修正案不会把系统带进沟里。**
