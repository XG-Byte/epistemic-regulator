# -*- coding: utf-8 -*-
"""后果账本：答案依赖了哪些凭据；凭据变了，依赖它的答案要能被翻出来。

为什么需要它
------------
内核原本只有**一个时钟**：知识的有效期。过期了就 `tool` 去源头重验证。

但缺了第二个时钟：**我给出的答案，依赖的是哪一条知识**。当那条知识被取代
（v1 -> v2），那个答案在语义上已经失效，可系统里没有任何地方记得这件事。

这不是"知识过期"，是"结论过期"——前者能靠 `effective_to` 发现，
后者必须靠**依赖边**才能发现。

设计
----
* 只追加：`record()` 只写新行，不改旧行；
* 失效是标记而不是删除：`invalidate()` 把状态从 fresh 改成 stale，行保留；
* 按 `ref`（`doc_id#section`，不含版本）建立依赖 —— 版本一变，锚点不变，
  正好就是"这条锚点被改写过，依赖它的结论要重看"。
"""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass

_SCHEMA = """
CREATE TABLE IF NOT EXISTS answers (
    answer_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    task       TEXT NOT NULL,
    text       TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'fresh',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS deps (
    answer_id  INTEGER NOT NULL,
    ref        TEXT NOT NULL,
    need       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_deps_ref ON deps(ref);
CREATE INDEX IF NOT EXISTS idx_deps_need ON deps(need);
CREATE TABLE IF NOT EXISTS source_events (
    event_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    source     TEXT NOT NULL,
    kind       TEXT NOT NULL,          -- invalidated | confirmed
    ref        TEXT NOT NULL DEFAULT '',
    occurred_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_source_events ON source_events(source);
"""


def _source_of(ref: str) -> str:
    """`doc_id#chunk_01` -> `doc_id`；没有 # 时整串就是来源。"""
    return str(ref or "").split("#", 1)[0].strip()


@dataclass(frozen=True)
class SourceStat:
    source: str
    used: int            # 有多少条答案依赖过它
    invalidated: int     # 其中后来被判定失效的次数
    score: float         # 1 - invalidated/used，越高越可信


@dataclass(frozen=True)
class AnswerRecord:
    answer_id: int
    task: str
    text: str
    refs: tuple[str, ...]
    needs: tuple[str, ...]
    status: str
    created_at: float


# 样本量门槛：低于这个数不介入排序（一两次偶然失效不足以判断一个来源）
MIN_USED = 10


def summarize_reliability(stats, min_used: int = MIN_USED) -> dict:
    """把来源分数汇总成一次快照，供灰度观测用（只读，不改任何行为）。

    返回：sources / mean / stdev / min / usable（used >= min_used 的个数）
          lowest（分数最低的 5 个） / verdict（人读的判语）
    """
    rows = list(stats)
    n = len(rows)
    if n == 0:
        return {"sources": 0, "mean": None, "stdev": None, "min": None,
                "usable": 0, "lowest": [], "verdict": "没有任何来源数据"}
    scores = [float(getattr(r, "score", 0.0)) for r in rows]
    mean = sum(scores) / n
    var = sum((x - mean) ** 2 for x in scores) / n
    usable = sum(1 for r in rows if int(getattr(r, "used", 0)) >= min_used)
    lowest = sorted(rows, key=lambda r: float(getattr(r, "score", 0.0)))[:5]
    if usable == 0:
        verdict = "样本不足（没有来源达到 used>=%d），分数还不可信" % min_used
    elif min(scores) >= 0.99:
        verdict = "全部满分：used 还不够丰富，暂时没有学习信号"
    elif var ** 0.5 < 0.05:
        verdict = "分布集中（stdev<0.05）：差异不显著，先别接排序"
    else:
        verdict = "存在显著差异：可以进下一步（仍需 used 门槛 + 只做同分微调）"
    return {"sources": n, "mean": round(mean, 4),
            "stdev": round(var ** 0.5, 4), "min": round(min(scores), 4),
            "usable": usable,
            "lowest": [{"source": getattr(r, "source", ""),
                        "score": float(getattr(r, "score", 0.0)),
                        "used": int(getattr(r, "used", 0))} for r in lowest],
            "verdict": verdict}


