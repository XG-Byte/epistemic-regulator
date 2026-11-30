# 通用 Goal Engine：不做题型 handler

> 不是“每个问题一个处理方式”，而是：
> 目标 → 必要条件 → 未知项 → 提问 → 机制 → 可行性 → 计划。

---

## 1. 为什么不能按题型写

- 题型无限，handler 也无限；
- 每加一个领域就要改代码；
- 题型之间大量重叠，复制会分叉；
- 新问题永远落在“没写 handler”的空档里。

**题型清单只能做回归测试，不能做运行时路由。**

---

## 2. 通用编译链

```
GoalFrame        当前状态 / 目标 / 期限 / 资源
  ↓
Requirements     达到目标必须满足什么（必要条件树）
  ↓
Gaps             哪些条件未知 / 不确定 / 冲突
  ↓
Questions        只问 user-only、高影响、不可推断的
  ↓
Mechanisms       通用机制族 + 领域知识
  ↓
Feasibility      法律 / 生存 / 时间 / 能力 / 风险
  ↓
Plan             成本覆盖 + 执行步骤 + kill criteria
```

---

## 3. 固定维度，而非固定题型

任何目标都沿同一组维度拆：

| 维度 | 问题 |
|---|---|
| 目标 | 到什么程度、何时、以什么衡量 |
| 资源 | 本金、设备、渠道、人脉 |
| 能力 | 技能、经验、时间 |
| 环境 | 地点、市场、平台 |
| 法律 | 许可、合规、税务 |
| 成本 | 生存成本、交易成本、机会成本 |
| 需求 | 谁付钱、为什么付、竞争 |
| 风险 | 归零、回撤、失败模式 |
| 执行 | 第一步、里程碑、停止条件 |
| 证据 | 哪些是事实、哪些是假设 |

**维度是固定的；具体问题是生成的。**

---

## 4. 领域知识放 K，不放代码

- 法规、平台规则、行业惯例 → 知识库（带 jurisdiction/version）；
- 通用机制族 → 知识库条目：

```
labor        用时间/技能换钱
arbitrage    低买高卖/信息差
production   做产品/内容/服务
leverage     借力/外包/合作
compounding  复利/长期积累
trading      交易/投机（高风险）
competition  竞赛/赏金
```

- 具体到“篱笆/财务/搬家”，由检索 + LLM 生成，不写 handler。

---

## 5. 找漏也要通用

GapFinder 三路并用：

1. **必要条件树**：要达成目标，必须先满足什么；
2. **检索**：相似目标、法规、失败案例；
3. **对抗审查**：什么假设一旦错了，答案就废。

输出统一为 `Gap`：

```
text / dimension / scope / owner / impact / why / evidence
```

---

## 6. 提问策略

只问：

```
owner == user
且 scope ∈ {environment, rule}
且 impact > 阈值
且 不可从上下文推断
且 问的成本 < 猜错的期望损失
```

其余：

```
假设 + 标注 + 敏感性
```

---

## 7. 现有代码怎么改

- `PROBLEM_CHECKLISTS` 从运行时降级为**测试夹具**；
- 新增 `GoalFrame` / `GapAnalyzer` / `MechanismGenerator` / `FeasibilityEvaluator`；
- `Constraint` 继续用 `scope/owner/kind`；
- 题型检测只用于 eval，不用于回答路径；
- 用同一套流程跑财务、篱笆、搬家、学习四个域，验证通用性。

---

## 8. 验收

1. 不写新 handler，能处理一个没见过的目标；
2. 输出必要条件树，而不是直接答案；
3. 只问 user-only 高影响项；
4. 方案来自通用机制族 + 检索，不来自 if-else；
5. 每条方案有法律/生存/风险门与执行步骤。

---

## 9. 已实现（2026-11-26）

- `brain/goal_frame.py`：`GoalFrame`、`parse_goal`、`should_analyze`；
- `brain/coverage.py`：固定六维覆盖；
- `brain/mechanism_generator.py`：通用机制族生成候选；
- `ConstraintPipeline` 运行时不再调 `PROBLEM_CHECKLISTS`；
- 旧 `PROBLEM_CHECKLISTS/apply_checklists` 已从主代码删除；
- 开放目标自动问 4 个关键点。

真实财务题最终问：

```
1. 每月必要生活开支/负债/家庭责任
2. 可投入时间 + 可变现技能/人脉
3. 1000 元亏光是否可接受
4. 所在司法辖区对交易/加密/博彩/代购/许可的限制
```

测试：**309/309**。

### 仍未做

- `FeasibilityEvaluator`：法律/生存/时间/能力/风险门；
- 每条方案的成本覆盖与执行步骤；
- 把 Generator 接进 `ExternalBrain` 的“用户回答之后”阶段。

---

## 10. 一句话

> **机制不是“问题分类器”，是“目标编译器”；题型只是测试用例，不是代码分支。**
