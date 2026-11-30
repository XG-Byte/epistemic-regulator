# 安全与隐私审查报告

> 审查对象：EVOC 认知内核 v1.0.0 开源前的仓库
> 审查日期：2026-12-01
> 结论：**可以开源**。已清理 619 项 / 857 MB 非发布内容，修复 7 处泄露，剩余 0 处真实泄露。
>
> ⚠️ 本文档**刻意不包含任何密钥样例**。写报告时把真实 key 抄进来，等于自己制造一次泄露——
> 本仓库的 CI 就抓到过作者自己（见 §3.3）。

---

## 1. 清理前后

| | 清理前 | 清理后 |
|---|---|---|
| 文件数 | 654 | 169 |
| 体积 | 858.7 MB | 2.1 MB |
| `*.db` | 18 | 0 |
| `*.log` | 402 | 0 |
| 测试 | 362 | 362（全绿） |

移出的内容全部在仓库同级的 `_attic/`（**不删除，可回滚**，且已在 `.gitignore` 里）。

---

## 2. 移出了什么

| 内容 | 体积 / 数量 | 原因 |
|---|---|---|
| `edge-profile/` | **745.9 MB** | ⚠️ 完整浏览器 profile，含 cookie / 历史 / 登录态缓存。**这是本次最大风险**：一旦进 git 历史就删不干净 |
| `data/` | 52.8 MB | 本地行情数据 |
| `repos/` | 48.3 MB | 第三方 git clone，版权与体积问题 |
| `out/` | 9.0 MB | 抓取产物（含第三方公开邮箱、抓取内容） |
| 实验脚本 | 146 个 `.py` | 与内核无关的研究脚本；其中 13 个含本机绝对路径 |
| 研究文档 | 38 个 `.md` | 交易 / 信息动力学研究，非内核文档 |
| 日志 / 数据库 | 402 / 18 | 本机运行痕迹 |
| `trading/` | 4.1 MB | 见 §4 |

保留：`brain/`、24 个内核与测试模块、`docs/figures/`、`demo_real_world/`、21 个设计文档、README / ROADMAP / VERSION。

---

## 3. 修掉的泄露与三个坑

### 3.1 修复清单

| # | 位置 | 问题 | 处理 |
|---|---|---|---|
| 1 | `demo_real_world/vulnerable_app.py` | 硬编码密钥（形似真实厂商 key） | 改为一眼假的占位符，仍能被审计 demo 的 A01 规则命中 |
| 2 | `brain/tests/test_llm.py` | 假 key 常量 | 改为 `sk-not-a-real-key` |
| 3 | `brain/tests/test_meta_store.py` | 同上 | 同上 |
| 4 | `brain/tests/test_lab_distill.py` | 内网 IP（10.x） | 改为 RFC 5737 保留段 `198.51.100.7` |
| 5 | `trading/data.py` | **`DEFAULT_DATA_DIR = r"D:\<中文目录名>\data\tick"`** | 改为相对路径 + 环境变量 `TRADING_DATA_DIR` 优先 |
| 6 | `trading/data.py`（docstring） | 同一路径 | 改为占位符 |
| 7 | `trading/README.md` | 数据源绝对路径、本机解释器路径 | 改为说明性文字 |

**扫描器自己的坑**：第一版规则只匹配 C 盘下 Users / projects / work / data 四个目录，漏掉了「盘符 + 中文目录名」这种形状
这种「盘符 + 中文项目名」。补上「任意盘符路径」规则后才发现第 5 条。
教训：**路径泄露最常出现在数据模块，而不是配置模块。**

### 3.2 ⚠️ 坑一：不要 `pip install trufflehog`

```bash
pip install trufflehog     # ❌ 装到的是 2019 年的废弃版本
```

查证结果：

| | PyPI 上的 `truffleHog` | 官方 TruffleHog |
|---|---|---|
| 版本 | **2.2.1**，作者 dxa4481 | v3.100.1（`trufflesecurity/trufflehog`） |
| 最后更新 | 2019 | 持续维护 |
| 实现 | Python 2 时代 | Go 单文件二进制 |
| 能力 | 只按**熵值**扫 **git 历史** | 扫文件系统 / git / S3 / 容器；内置 700+ 检测器 |
| 扫描工作区 | ❌ | ✅ |

**官方版没有 PyPI 包**，只发二进制（GitHub Releases）。正确做法是下载 + **校验 SHA256** 再运行——
仓库根目录的 `scan_secrets.ps1` 就是这么做的（会比对官方 `checksums.txt`，不一致直接拒绝运行）。

