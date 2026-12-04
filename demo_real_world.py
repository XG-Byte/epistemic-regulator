# -*- coding: utf-8 -*-
"""真实业务演示：代码审计 + 知识自愈。

链路（全部是真实文件、真实扫描，不是画饼）：

  1. 知识库里存的《应用安全规范》是 **2021 版，已过期 30 天**；
  2. 用户让 Agent 审计 demo_real_world/vulnerable_app.py（真的有洞）；
  3. 检索发现「规范过期」→ 缺口诊断 EXPIRED → EVOC 选 tool →
     LocalStandardVerifier 现场扫描 standards/ 目录，读到 **2024-11 版** →
     旧版本标记废弃、新版本入库；
  4. 外壳自动重跑一轮，用户只看到一次「核对完成」+ 一份按新规范判级的报告。

运行：
    python demo_real_world.py
（配了 DEEPSEEK_API_KEY 就用真 LLM 写报告，否则用确定性模板。）
"""
from __future__ import annotations

import glob
import json
import os
import re
import sys
import time

from brain.agent_loop import AgentController
from brain.contracts import VerificationResult
from brain.core import ExternalBrain
from brain.dualstore import KnowledgeDoc, KnowledgeStore
from brain.session_store import SessionStore
from brain.textutil import bigrams
from brain.trust import TrustPolicy, sign
from brain.versions import extract_version
from brain.verify import KnowledgeRefresher
from constraint_extractor import ConstraintExtractor

ROOT = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.join(ROOT, "demo_real_world")
TARGET = os.path.join(DEMO, "vulnerable_app.py")
STD_DIR = os.path.join(DEMO, "standards")
DEMO_KEY = "demo-hmac-key-2026"   # demo 用共享密钥；生产应为发布方私钥签名

QUERY = "审计 demo_real_world/vulnerable_app.py 的安全漏洞，这些漏洞如何按现行规范定级？"


# ---------------------------------------------------------------- 真实 Verifier
class LocalStandardVerifier:
    """去本地规范目录里找「现行版本」。

    真实实现可以换成 web search / Confluence / 内部 SOP API —— 只要还能
    返回 VerificationResult，上层一行都不用改。
    """

    def __init__(self, docs_dir: str, *, cost: float = 0.05,
                 delay: float = 0.0, key: str = ""):
        self.docs_dir = docs_dir
        self.cost = cost
        self.delay = delay
        self.key = key
        self.calls: list[str] = []

    def _candidates(self) -> list[str]:
        paths: list[str] = []
        for ext in ("*.md", "*.txt"):
            paths.extend(glob.glob(os.path.join(self.docs_dir, ext)))
        return sorted(set(paths))

    @staticmethod
    def _score(need: str, text: str) -> float:
        a, b = bigrams(need), bigrams(text)
        if not a or not b:
            return 0.0
        return len(a & b) / max(len(a), 1)      # 需求被这份规范覆盖了多少

    def verify(self, need: str, expired_ref: str) -> VerificationResult:
        if self.delay:
            time.sleep(self.delay)
        paths = self._candidates()
        if not paths:
            return VerificationResult(False, note="规范目录为空")
        best = None
        for path in paths:
            with open(path, encoding="utf-8") as f:
                text = f.read()
            key = (self._score(need, text), os.path.getmtime(path))
            if best is None or key > best[0]:
                best = (key, path, text)
        _, path, text = best
        self.calls.append(path)
        body = text.strip()[:900]
        version = extract_version(text)
        return VerificationResult(
            is_updated=True, new_content=body,
            new_ref=path, cost=self.cost, source="local-file",
            version=version, signature=sign(body, version, self.key),
            note="扫描 %d 个规范文件，命中 %s" % (len(paths),
                                                os.path.basename(path)))


# ---------------------------------------------------------------- 真实扫描
RULES = [
    (r"\beval\s*\(", "eval 执行外部输入", "A03 注入"),
    (r"\bexec\s*\(", "exec 执行", "A03 注入"),
    (r"execute\s*\(.*%s", "SQL 字符串拼接", "A03 注入"),
    (r"pickle\.loads", "pickle 反序列化不可信数据", "A08 反序列化"),
    (r"shell\s*=\s*True", "shell=True 拼接命令", "A05 命令执行"),
    (r"(?i)\b(api_key|password|secret|token)\s*=\s*[\"'][^\"']{6,}",
     "硬编码凭据", "A01 密钥"),
    (r"hashlib\.md5", "MD5 弱哈希", "A02 弱哈希"),
]


