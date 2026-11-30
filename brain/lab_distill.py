# -*- coding: utf-8 -*-
"""靶场 episode → 可迁移知识 draft。

运行：
    python -m brain.lab_distill --db brain_knowledge_v2.db --episode <id>
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter

from .contracts import KnowledgeItem
from .llm import DeepSeekLLM
from .metacognition import MetaCognition
from .store import Store

SAFE_KINDS = {"technique", "vuln_class", "root_cause", "precondition",
              "detection_signal", "verification", "remediation",
              "false_positive", "rule"}

PROMPT = """你在做安全靶场复盘。只抽“换个目标仍成立”的方法论，禁止：
- flag、IP、域名、账号、口令；
- 一次性 payload、靶机路径、只对本题成立的细节。
每条给：
{{"text","kind","quote","confidence"}}
kind ∈ technique|vuln_class|root_cause|precondition|detection_signal|verification|remediation|false_positive
quote 必须逐字来自 episode 文本。

episode：
{episode}"""


def episode_blob(episode: dict) -> str:
    return json.dumps({
        "lab": episode.get("lab"),
        "task": episode.get("task"),
        "actions": episode.get("actions"),
        "outcome": episode.get("outcome"),
        "success": episode.get("success"),
        "meta": episode.get("meta"),
    }, ensure_ascii=False)


def is_unsafe(text: str, target: str) -> bool:
    if target and target in text:
        return True
    if re.search(r"flag\{|HTB\{|CTF\{", text, re.I):
        return True
    if re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text):
        return True
    return False


class LabDistiller:
    def __init__(self, store: Store, llm,
                 meta: MetaCognition | None = None, dry_run: bool = False):
        self.store = store
        self.llm = llm
        self.meta = meta or MetaCognition(store)
        self.dry_run = dry_run
        self.last_stats: dict = {}

    def distill(self, episode_id: str,
                max_claims: int = 8) -> list[KnowledgeItem]:
        episode = self.store.get_lab_episode(episode_id)
        if episode is None:
            return []
        blob = episode_blob(episode)
        target = (episode.get("target") or "").strip()
        raw = self.llm.complete(PROMPT.format(episode=blob[:6000]))
        start, end = raw.find("["), raw.rfind("]")
        if start < 0 or end < 0:
            return []
        try:
            data = json.loads(raw[start:end + 1])
        except Exception:
            return []

        stats = Counter()
        out: list[KnowledgeItem] = []
        for d in data:
            if len(out) >= max_claims or not isinstance(d, dict):
                break
            text = str(d.get("text", "")).strip()
            quote = str(d.get("quote", "")).strip()
            kind = str(d.get("kind", "technique"))
            if kind not in SAFE_KINDS:
                kind = "technique"
            if not quote:
                stats["no_quote"] += 1
                continue
            if quote not in blob:
                stats["quote_not_found"] += 1
                continue
            if not text:
                stats["empty"] += 1
                continue
            if is_unsafe(text, target) or is_unsafe(quote, target):
                stats["unsafe"] += 1
                continue
            item = {"text": text, "source": "lab:" + episode_id,
                    "quote": quote, "kind": kind}
            ok, reason = self.meta.check_approval(item)
            if not ok:
                stats["blocked"] += 1
                continue
            meta = {"quote": quote, "kind": kind, "status": "draft",
                    "episode_id": episode_id, "transferable": True}
            if not self.dry_run:
                self.store.add_fact(text, source="lab:" + episode_id,
                                    confidence=float(d.get("confidence", 0.6)),
                                    meta=meta)
            out.append(KnowledgeItem(
                text=text, kind=kind, source="lab:" + episode_id,
                quote=quote, confidence=float(d.get("confidence", 0.6)),
                status="draft"))
        stats["kept"] = len(out)
        self.last_stats = dict(stats)
        return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="brain_knowledge_v2.db")
    p.add_argument("--episode", default=None)
    p.add_argument("--all", action="store_true")
    p.add_argument("--max-claims", type=int, default=8)
    p.add_argument("--dry-run", action="store_true")
    args = p.parse_args()

    store = Store(args.db)
    meta = MetaCognition(store)
    distiller = LabDistiller(store, DeepSeekLLM(meta=meta), meta=meta,
                             dry_run=args.dry_run)
    if args.episode:
        ids = [args.episode]
    elif args.all:
        ids = [e["id"] for e in store.lab_episodes()]
    else:
        print("请指定 --episode <id> 或 --all")
        store.close()
        return

    for eid in ids:
        claims = distiller.distill(eid, args.max_claims)
        print("%s -> %d claims  %s" % (eid, len(claims), distiller.last_stats))
        for c in claims:
            print("  [%s] %s" % (c.kind, c.text[:80]))
    store.close()


if __name__ == "__main__":
    main()
