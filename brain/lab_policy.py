# -*- coding: utf-8 -*-
"""靶场 episode 动作统计 → EVOC action_priors 回灌。

运行：
    python -m brain.lab_policy --db brain_knowledge_v2.db --apply
"""
from __future__ import annotations

import argparse
import json

from .policy_store import PolicyStore
from .store import Store

LAB_TO_EVOC = {
    "passive": "retrieve", "recon": "retrieve", "fingerprint": "retrieve",
    "hypothesis": "reason", "reason": "reason",
    "active": "tool", "probe": "tool", "scan": "tool",
    "verify": "verify", "exploit": "verify",
}
PRIOR_MAX = 0.20


def collect(store: Store) -> dict:
    stats: dict[str, dict] = {}
    for ep in store.lab_episodes():
        try:
            actions = json.loads(ep.get("actions") or "[]")
        except Exception:
            continue
        for a in actions:
            name = a.get("action", "")
            if not name:
                continue
            s = stats.setdefault(name, {"count": 0, "success": 0,
                                        "info_gain": 0.0, "cost": 0.0})
            s["count"] += 1
            s["success"] += 1 if a.get("success") else 0
            s["info_gain"] += float(a.get("info_gain") or 0.0)
            s["cost"] += float(a.get("cost") or 0.0)
    for s in stats.values():
        s["success_rate"] = s["success"] / max(s["count"], 1)
        s["efficiency"] = s["info_gain"] / max(s["cost"], 1e-6)
    return stats


def compute_priors(stats: dict) -> dict[str, float]:
    acc: dict[str, dict] = {}
    for name, s in stats.items():
        kind = LAB_TO_EVOC.get(name)
        if not kind:
            continue
        a = acc.setdefault(kind, {"n": 0, "eff": 0.0, "succ": 0.0})
        a["n"] += s["count"]
        a["eff"] += s["efficiency"] * s["count"]
        a["succ"] += s["success_rate"] * s["count"]
    if not acc:
        return {}
    max_eff = max(a["eff"] / max(a["n"], 1) for a in acc.values())
    priors = {}
    for kind, a in acc.items():
        eff = (a["eff"] / max(a["n"], 1)) / max(max_eff, 1e-6)
        succ = a["succ"] / max(a["n"], 1)
        priors[kind] = round(min(PRIOR_MAX, PRIOR_MAX * eff * succ), 4)
    return priors


def save_priors(store: Store, priors: dict,
                status: str = "candidate",
                reason: str = "lab_policy") -> int:
    return PolicyStore(store).put("evoc_priors", priors, status, reason)


def promote_priors(store: Store, version: int | None = None) -> bool:
    ps = PolicyStore(store)
    if version is None:
        row = ps.latest_candidate("evoc_priors")
        if row is None:
            return False
        version = row["version"]
    return ps.promote("evoc_priors", version)


def load_priors(store: Store) -> dict:
    return (PolicyStore(store).active("evoc_priors")
            or store.get_policy("evoc_priors") or {})


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="brain_knowledge_v2.db")
    p.add_argument("--apply", action="store_true",
                   help="写入候选版本（不直接上线）")
    p.add_argument("--promote", action="store_true",
                   help="把最新候选提升为 active")
    p.add_argument("--json", action="store_true")
    args = p.parse_args()

    store = Store(args.db)
    stats = collect(store)
    priors = compute_priors(stats)

    print("动作统计：")
    for name, s in sorted(stats.items()):
        print("  %-12s n=%d succ=%.2f gain=%.2f cost=%.2f eff=%.3f" % (
            name, s["count"], s["success_rate"], s["info_gain"],
            s["cost"], s["efficiency"]))
    print("EVOC 先验：", json.dumps(priors, ensure_ascii=False))
    if args.json:
        print(json.dumps({"stats": stats, "priors": priors},
                         ensure_ascii=False, indent=2))
    version = None
    if args.apply:
        version = save_priors(store, priors)
        print("已写入候选版本 v%d（未上线）" % version)
    if args.promote:
        ok = promote_priors(store, version)
        print("已上线" if ok else "没有可提升的候选版本")
    store.close()


if __name__ == "__main__":
    main()