class ConsequenceLedger:
    """答案 → 凭据 的依赖账本。"""

    def __init__(self, path: str = ":memory:"):
        self.path = path
        self._con = sqlite3.connect(path, check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._con.executescript(_SCHEMA)

    # ---- 写 ----

    def record(self, task: str, text: str, refs=(), needs=()) -> int:
        """登记一条答案及其依赖。refs 与 needs 一一对应时按需展开。"""
        refs = [str(r) for r in refs if r is not None and str(r).strip()]
        needs = [str(n) for n in needs]
        cur = self._con.execute(
            "INSERT INTO answers (task, text, status, created_at) VALUES (?,?,?,?)",
            (str(task), str(text), "fresh", time.time()))
        aid = int(cur.lastrowid)
        pair = len(needs) == len(refs) and needs
        for i, ref in enumerate(refs):
            need = needs[i] if pair else ""
            self._con.execute(
                "INSERT INTO deps (answer_id, ref, need) VALUES (?,?,?)",
                (aid, ref, need))
        if needs and not pair:
            # 无法一一对应时，把每个 need 都关联到全部 refs（保守：宁多勿漏）
            for need in needs:
                self._con.execute(
                    "INSERT INTO deps (answer_id, ref, need) VALUES (?,?,?)",
                    (aid, "", need))
        self._con.commit()
        return aid

    def invalidate(self, refs) -> list[int]:
        """这些凭据变了 -> 依赖它们的答案标记 stale。返回被标记的 answer_id。"""
        changed: set[int] = set()
        for ref in refs:
            ref = str(ref or "").strip()
            if not ref:
                continue
            rows = self._con.execute(
                "SELECT DISTINCT answer_id FROM deps WHERE ref=?", (ref,)).fetchall()
            for r in rows:
                changed.add(int(r["answer_id"]))
        for aid in changed:
            self._con.execute(
                "UPDATE answers SET status='stale' WHERE answer_id=? AND status='fresh'",
                (aid,))
        self._con.commit()
        # 来源可靠性：只记「因为这次变更而失效」这个独立事实，不做加权判断
        for ref in sorted({str(r or "").strip() for r in refs} - {""}):
            self.record_source_event(_source_of(ref), "invalidated", ref)
        return sorted(changed)

    def record_source_event(self, source: str, kind: str, ref: str = "") -> None:
        """只追加的来源事件。kind: invalidated | confirmed。"""
        source = str(source or "").strip()
        if not source:
            return
        self._con.execute(
            "INSERT INTO source_events (source, kind, ref, occurred_at)"
            " VALUES (?,?,?,?)",
            (source, str(kind), str(ref or ""), time.time()))
        self._con.commit()

    def source_events(self, source: str | None = None) -> list[dict]:
        if source is None:
            rows = self._con.execute(
                "SELECT * FROM source_events ORDER BY event_id").fetchall()
        else:
            rows = self._con.execute(
                "SELECT * FROM source_events WHERE source=? ORDER BY event_id",
                (str(source),)).fetchall()
        return [dict(r) for r in rows]

    def source_reliability(self) -> list[SourceStat]:
        """来源可靠性 = 1 - 被判失效的答案数 / 依赖它的答案数。

        信号是**独立的**（后来被推翻），不是模型自评；分数是聚合读出来的，
        不落库、也不参与任何阈值 —— 避免静默漂移。
        """
        used: dict[str, set] = {}
        for row in self._con.execute(
                "SELECT DISTINCT answer_id, ref FROM deps WHERE ref<>''"):
            src = _source_of(row["ref"])
            if src:
                used.setdefault(src, set()).add(int(row["answer_id"]))
        bad: dict[str, int] = {}
        for row in self._con.execute(
                "SELECT source, COUNT(*) AS n FROM source_events "
                "WHERE kind='invalidated' GROUP BY source"):
            bad[str(row["source"])] = int(row["n"])
        out = []
        for src in sorted(set(used) | set(bad)):
            u = len(used.get(src, ()))
            b = bad.get(src, 0)
            score = 1.0 if u == 0 else max(0.0, 1.0 - b / float(u))
            out.append(SourceStat(source=src, used=u, invalidated=b,
                                  score=round(score, 4)))
        return out

    # ---- 读 ----

    def dependents(self, ref: str) -> list[int]:
        rows = self._con.execute(
            "SELECT DISTINCT answer_id FROM deps WHERE ref=?", (str(ref),)).fetchall()
        return sorted(int(r["answer_id"]) for r in rows)

    def stale(self, needs=None) -> list[AnswerRecord]:
        """状态为 stale 的答案；给了 needs 就只看与这些 need 有关的。"""
        sql = ("SELECT DISTINCT a.* FROM answers a JOIN deps d ON d.answer_id=a.answer_id "
               "WHERE a.status='stale'")
        params: list = []
        if needs:
            keys = [str(n) for n in needs]
            sql += " AND d.need IN (%s)" % ",".join("?" * len(keys))
            params.extend(keys)
        rows = self._con.execute(sql + " ORDER BY a.answer_id", tuple(params)).fetchall()
        return [self._to_record(r) for r in rows]

    def answers(self) -> list[AnswerRecord]:
        rows = self._con.execute(
            "SELECT * FROM answers ORDER BY answer_id").fetchall()
        return [self._to_record(r) for r in rows]

    def status(self, answer_id: int) -> str:
        row = self._con.execute(
            "SELECT status FROM answers WHERE answer_id=?", (int(answer_id),)).fetchone()
        return str(row["status"]) if row else ""

    def __len__(self) -> int:
        return int(self._con.execute("SELECT COUNT(*) FROM answers").fetchone()[0])

    def close(self) -> None:
        self._con.close()

    # ---- 内部 ----

    def _refs_of(self, answer_id: int) -> tuple[str, ...]:
        rows = self._con.execute(
            "SELECT ref FROM deps WHERE answer_id=? AND ref<>''", (int(answer_id),)).fetchall()
        # 去重保序：一个答案用了同一个锚点回答多个 need，只登记一次引用
        return tuple(dict.fromkeys(r["ref"] for r in rows))

    def _needs_of(self, answer_id: int) -> tuple[str, ...]:
        rows = self._con.execute(
            "SELECT need FROM deps WHERE answer_id=? AND need<>''", (int(answer_id),)).fetchall()
        return tuple(r["need"] for r in rows)

    def _to_record(self, r) -> AnswerRecord:
        aid = int(r["answer_id"])
        return AnswerRecord(
            answer_id=aid, task=r["task"], text=r["text"],
            refs=self._refs_of(aid), needs=self._needs_of(aid),
            status=r["status"], created_at=float(r["created_at"]))