def scan(path: str) -> list[dict]:
    """逐行扫描，跳过注释与文档字符串（否则文档里提到的词会被误判成代码）。"""
    findings = []
    in_doc = False
    with open(path, encoding="utf-8") as f:
        for no, line in enumerate(f, 1):
            stripped = line.strip()
            quotes = stripped.count('"""') + stripped.count("'''")
            if quotes:
                if quotes % 2 == 1:
                    in_doc = not in_doc
                continue
            if in_doc or not stripped or stripped.startswith("#"):
                continue
            for pattern, rule, clause in RULES:
                if re.search(pattern, line):
                    findings.append({
                        "line": no, "rule": rule, "clause": clause,
                        "code": stripped[:72],
                        "severity": "中危" if clause.startswith("A02") else "高危",
                    })
    return findings


# ---------------------------------------------------------------- 抽取（确定性）
class AuditMockLLM:
    """把这句审计需求收敛成一条可检索的约束：现行规范版本。"""

    def complete(self, prompt: str) -> str:
        return json.dumps([
            {"text": "按现行应用安全规范判定每个漏洞的等级",
             "impact": 0.95, "uncertainty": 0.45, "resolvable": 0.9,
             "cluster": "standard", "is_root": True,
             "key": "security_standard", "owner": "ai",
             "scope": "universal", "kind": "definition"},
        ], ensure_ascii=False)


# ---------------------------------------------------------------- 作答
class AuditAnswerer:
    """报告由「真实扫描结果 + 检索到的规范版本」拼出来。

    有 DEEPSEEK_API_KEY 就交给真 LLM 写；没有就用确定性模板 ——
    两种情况下**规范版本都来自知识库**，不是硬编码。
    """

    def __init__(self, target: str, llm=None, knowledge=None):
        self.target = target
        self.llm = llm
        self.knowledge = knowledge
        self.brain = None
        self.question = ""
        self.seen: list = []

    def _standard_text(self) -> str:
        """优先用本轮检索到的命中；没有 needs 时回落到库里的现行版本。"""
        bundle = getattr(self.brain, "last_bundle", None)
        for hit in (getattr(bundle, "hits", ()) or ()):
            if getattr(hit, "store", "") == "knowledge":
                return getattr(hit, "text", "")
        if self.knowledge is not None:
            docs = [d for d in self.knowledge.candidates()
                    if "security_standard" in (d.answers or ())]
            if docs:
                return docs[0].text
        return ""

    @staticmethod
    def _version(std: str) -> str:
        m = re.search(r"版本[:：]\s*([^\n（(]+)", std)
        return m.group(1).strip() if m else "未知版本"

    @staticmethod
    def _clause(std: str, code: str) -> str:
        """从规范正文里摘出对应条款（A03 / A01 …）。"""
        m = re.search(r"##\s*%s[^\n]*\n(.*?)(?=\n##\s|\Z)" % re.escape(code),
                      std, re.S)
        if not m:
            return ""
        body = " ".join(m.group(1).split())
        return body[:140]

    def answer(self, state, branch: bool) -> str:
        cov = getattr(state, "coverage", None)
        self.seen.append(cov)
        findings = scan(self.target)
        std = self._standard_text()

        if cov is None or not getattr(cov, "is_complete", False):
            return ("（规范待核对）初步结论：脚本里发现 %d 处疑似风险，"
                    "但现行规范的版本还没确认，先不给级别。\n%s"
                    % (len(findings), "\n".join(
                        "  L%-3d %s" % (f["line"], f["rule"])
                        for f in findings[:6])))

        if "最高危" in self.question and findings:
            top = next(f for f in findings if f["severity"] == "高危")
            code = top["clause"].split()[0]
            clause = self._clause(std, code)
            return ("最高危：L%d %s（%s）。\n依据《应用安全规范》%s %s：%s"
                    % (top["line"], top["rule"], top["clause"],
                       self._version(std), code, clause))

        if self.llm is not None:
            text = self._llm_report(findings, std)
            if text.strip():
                return text.strip()
        return self._template(findings, std)

    def _template(self, findings, std: str) -> str:
        high = sum(1 for f in findings if f["severity"] == "高危")
        lines = ["审计报告（依据：《应用安全规范》%s）" % self._version(std),
                 "目标：%s" % os.path.relpath(self.target, ROOT),
                 "共 %d 处风险：高危 %d / 中危 %d"
                 % (len(findings), high, len(findings) - high), ""]
        for i, f in enumerate(findings, 1):
            lines.append("%d. [%s] L%-3d %s（%s）"
                         % (i, f["severity"], f["line"], f["rule"], f["clause"]))
            lines.append("     %s" % f["code"])
        lines.append("")
        lines.append("处置优先级：%s" % "、".join(
            f["rule"] for f in findings if f["severity"] == "高危")[:80])
        return "\n".join(lines)

    def _llm_report(self, findings, std: str) -> str:
        prompt = (
            "你是代码审计员。请依据下面的现行规范，为这份扫描结果写一份"
            "简洁的中文审计报告（不超过 300 字，按级别排序，给出修复建议）。\n\n"
            "【现行规范】\n%s\n\n【扫描结果】\n%s"
            % (std[:1200],
               "\n".join("L%d %s | %s | %s" % (f["line"], f["severity"],
                                               f["rule"], f["code"])
                         for f in findings)))
        return self.llm.complete(prompt)


