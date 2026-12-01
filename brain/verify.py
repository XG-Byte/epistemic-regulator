# -*- coding: utf-8 -*-
"""过期知识的重验证：外部查证 → 旧版本废弃 → 新版本入库。

分两层，职责不混：

* `MockExternalVerifier` 只负责「去源头问现在是什么」（可能很慢、要花钱）；
* `KnowledgeRefresher` 负责「问完怎么落库」：把旧条目标记失效、
  追加新版本、返回带新版本号的引用。

EVOC 的 `tool` 动作调用的是 `KnowledgeRefresher`（它满足 contracts.Verifier），
所以引擎不需要知道 KnowledgeStore 的存在。
"""
from __future__ import annotations

import time

from .contracts import VerificationResult, Verifier
from .trust import TrustPolicy
from .dualstore import KnowledgeStore
from .versions import compare_versions


def parse_ref(ref: str) -> tuple[str, str, int] | None:
    """`sop/a.md#chunk_02/3` → ("sop/a.md", "chunk_02", 3)"""
    if not ref or "#" not in ref:
        return None
    doc_id, _, anchor = ref.partition("#")
    claim = 1
    if "/" in anchor:
        anchor, _, tail = anchor.partition("/")
        try:
            claim = max(1, int(tail))
        except ValueError:
            claim = 1
    if not doc_id.strip() or not anchor.strip():
        return None
    return doc_id, anchor, claim


def format_ref(doc_id: str, section: str, claim_index: int = 1) -> str:
    base = "%s#%s" % (doc_id, section)
    return base if claim_index <= 1 else "%s/%d" % (base, claim_index)


class MockExternalVerifier:
    """模拟去外部 SOP 库 / 文档 API 查最新版本。

    table: expired_ref -> 最新正文；没配就回一句默认的更新文案。
    delay: 模拟网络延迟（测试里传 0，演示里用默认的 1 秒）。
    """

    def __init__(self, table: dict | None = None, *, cost: float = 0.05,
                 delay: float = 1.0, stamp: str | None = None):
        self.table = dict(table or {})
        self.cost = float(cost)
        self.delay = float(delay)
        self.stamp = stamp or time.strftime("%Y-%m-%d")

    def verify(self, need: str, expired_ref: str) -> VerificationResult:
        if self.delay > 0:
            time.sleep(self.delay)
        content = self.table.get(expired_ref)
        if content is None:
            content = "（外部源 %s）%s 的最新说明：以现行版本为准" % (
                self.stamp, need)
        return VerificationResult(
            is_updated=True, new_content=content,
            new_ref="%s@%s" % (expired_ref, self.stamp),
            cost=self.cost, source="mock-external",
            note="mock 外部验证器")


class KnowledgeRefresher:
    """把外部验证结果写回知识库：旧版本失效 + 新版本入库。

    写入前先做**版本裁决**：外部源声明的版本必须严格高于库内版本，
    否则拒绝 —— 这是防回滚的唯一屏障。只看文件 mtime 的话，
    谁改了一下旧文件，知识库就会被静默退回旧版。
    """

    def __init__(self, external: Verifier, knowledge: KnowledgeStore,
                 policy: TrustPolicy | None = None, ledger=None):
        self.external = external
        self.knowledge = knowledge
        self.policy = policy            # 来源信任门；None = 不启用（旧行为）
        self.ledger = ledger            # 后果账本：知识被替代时，标记依赖它的答案
        self.last_verdict = ""          # accept / refuse / none
        self.last_reason = ""

    @staticmethod
    def _verdict(current, incoming: VerificationResult) -> tuple[str, str]:
        cur = getattr(current, "doc_version", "") if current else ""
        new = str(getattr(incoming, "version", "") or "")
        if not new:
            if cur:
                return "refuse", ("外部源未声明版本，无法证明高于库内 %s，"
                                  "拒绝覆盖" % cur)
            return "accept", "双方都无版本号，按来源可信度接受"
        c = compare_versions(new, cur)
        if c > 0:
            return "accept", ""
        if c == 0:
            return "refuse", "外部源版本 %s 与库内一致，无需改写" % new
        return "refuse", ("外部源版本 %s 低于库内 %s，拒绝回滚"
                          % (new, cur))

    def verify(self, need: str, expired_ref: str) -> VerificationResult:
        parsed = parse_ref(expired_ref)
        result = self.external.verify(need, expired_ref)
        if not result.is_updated:
            self.last_verdict = "none"
            return result
        if parsed is None:
            # 引用都解析不出来，只能把外部内容退回去，不入库
            self.last_verdict = "none"
            result.note = "引用无法解析，未入库"
            return result
        doc_id, section, claim = parsed
        # 先验身份与完整性，再谈版本 —— 版本号是对方自己说了算的
        if self.policy is not None and self.policy.enabled:
            ok, why = self.policy.check(result)
            if not ok:
                self.last_verdict = "refuse"
                self.last_reason = why
                return VerificationResult(
                    is_updated=False, new_content=result.new_content,
                    new_ref=result.new_ref, cost=result.cost,
                    source=result.source, note=why, version=result.version)
        current = self.knowledge.get(doc_id, section, claim)
        verdict, why = self._verdict(current, result)
        self.last_verdict = verdict
        self.last_reason = why
        if verdict == "refuse":
            return VerificationResult(
                is_updated=False, new_content=result.new_content,
                new_ref=result.new_ref, cost=result.cost,
                source=result.source, note=why, version=result.version)
        try:
            new_version = self.knowledge.refresh(
                doc_id, section, result.new_content, claim_index=claim,
                doc_version=result.version)
        except KeyError:
            self.last_verdict = "none"
            result.is_updated = False
            result.note = "知识库里找不到原条目，未入库"
            return result
        # 后果传播：这条锚点被改写了 -> 依赖它的历史答案标为 stale
        anchor_ref = format_ref(doc_id, section, claim)
        if self.ledger is not None:
            self.ledger.invalidate([anchor_ref])
        return VerificationResult(
            is_updated=True, new_content=result.new_content,
            new_ref="%s@%s" % (format_ref(doc_id, section, claim), new_version),
            cost=result.cost, source=result.source, version=result.version,
            note="旧版本已废弃，新版本 %s 已入库" % new_version)