同理，任何"著名安全工具装个 pip 包"的想法都要先确认一下：名字抢注是供应链攻击的常见入口。

### 3.3 ⚠️ 坑二：TruffleHog 有盲区，单跑它会给你虚假的安全感

对照实验（三个样本，同一份 TruffleHog v3.100.1，`--no-verification`）：

| 样本形态 | TruffleHog | 说明 |
|---|---|---|
| `ghp_` + 36 位十六进制（GitHub PAT 形状） | ✅ 命中 `Github` 检测器 | 已知厂商格式 |
| `sk-live-` + 16 位（本项目修复前 demo 里那一串） | ❌ **没报** | 不属于任何厂商格式 |
| 一眼假的占位串 | ❌ 不报（正确） | 低熵、非厂商格式 |

原因：TruffleHog 只认**厂商的精确正则**（OpenAI 是 `sk-` + 48 位，Stripe 是 `sk_live_` 下划线 +
24 位）。**自己发明的凭证格式它一律看不见**——而开源前最怕的恰恰是这种。

所以本项目的扫描是**两段式**：

1. **TruffleHog**：高精度，几乎不误报，覆盖已知厂商；
2. **正则召回**：高召回，覆盖自造格式、绝对路径、本机用户名、内网 IP。

CI 的 `.github/workflows/secrets.yml` 同样跑两段（第二段是内联 Python，避免再加一个文件）。

### 3.4 ⚠️ 坑三：别在文档里贴密钥样例

写这份报告时，workflow 的注释里写了一个完整的历史假 key 作为例子——
CI 的第二段扫描**立刻把它自己抓了出来**（`KEY_SHAPE` 规则命中）。

这不是误报，而是正确行为：**扫描器不认识"这只是文档举例"**。
现在文档里一律写成 `sk-live-<随机串>` 这种不可匹配的形式。

GitHub 的 secret scanning 同理：它也不区分代码和注释。

---

## 4. `trading/` 为什么剥离

查证结果：**没有 API key、没有账户配置、没有交易所连接代码**（它纯用本地 aggTrades 数据回测）。
但有三件事不适合公开：

1. **具体策略研究**：4 个信号、参数、样本内外窗口、逐项回测结论数字；
2. **数据再分发风险**：`cache/` 里的 parquet / csv 派生自交易所数据，公开分发可能违反其条款；
3. **与内核零耦合**：它自己写明"不改动 `evoc_engine.py` 一行"，剥离不影响 362 个测试。

不采用 `mock_trading/` 的理由：mock 版要么失真到无法判断代码真假，要么保留真实策略骨架（同样泄露）。

已移到 `_attic/trading/`。恢复前请先把 `trading/data.py` 的数据目录设为环境变量：

```powershell
$env:TRADING_DATA_DIR = "D:\<你的数据目录>\tick"
```

---

## 5. 残留风险（诚实清单）

1. **正则扫描有漏网可能**：跨行拼接的密钥、base64 编码、非标准格式 token 抓不到。
2. **`edge-profile/` 只做了整体移出**，没有逐文件检查内容——它本就不该进仓库，检查它反而是另一种风险。
3. **`--no-verification` 意味着"疑似"不等于"有效"**。CI 报出来后仍需人工判断是真泄露还是测试占位符。
4. **git 历史尚未扫描**：仓库首次 commit 后，必须补跑一次 `trufflehog git file://...`，
   因为历史里的删除不生效。

---

## 6. 怎么复跑

