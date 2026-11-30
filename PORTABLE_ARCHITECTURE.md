# 便携化架构：把机制隔离成一个可安装的包

> 目标：不依赖 `infodyn` 工作区、不依赖某个模型、不依赖某个宿主。
> 形态：**Python 包 + 本地 HTTP/CLI 服务 + 可拷贝的数据包**。

---

## 1. 三种交付形态

| 形态 | 用途 | 入口 |
|---|---|---|
| **库** | 嵌进别的程序 | `import brain` |
| **本地服务** | 跨语言、跨宿主 | `brain serve` |
| **数据包** | 迁移/备份 | `brain export/import` |

**服务是稳定边界，库是内部复用，数据包是搬家。**

---

## 2. 目录结构

```
brain-core/
  pyproject.toml
  README.md
  src/brain/
    __init__.py
    contracts.py          # Port 协议 + 数据类
    config.py             # 路径、TOML、密钥只读 env
    store.py              # SQLite + schema_version
    memory.py
    knowledge.py
    metacognition.py
    evoc_engine.py        # 从 infodyn 顶层移入
    constraints.py        # 从 constraint_extractor.py 移入
    llm/
      base.py             # ModelPort
      deepseek.py
    ingest.py
    lab.py
    lab_distill.py
    lab_policy.py
    server.py
    cli.py
    migrations/
      001_init.sql
  tests/
  examples/
  docs/
```

**代码里不出现 `infodyn/`、`repos/`、个人绝对路径。**

---

## 3. 组件边界

```python
MemoryPort      KnowledgePort   ModelPort
DecisionPort    FeedbackPort    MetaPort
LabPort         StoragePort
```

- `StoragePort`：SQLite 只是默认实现，可换 Postgres；
- `ModelPort`：DeepSeek 只是默认适配器，可换任意 OpenAI 兼容；
- `DecisionPort`：EVOC 是默认决策器，可换；
- `MetaPort`：公理/不变量读取；
- 组合根 `Brain` 只依赖 Port，不依赖具体类。

---

## 4. 配置与路径

```
BRAIN_HOME=~/.brain      # 数据目录
  brain.db
  config.toml
  logs/
  exports/
```

`config.toml`：

```toml
[model]
provider = "deepseek"
name = "deepseek-chat"
# key 只从环境变量读：DEEPSEEK_API_KEY

[decision]
lambda_c = 1.0
lambda_h = 0.4

[server]
host = "127.0.0.1"
port = 8765
```

**密钥永不写入 config、数据库、日志。**

---

## 5. 代码与数据分离

- 包内不带 `approved` 知识；
- `brain init` 建空库 + 默认公理；
- 知识通过 `ingest` / `import` 进入；
- 旧项目 `infodyn/*.md` 不打包，只作为可选 seed。

**升级包不覆盖用户数据。**

---

## 6. CLI

```bash
brain init
brain serve --port 8765
brain think "用20米篱笆围一块矩形菜地，最大面积是多少？"
brain ingest ./docs --db ~/.brain/brain.db
brain review --db ~/.brain/brain.db
brain meta list
brain lab record --lab htb --task web --target app.lab.local
brain export ~/.brain/brain.brainpack
brain import brain.brainpack
```

---

## 7. 迁移清单

1. 建 `src/brain/` 包；
2. 把 `evoc_engine.py`、`constraint_extractor.py` 移入并改 import；
3. 所有 `brain/` 模块改成相对导入；
4. 去掉对 `infodyn` 根目录的依赖；
5. 加 `pyproject.toml` 与 `brain` entry point；
6. 加 `schema_version` 与迁移目录；
7. 把 `live_demo`、`run_ingest` 等脚本降级为 `examples/` 或 CLI 子命令；
8. 测试改用 `tmp_path`，不依赖 cwd；
9. `pip install -e .` 后跑全量测试；
10. 打 wheel，再打 Docker 镜像。

---

## 8. 便携交付

| 方式 | 说明 |
|---|---|
| wheel | `pip install brain_core-*.whl` |
| Docker | 挂载 `~/.brain`，`docker run -p 8765:8765` |
| 数据包 | `.brainpack` = SQLite + config + meta 版本 |
| 源码 | 仅开发用，不作为交付 |

---

## 9. 隔离验收

- `pip install` 后，在空目录能 `brain init && brain serve`；
- 不设置 `PYTHONPATH`、不依赖 `infodyn`；
- 换模型只改 config；
- 换机器只拷贝 `BRAIN_HOME`；
- 删除 `BRAIN_HOME` 即可干净重置；
- 全量测试在临时目录通过。

---

## 10. 一句话

> **把大脑做成一个“可安装的服务 + 可拷贝的数据目录”，代码是引擎，数据是行李，模型是耗材。**