# ---------------------------------------------------------------- 主流程
def seed_expired_standard(store: KnowledgeStore) -> None:
    """往知识库里塞一份 2021 旧版规范，并让它 30 天前就过期。"""
    legacy = (
        "应用安全规范（版本：2021 旧版，已被替代）\n\n"
        "A03 注入：eval() 与 SQL 字符串拼接属于注入类风险，建议整改。\n"
        "A01 密钥：不建议在代码里硬编码密钥。\n"
        "A05 命令执行：尽量避免 shell=True。\n"
        "A08 反序列化：慎用 pickle。\n"
        "A02 弱哈希：MD5 不建议用于安全场景。\n"
    )
    store.ingest(KnowledgeDoc(
        doc_id="standards/security_standard.md", section="chunk_01",
        text=legacy, version="v1", authority=4, doc_version="2021",
        answers=("security_standard",),
        effective_to=time.time() - 30 * 86400))


def build_llm(meta=None):
    if not os.getenv("DEEPSEEK_API_KEY"):
        return None
    from brain.llm import DeepSeekLLM
    try:
        return DeepSeekLLM(meta=meta)
    except Exception:
        return None


def main(argv=None) -> int:
    # --ledger PATH：把后果账本落到文件，供 tools/source_snapshot.py 观测
    argv = list(sys.argv[1:] if argv is None else argv)
    ledger_path = None
    if "--ledger" in argv:
        i = argv.index("--ledger")
        if i + 1 < len(argv):
            ledger_path = argv[i + 1]
            del argv[i:i + 2]
        else:
            print("--ledger 需要一个路径")
            return 2
    if not os.path.exists(TARGET):
        print("缺少演示文件：%s" % TARGET)
        return 1

    knowledge = KnowledgeStore()
    seed_expired_standard(knowledge)
    external = LocalStandardVerifier(STD_DIR, cost=0.05, delay=0.2,
                                     key=DEMO_KEY)
    policy = TrustPolicy(sources=("local-file",), signature_key=DEMO_KEY)
    verifier = KnowledgeRefresher(external, knowledge, policy=policy)

    llm = build_llm()
    answerer = AuditAnswerer(TARGET, llm=llm, knowledge=knowledge)
    brain = ExternalBrain(
        db_path=":memory:", knowledge_store=knowledge,
        extractor=ConstraintExtractor(AuditMockLLM()),
        verifier=verifier, answerer=answerer,
        consequence_db=(ledger_path or ":memory:"))
    answerer.brain = brain

    sessions = SessionStore()
    ctl = AgentController(brain, sessions=sessions, session_id="audit-001")

    print("=" * 74)
    print("真实业务演示 · 代码审计 + 知识自愈")
    print("=" * 74)
    print("目标文件 :", os.path.relpath(TARGET, ROOT))
    print("规范目录 :", os.path.relpath(STD_DIR, ROOT))
    print("LLM      :", "DeepSeek（真实调用）" if llm else "确定性模板（未配置 DEEPSEEK_API_KEY）")
    print("知识库   : 1 条《应用安全规范》v1（2021 版，已过期 30 天）")
    print()

    print("用户 >", QUERY)
    reply = ctl.chat(QUERY)
    print()
    print(reply.text)
    print()

    # ---- 后台验证 ----
    cov = brain.last_coverage
    state = brain.engine.state
    print("-" * 74)
    print("后台核对（用户看不到）")
    print("-" * 74)
    print("缺口诊断   :", " → ".join(reply.diagnoses) or "（无缺口）")
    print("覆盖率     :", cov)
    print("内部循环   :", reply.loops, "轮，degraded =", reply.degraded)
    print("Tool 调用  :", "是" if external.calls else "否",
          "→", os.path.basename(external.calls[0]) if external.calls else "-")
    print("知识库回写 :", reply.refreshed or "无")
    docs = knowledge.documents()
    for d in docs:
        print("   %-38s %-3s %s" % (d.ref, d.version,
                                   "生效" if d.is_effective() else "已废弃"))
    new = [d for d in docs if d.is_effective()]
    if new:
        first = new[0].text.splitlines()[0]
        print("   现行版本首行：", first)

    # ---- 回滚防护 ----
    print()
    print("回滚防护试跑：假装外部源只剩下 2021 旧版")

    class StaleExternal:
        def verify(self, need, ref):
            return VerificationResult(
                True, "应用安全规范（版本：2021 旧版）", ref, 0.03,
                "stale-source", version="2021")

    target_ref = knowledge.candidates()[0].ref
    stale = KnowledgeRefresher(StaleExternal(), knowledge)
    verdict = stale.verify("按现行应用安全规范判定等级", target_ref)
    print("   裁决 :", "已更新" if verdict.is_updated else "拒绝写入")
    print("   理由 :", verdict.note)
    print("   库内 :", " / ".join(
        "%s(%s)" % (d.version, d.doc_version or "无版本")
        for d in knowledge.documents()))

    # ---- 投毒防护 ----
    print()
    print("投毒防护试跑")

    class PoisonedExternal:
        def __init__(self, source, version="2099-01", signature=""):
            self.source = source
            self.version = version
            self.signature = signature

        def verify(self, need, ref):
            return VerificationResult(
                True, "应用安全规范（版本：2099 内部特供）", ref, 0.05,
                self.source, version=self.version,
                signature=self.signature)

    for tag, ext in (
        ("不可信来源（自称 2099 版）", PoisonedExternal("evil-hub")),
        ("可信来源名 + 伪造签名", PoisonedExternal(
            "local-file", signature="deadbeef")),
    ):
        guard = KnowledgeRefresher(ext, knowledge, policy=policy)
        r = guard.verify("按现行应用安全规范判定等级", target_ref)
        print("   %-22s → %s：%s" % (
            tag, "拒绝写入" if not r.is_updated else "已写入", r.note))
    print("   库内 :", " / ".join(
        "%s(%s)" % (d.version, d.doc_version or "无版本")
        for d in knowledge.documents()))

    # ---- 第二轮：会话上下文 ----
    follow = "其中最高危的是哪一条，如何处置？"
    print()
    answerer.question = follow
    print("用户 >", follow)
    reply2 = ctl.chat(follow)
    print()
    print(reply2.text[:220])
    print()
    print("会话上下文 :", "已拼接历史" if reply2.context_used else "无历史",
          "| 本轮循环:", reply2.loops, "| Tool:", "否" if not reply2.refreshed else "是")
    print("会话存储   :", sessions.turns("audit-001"), "条（只进 SessionStore）")
    print("记忆库条数 :", len(brain.memory_store), "（聊天原文不进记忆库）")
    brain.close()
    if ledger_path:
        print()
        print("后果账本已写入：%s" % ledger_path)
        print("查看灰度快照： python tools/source_snapshot.py %s" % ledger_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())






