# PolicyStore + Eval Gate

> 自学习不是“改了就算”，而是“改了、验证赢过旧版、才上线”。

---

## 1. PolicyStore

新表：

```sql
CREATE TABLE policy_versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  key TEXT, version INTEGER, value TEXT,
  status TEXT,          -- candidate | active | archived
  created_at REAL, reason TEXT,
  UNIQUE (key, version)
);
```

API：

```python
ps = PolicyStore(store)
v1 = ps.put("evoc_priors", {...}, "active")
v2 = ps.put("evoc_priors", {...}, "candidate")
ps.promote("evoc_priors", v2)
ps.rollback("evoc_priors", v1)   # 生成新 active 版本
```

- 只有 `active` 会被 `ExternalBrain` 加载；
- `candidate` 先放着，评估通过再提升；
- 历史版本不删除，可回滚。

---

## 2. EvalGate

```python
gate = EvalGate(min_delta=0.01, max_cost_increase=0.2)
result = gate.compare(tasks, runner, old_policy, new_policy)
```

通过条件：

1. `new_score >= old_score + min_delta`；
2. `new_cost <= old_cost × 1.2`；
3. `scope_violation == 0`；
4. 旧策略本身也不能有 scope violation。

`runner(task, policy)` 返回：

```python
{"score": 0.8, "cost": 1.0, "scope_violation": False}
```

---

## 3. 一键提议

```python
version, result = gate.propose(
    PolicyStore(store), "evoc_priors", candidate, tasks, runner)
```

- 先写 `candidate`；
- 跑留出任务比较；
- 通过才 `promote`；
- 失败保留 candidate，不生效。

---

## 4. 与靶场先验接线

```bash
# 写入候选（不生效）
python -m brain.lab_policy --db brain_knowledge_v2.db --apply

# 评估通过后，人工提升
python -m brain.lab_policy --db brain_knowledge_v2.db --promote
```

`ExternalBrain` 只读 `PolicyStore.active("evoc_priors")`。

---

## 5. 留出任务集

```python
store.add_eval_task("t1", "用20米篱笆围矩形菜地，最大面积？", "25")
store.add_eval_task("t2", "回测必须扣除什么？", "手续费与滑点")
```

- 表：`eval_tasks(id, task, expected, tags, meta)`；
- 任务集与训练/生产数据隔离；
- 不能拿见过答案的任务当 held-out。

---

## 6. 定时评估 Runner

```python
runner = EvalRunner(store, runner_fn, key="evoc_priors")
runner.run_once()                         # 跑一轮
runner.run_forever(interval=3600)         # 每小时一轮
```

`run_once`：

1. 读最新 `candidate`；
2. 跑 `eval_tasks`，与 `active` 比较；
3. 通过 → `promote`；失败 → `archive`；
4. 返回 `promoted / held / no_tasks / no_candidate`。

`runner_fn(task, policy)` 返回：

```python
{"score": 0.8, "cost": 1.0, "scope_violation": False}
```

### 接真实 ExternalBrain

```python
from brain.brain_runner import make_brain_runner

runner_fn = make_brain_runner("brain.db", llm=DeepSeekLLM(meta=meta))
```

`make_brain_runner` 会：

- 构造 `LLMSolver` / `LLMAnswerer` / `ConstraintExtractor`；
- 把 System Prompt 的元规则注入 LLM；
- 每次评估时临时把候选 `policy` 写入 `env.action_priors`；
- 用 `expected` 做精确/包含匹配，缺 `expected` 时给 0.5。

---

## 7. 自动化 Canary（task 级）

```python
canary = Canary(store, PolicyStore(store), "evoc_priors",
                candidate_version=v2, fraction=0.1,
                min_samples=40, abandon_after=1800)
arm = canary.begin(task_id)
canary.ask(task_id)          # 每轮 ask +1
canary.finish(task_id, 1.0)  # terminal
canary.user_score(task_id, 1.0)  # 单侧哨兵，不进均值
status = canary.evaluate()
```

- 一个 task 一行，UPSERT；
- 只有 `terminal` 进均值；
- `open` + `abandoned` 计入悬空率；
- 超时（默认 1800s）判 `abandoned`；
- 候选闭环率低于 active 超过 0.2 → `held`；
- `user_score` 显著更差且样本 ≥5 → `hold_for_review`，不自动恢复；
- 候选 scope violation → 立即回滚。

---

## 8. HTTP `/think` 分流

```bash
python -m brain.server --db brain.db --port 8765 \
  --canary-version 2 --canary-fraction 0.1 \
  --canary-min-samples 40 --canary-abandon-after 1800
```

请求 `/think` 时：

1. 按 `task_id` 哈希决定 `active` / `candidate`；
2. 取 policy，写入本次请求的 `env.action_priors`；
3. `/think` 内部 `begin(task_id)`；
4. `answer` → `finish(terminal)`；`ask` → `ask(+1)`；
5. `/feedback` 的 `score/accepted` → `user_score`，只做哨兵；
6. feedback 命中后第二轮 `/think` 也写 trace（`gate=feedback`）。

返回体：

```json
{"canary": {"arm": "candidate", "status": "waiting", "version": 2}}
```

**旧 `canary_samples` 不迁移、不读取；新口径从 `canary_tasks` 空表开始。**

---

## 9. 测试

- 版本创建 / 提升 / 回滚；
- 评估通过、分数下降、scope violation 三类；
- `propose` 只在通过时 promote；
- 留出任务 / Runner 的 promote / held / no_tasks；
- Canary：UPSERT 一行、abandoned 不进均值、低闭环率不 promote、单侧哨兵不自动恢复；
- Brain runner 的 policy 应用、精确/包含评分；
- HTTP `/think` 的分流 + feedback 分支 trace；
- 全项目 **309/309** 通过。

---

## 10. 一句话

> **候选不等于上线；没有留出评估的“学习”，只是换了个参数。**
