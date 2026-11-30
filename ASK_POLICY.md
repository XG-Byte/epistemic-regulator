# Ask Policy：只问限定条件，不问 AI 自己该会的

> 问 = 补用户私有信息；答 = 给方向、答案、潜在问题。
> 不是为了问而问。

---

## 1. 两轴分类：owner × scope

单看 `owner=user/ai` 不够，必须再分 `scope`：

| scope | 含义 | 例子 |
|---|---|---|
| **environment** | 只对当前用户/现场成立 | 月收入、风险偏好、能否靠墙 |
| **rule** | 规范/法规/公司/领域规则，带管辖与时效 | 当地税率、公司报销制度 |
| **universal** | 定义、原理、通用事实 | 机会成本、矩形面积公式 |

### 路由

| scope | owner | 处理 |
|---|---|---|
| environment | user | 高影响才问；否则假设 |
| environment | inferable | 不问，假设 |
| rule | user/管辖 | 只问管辖/时效，不问原理 |
| rule | general | 进规则库（带 jurisdiction/version） |
| universal | ai | **直接进知识库**，永不问 |

**不需要环境与规则的，就是 universal，直接进 K。**

---

## 2. 用户限定条件

- 财务：收入、支出、资产、负债、家庭、所在地、税制；
- 偏好：风险承受、期限、流动性、目标；
- 约束：预算、截止时间、合规、不可动用的钱。

这些是 **environment**，不是知识。

---

## 3. 专业原理（AI 的工作）

- 机会成本、边际成本、沉没成本；
- 分散化、复利、风险溢价；
- 税制原理、现金流折现；
- 权衡与取舍。

这些是 **universal**，直接进 K，不问。

---

## 4. 提问准入

```
ask 仅当：
  owner == user
  且 scope in (environment, rule)
  且 impact > 阈值
  且 不可从上下文推断
  且 问的成本 < 猜错的期望损失
```

否则：

```
先给答案 + 显式假设 + 敏感性
```

---

## 5. 输出格式

```text
在以下假设下：
- 月收入 1 万
- 风险承受中等
- 期限 3 年

方向：...
答案：...
如果收入/风险/期限变化，结论会怎么变：...
主要风险：...
```

**方向、答案、潜在问题，是 AI 的输出；限定条件才是 AI 的提问。**

---

## 6. 两个例子

### 财务问题

应该问：

- 月收入/支出？
- 资产/负债？
- 风险承受？
- 期限/目标？

**不该问：**

- “要不要考虑机会成本？”
- “边际成本是什么？”
- “你理解复利吗？”

### 篱笆问题

应该问：

- “一边靠墙，还是四面都围？”（用户意图/现场条件）

**不该问：**

- “矩形是否包括正方形？”（定义，AI 自己定）
- “要不要考虑面积公式？”（原理，AI 自己会）

---

## 7. 系统要改的地方

1. `Constraint` 增加：
   - `owner`：`user | ai`
   - `scope`：`environment | rule | universal`
   - `kind`：`parameter | preference | definition | principle | policy`
2. `find_missing` 只找 **user-only、scope 为 environment/rule**、且会改变答案的限定条件；
3. `filter_and_cluster`：`scope=universal` 或 `owner=ai` 永不进 ask；
4. `ask_prompt`：
   - `parameter` → 填空（“月收入（元）”）；
   - `preference/ambiguity` → 选项；
5. `Ingestor` 按 scope 路由：
   - `environment` → `raw_events` / 任务上下文，**不进 K**；
   - `rule` → 规则库（带 jurisdiction/version）；
   - `universal` → 直接 draft → 审核 → K；
6. `ExternalBrain`：不问时输出“假设 + 答案 + 敏感性 + 风险”；
7. 元认知加一条不变量：

> 只问用户独有的 environment/rule；universal 由 AI 补全并直接进知识库。

---

## 8. 验收

1. “解释机会成本” → 直接答，不问；该条进 K；
2. “我月入 1 万，想 3 年存钱” → 最多问 1–2 个 environment 限定条件，其余假设；
3. 篱笆题 → 问“靠墙/四面”（environment），不问“矩形含不含正方形”（universal）；
4. 当地税率 → 只问管辖/时效（rule），不问税制原理（universal）；
5. environment 不进 K；universal/rule 进 K；
6. 任何 ask 必须能回答“为什么非问不可”。

---

## 9. 一句话

> **AI 问的是“你的情况”，答的是“你的问题”；不是把作业推回给用户。**

---

## 10. 已实现（2026-11-25）

- `Constraint` 增加 `scope / owner / kind`；
- `ConstraintPipeline.select_for_ask` 只保留 `owner=user` 且
  `scope ∈ {environment, rule}`；
- `ask_prompt` 对 `kind=parameter` 用“请填写”，不再硬套“是否成立”；
- `Ingestor` 按 scope 路由：
  - `environment` → `raw_events`；
  - `rule` / `universal` → draft；
- 测试：**309/309**。

### 仍未做

- “假设 + 答案 + 敏感性 + 风险”的输出模板；
- `rule` 的 `jurisdiction / version` 字段；
- 真实 LLM 对 `scope/owner` 的分类准确率校准。

---

## 11. 真实 DeepSeek 分类结果（2026-11-25）

### 财务题

“我月入1万，想3年内存钱，应该怎么安排？”

- 问：目标金额、每月可结余金额（parameter）；
- 不问：复利/机会成本（universal, ai）、输出风格（style, ai）；
- `askable` 只剩两个 parameter，符合预期。

### 机会成本题

“解释机会成本，并说明它在个人理财中的意义。”

- 全部为 `owner=ai / scope=universal / kind=definition|principle|style`；
- `askable = []`，直接答，符合预期。

### 篱笆题

- 只问“20米是否围成完整矩形四条边”（parameter）；
- **靠墙/四面这轮没被抽出**；“不考虑门/地形”被标成
  `owner=ai / scope=environment`，因此不 ask。

### 下一步 → 已补（2026-11-25）

**1. 按题型清单补偿召回**

`fence_max_area` 清单强制注入：

```
靠墙 environment user ambiguity 0.9  ['四面围', '一边靠墙']
正方形 universal ai definition 0.2
非矩形 universal ai definition 0.4
门     environment ai style 0.1
```

即使 LLM 漏掉“靠墙”，清单也会把它顶成 askable。

**2. 假设分两档**

| 类型 | 条件 | 处理 |
|---|---|---|
| 简化 | `environment + ai + impact<0.5` | 静默，只进 trace |
| 承重 | `environment + ai + impact>=0.5` | 注入 solver context，要求声明 |

答案后置审计：高影响假设的 `key` 必须在答案中出现，否则
`assumption.undeclared` 进 trace。

**3. 固定回归集**

`brain/seed_eval_tasks.py` 已把三题写入 `eval_tasks`：

```
real-finance-saving
real-opportunity-cost
real-fence-wall
```

**结论：**

- 财务题、机会成本题分类正确；
- 篱笆题靠清单兜住；
- 仍要关注 `environment + ai` 的 impact 估计是否准确。
