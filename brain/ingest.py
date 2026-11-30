# -*- coding: utf-8 -*-
"""知识摄取：文本 → 原子 claim → **知识库**（doc_id 强制 + 段落锚点）。

改造要点（2026-11-30）：

* `doc_id` 是必填参数，空串直接抛 `ProvenanceError`，一条都不入库 ——
  知识库的溯源契约不允许「先入库再补出处」；
* 段落锚点 = `doc_id#chunk_NN`；同一段抽出多条原子知识时用 `claim_index`
  区分（`doc_id#chunk_02/3`），既保留段落粒度，又不会互相覆盖；
* 落库目标从旧的单库 `Store` 换成物理隔离的 `KnowledgeStore`；
* 环境类 claim（只对当前用户/现场成立）仍然只进 `raw_events`，不进知识库；
* 被元认知门挡下的 claim 进 `raw_events` 留痕，不再伪装成 fact/rule。
"""
from __future__ import annotations

import json

from .contracts import KnowledgeItem
from .dualstore import (DuplicateDocument, KnowledgeDoc, KnowledgeStore,
                        ProvenanceError)
from .metacognition import MetaCognition
from .store import Store

INGEST_PROMPT = """从下面文本抽取原子知识，每条只表达一个事实/规则/流程/案例。
要求：
- 必须带原文摘录 quote，不能编造；
- kind 取 fact / rule / procedure / example / concept / entity；
- scope 取 universal / rule / environment；environment 只对当前用户/现场成立，
  不能进知识库；
- confidence 0-1，按来源可靠度估；
- 只输出 JSON 数组，每项：{{"text","kind","quote","confidence","scope"}}。

来源：{source}
文本：
{text}"""


def chunk_section(chunk_index: int) -> str:
    """段落锚点：chunk_01 起，两位数便于排序与肉眼比对。"""
    return "chunk_%02d" % max(1, int(chunk_index))


class Ingestor:
    def __init__(self, store: Store, llm, meta: MetaCognition | None = None,
                 knowledge: KnowledgeStore | None = None):
        self.store = store          # 运行账本：只写 raw_events / logs
        self.llm = llm
        self.meta = meta if meta is not None else MetaCognition(store)
        # 注意：KnowledgeStore 有 __len__，空库是 falsy，不能用 `or` 兜底
        self.knowledge = (knowledge if knowledge is not None
                          else KnowledgeStore())
        self.last_dropped = 0
        self.last_blocked = 0
        self.last_environment = 0
        self.last_duplicate = 0
        self.last_doc_id = ""
        self.last_anchors: list[str] = []

    # --- 内部 ---

    def _log(self, text: str, reason: str) -> None:
        self.store.log("meta.reject",
                       {"text": text, "reason": reason,
                        "doc_id": self.last_doc_id}, level="warning")
        print("[meta] 拦截：%s | %s" % (reason, text[:50]))

    def _audit(self, kind: str, text: str, payload: dict) -> None:
        self.store.add_raw_event(kind, self.last_doc_id, text,
                                 source=self.last_doc_id, meta=payload)

    # --- 主流程 ---

    def ingest(self, doc_id: str, text: str, *,
               chunk_index: int = 1, version: str = "v1",
               authority: int = 3,
               max_claims: int = 20) -> list[KnowledgeItem]:
        """把一段文本抽成原子知识并写入知识库。

        doc_id    : 必填。文件路径 / URL / 文档编号，缺了就抛 ProvenanceError
        chunk_index: 该段在文档里的序号（从 1 开始），决定段落锚点
        """
        doc_id = str(doc_id or "").strip()
        if not doc_id:
            raise ProvenanceError(
                "doc_id 不能为空：知识库要求每条知识都能回引到原始文档"
                "（文件路径 / URL / 文档编号均可）")
        self.last_doc_id = doc_id
        self.last_dropped = 0
        self.last_blocked = 0
        self.last_environment = 0
        self.last_duplicate = 0
        self.last_anchors = []

        section = chunk_section(chunk_index)
        raw = self.llm.complete(INGEST_PROMPT.format(
            source=doc_id, text=text[:6000]))
        start, end = raw.find("["), raw.rfind("]")
        if start < 0 or end < 0:
            return []
        try:
            data = json.loads(raw[start:end + 1])
        except Exception:
            return []

        out: list[KnowledgeItem] = []
        for d in data:
            if len(out) >= max_claims or not isinstance(d, dict):
                break
            quote = str(d.get("quote", "")).strip()
            text_ = str(d.get("text", "")).strip()
            kind = str(d.get("kind", "fact"))
            scope = str(d.get("scope", "universal")).lower()
            if scope not in ("environment", "rule", "universal"):
                scope = "universal"
            conf = float(d.get("confidence", 0.5))

            item = {"text": text_, "source": doc_id, "quote": quote,
                    "kind": kind}
            ok, reason = self.meta.check_approval(item)
            if not ok:
                self._log(text_, reason)
                if reason == "缺少来源/原文":
                    self.last_dropped += 1
                    continue
                self._audit("claim_rejected", text_,
                            {"quote": quote, "kind": kind, "scope": scope,
                             "reason": reason})
                self.last_blocked += 1
                continue
            if not text_:
                continue

            # 现场事实不是知识：只留痕，不进库
            if scope == "environment":
                self.store.add_raw_event(
                    "claim", doc_id, text_, source=doc_id,
                    meta={"quote": quote, "scope": scope, "kind": kind})
                self.last_environment += 1
                continue

            n = len(out) + 1
            doc = KnowledgeDoc(
                doc_id=doc_id, section=section, text=text_,
                version=version, authority=authority, claim_index=n)
            try:
                self.knowledge.ingest(doc)
            except DuplicateDocument:
                self.last_duplicate += 1
                continue
            self.last_anchors.append(doc.ref)
            out.append(KnowledgeItem(text_, kind, doc_id, quote, conf,
                                     "approved", doc_id=doc_id,
                                     anchor=doc.ref))
        return out