### 本地（Windows）

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\scan_secrets.ps1                       # 两段扫描，0 命中才退出 0
.\scan_secrets.ps1 -SkipRegex            # 只跑 TruffleHog
.\scan_secrets.ps1 -Path .\brain         # 只扫某个子目录
```

首次运行会从 GitHub Release 下载约 75 MB 的 v3 二进制并**校验 SHA256**，之后复用缓存
（`%LOCALAPPDATA%\dsh-tools\trufflehog-<version>\`）。

**维护者须知（两个 Windows 坑）**：

1. `scan_secrets.ps1` 必须保存为 **UTF-8 with BOM**。Windows PowerShell 5.1 读无 BOM 的
   UTF-8 文件时会按 ANSI 解码，中文变成乱码字符，整份脚本直接语法错误。
2. 读文件必须写 `@(Get-Content ...)`。单行文件的 `Get-Content` 返回**标量字符串**，
   `$lines[$i]` 会取到第一个字符——扫描器会安静地跳过所有单行文件，看起来"0 命中"。
   这个 bug 在本次审查中真实出现过，见下方"已知坑"。

### CI

`.github/workflows/secrets.yml` 在 `push` 和 `pull_request` 时自动跑：

- 第 1 段：官方 `trufflesecurity/trufflehog` action，参数 `--no-verification --fail`
  → 扫到任何结果就以 183 退出，**job 失败，阻止合并**；
- 第 2 段：`tools/scan_custom.py`（复用 `tools/secretsignore.py`）检查自定义格式与本地路径，命中即 `exit 1`；白名单来自 `.secretsignore`。

仓库默认分支上勾选 **Require status checks to pass**，把 `secret scan` 设成必需检查，合并才真正被拦住。

---

## 7. 已登记的假值

以下字符串会被扫描器命中，但**已确认是刻意保留的**，不要"顺手清理"：

| 位置 | 内容 | 用途 |
|---|---|---|
| `demo_real_world/vulnerable_app.py` | 一眼假的硬编码密钥 | 代码审计演示的靶子，删了 demo 就没漏洞可审 |
| `brain/tests/test_llm.py`、`test_meta_store.py` | `sk-not-a-real-key` | 测试用的假 key 常量 |
| `brain/tests/test_lab_distill.py` | `198.51.100.7` | RFC 5737 保留地址，测试用 |

### 单一来源：`.secretsignore`

白名单**只在仓库根目录的 `.secretsignore` 里维护一份**，两段扫描都读它：

| 谁 | 解析实现 | 位置 |
|---|---|---|
| 本地 `scan_secrets.ps1` | `tools/secretsignore.ps1`（dot-source） | 先找 `<扫描目录>/.secretsignore`，找不到退回脚本同目录 |
| CI `tools/scan_custom.py` | `tools/secretsignore.py` | 仓库根的 `.secretsignore` |

两份实现语义必须完全一致，由 `tests/test_secretsignore_contract.py` 逐条比对（见下）。

格式（文件头也写了）：

- 每行一条，空行与 `#` 注释忽略；
- 默认按**字面子串**匹配（比正则安全，不会被 `.` `*` 之类的元字符坑）；
- 需要正则时以 `re:` 开头，例如 `re:INTERNAL_[A-Z]+_TESTKEY`；
- 命中白名单的**整行**会被跳过。

**以后新增测试假值，只改 `.secretsignore` 一处**，然后在上面 §7 的表格里补一行说明用途。
不要在 `secrets.yml` 或 `scan_secrets.ps1` 里再写第二份白名单——
曾经就是三处各写一份，改漏一处会导致「CI 通过、本地脚本却一直红」，
而更糟的结局是有人为了消红把白名单整个删掉。

只登记**确认无害**的假值；真实密钥一律修复，不要往白名单里塞。

### 契约测试

两份实现（Python / PowerShell）由 `tests/test_secretsignore_contract.py` 逐条比对，
测试会真的启动 PowerShell 跑同一批输入，再和 Python 的结论对齐：

| 用例 | 期望 |
|---|---|
| 字面量精确匹配 | **放行** |
| 前缀被截断（少最后一位） | **拦截** |
| 带后缀（如 `…-v2`） | 放行（子串语义，见下） |
| 全大写变体 | **拦截**（区分大小写） |
| 只出现在 `.secretsignore` 注释里的值 | **拦截** |
| `re:` 正则命中 / 不命中 | 放行 / 拦截 |
| `.secretsignore` 带 BOM | 第一条规则仍然生效 |

```bash
python -m unittest discover -s tests -t .     # 6 个用例
```

**语义说明（重要）**：匹配是**行内子串**且**区分大小写**。

- 登记 `sk-not-a-real-key` 会同时放行 `sk-not-a-real-key-v2` 这类带后缀的串；
- 需要严格边界时用 `re:` 形式，例如 `re:sk-not-a-real-key\b`。

这是刻意的取舍：如果按整行精确匹配，代码里 `K = "…"` 这样的行永远对不上白名单，等于失效。

> 写测试时踩过一个坑：夹具里必须同时出现「完整串」和「截断串」，
> 而截断串本身长得像密钥，于是扫描器把**测试文件**当成了泄露。
> 解决办法是在运行时把截断串拼出来（`ALLOWED[:-1]`），源码里不出现该字面量。
> 这也是 §3.4 的延伸：**扫描器不认识"这只是测试夹具"**。



