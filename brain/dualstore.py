# -*- coding: utf-8 -*-
"""双库物理隔离：KnowledgeStore（只读）与 MemoryStore（可写）。

设计约束（与架构图一致）：
  * KnowledgeStore —— 外部权威资料，**doc_id 强制**，只有 ingest 一条写入口，
    对业务层只读；物理上是独立 SQLite 文件。
  * MemoryStore   —— 系统自己学到的记忆，**source 强制**，版本化可回滚，
    情景记忆只追加；物理上也是独立 SQLite 文件。

两个库不共享连接、不共享表、不共享事务：一个库损坏不会污染另一个，
审计时也可以单独导出。
"""
from __future__ import annotations

import hashlib
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Iterable, Sequence

MEMORY_KINDS = ("working", "semantic", "procedural")


# ---------------------------------------------------------------- 异常

class ProvenanceError(ValueError):
    """出处缺失：知识缺 doc_id / 记忆缺 source。"""


class ReadOnlyViolation(RuntimeError):
    """试图通过业务接口改知识库。"""


class DuplicateDocument(ValueError):
    """同一 (doc_id, section, version) 重复入库。"""


class VersionConflict(ValueError):
    """版本链冲突：没有按 supersedes 指向当前版本。"""


# ---------------------------------------------------------------- 序列化

def _pack(keys: Iterable[str]) -> str:
    vals = [str(k) for k in keys if str(k).strip()]
    return "|" + "|".join(vals) + "|" if vals else ""


def _unpack(raw: str) -> tuple[str, ...]:
    if not raw:
        return ()
    return tuple(x for x in raw.split("|") if x)


def _version_key(version: str) -> tuple:
    """v10 要排在 v9 之后：按修订号数值排序。"""
    s = str(version or "")
    if s[:1].lower() == "v" and s[1:].isdigit():
        return (1, int(s[1:]), "")
    return (0, 0, s)


def _next_version(versions: Iterable[str]) -> str:
    """v1 -> v2；非 vN 形式则从 1 起补。"""
    nums = []
    for v in versions:
        s = str(v)
        if s[:1].lower() == "v" and s[1:].isdigit():
            nums.append(int(s[1:]))
    return "v%d" % ((max(nums) if nums else 0) + 1)


# ---------------------------------------------------------------- 内容去重

def content_hash(text: str) -> str:
    """正文的稳定指纹：去空白差异后取 sha256 前 16 位。

    用于拦「内容相同、doc_id 不同」的副本 —— DuplicateDocument 只按
    (doc_id, section, version, claim) 查重，挡不住换个名字再灌一遍。
    """
    norm = " ".join(str(text or "").split())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


class DuplicateContent(ProvenanceError):
    """同一份内容已经以另一个 doc_id 在库里（且仍然有效）。"""

    def __init__(self, existing_ref: str, digest: str):
        self.existing_ref = existing_ref
        self.digest = digest
        super().__init__(
            "重复内容：已存在于 %s（hash=%s）" % (existing_ref, digest))


# ---------------------------------------------------------------- 知识库

@dataclass(frozen=True)
class KnowledgeDoc:
    """一条外部知识条目：必须能回引到「哪份文档的第几节、哪个版本」。

    claim_index 是同一段落里的原子条目序号：一段话可能抽出三条原子知识，
    它们共享同一个段落锚点，但不能互相覆盖。

    两个「版本」不要混：
      version     —— 库内修订号（v1/v2…），由 refresh 递增，管取代链；
      doc_version —— 文档自己声明的版本（2024-11），管「谁更新」。
    """
    doc_id: str
    section: str
    text: str
    version: str = "v1"
    authority: int = 3                    # 1..5，冲突时按它裁决
    effective_from: float | None = None
    effective_to: float | None = None
    answers: tuple[str, ...] = ()
    claim_index: int = 1
    doc_version: str = ""                 # 2024-11 / 2021 / v2 …
    content_hash: str = ""               # 正文指纹（用于跨 doc_id 去重）

    def __post_init__(self) -> None:
        if not str(self.doc_id).strip():
            raise ProvenanceError("知识条目必须带 doc_id（否则无法回引原文）")
        if not str(self.section).strip():
            raise ProvenanceError("知识条目必须带章节锚点 section")
        if not str(self.text).strip():
            raise ProvenanceError("知识条目正文为空")
        if not 1 <= int(self.authority) <= 5:
            raise ValueError("authority 必须在 1..5")
        if int(self.claim_index) < 1:
            raise ValueError("claim_index 从 1 开始")

    @property
    def anchor(self) -> str:
        """段落级引用：doc_id#chunk_03。"""
        return "%s#%s" % (self.doc_id, self.section)

    @property
    def ref(self) -> str:
        """条目级引用：段内有多条时带序号，单条时就是 anchor。"""
        return self.anchor if self.claim_index <= 1 else "%s/%d" % (
            self.anchor, self.claim_index)

    def is_effective(self, now: float | None = None) -> bool:
        """有效期是半开区间 [from, to)：到 to 那一刻就失效。

        否则「刚刚被标记废弃」的条目会因为 now == effective_to 仍然算有效，
        refresh 之后旧版本还会被检索到。
        """
        now = time.time() if now is None else now
        if self.effective_from and now < self.effective_from:
            return False
        if self.effective_to is not None and now >= self.effective_to:
            return False
        return True


_KNOWLEDGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    doc_id       TEXT NOT NULL,
    section      TEXT NOT NULL,
    version      TEXT NOT NULL,
    claim_index  INTEGER NOT NULL DEFAULT 1,
    doc_version  TEXT NOT NULL DEFAULT '',
    content_hash TEXT NOT NULL DEFAULT '',
    text         TEXT NOT NULL,
    authority    INTEGER NOT NULL,
    effective_from REAL,
    effective_to   REAL,
    answers      TEXT NOT NULL DEFAULT '',
    ingested_at  REAL NOT NULL,
    PRIMARY KEY (doc_id, section, version, claim_index)
);
CREATE INDEX IF NOT EXISTS idx_documents_doc ON documents(doc_id);
"""


def _ensure_columns(con, table: str, columns: dict) -> None:
    """老库平滑加列：CREATE TABLE IF NOT EXISTS 不会补字段。"""
    have = {r[1] for r in con.execute("PRAGMA table_info(%s)" % table)}
    for name, decl in columns.items():
        if name not in have:
            con.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, name, decl))
    con.commit()


class KnowledgeStore:
    """外部知识库：只读（对业务层），写只经 ingest。"""

    def __init__(self, path: str = ":memory:"):
        self.path = path
        self._con = sqlite3.connect(path, check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._con.executescript(_KNOWLEDGE_SCHEMA)
        _ensure_columns(self._con, "documents",
                        {"doc_version": "TEXT NOT NULL DEFAULT ''",
                         "content_hash": "TEXT NOT NULL DEFAULT ''"})

    # --- 写：唯一入口，且只追加 ---

    def ingest(self, doc: KnowledgeDoc,
               allow_duplicate_content: bool = False) -> KnowledgeDoc:
        cur = self._con.execute(
            "SELECT 1 FROM documents WHERE doc_id=? AND section=? "
            "AND version=? AND claim_index=?",
            (doc.doc_id, doc.section, doc.version, int(doc.claim_index)))
        if cur.fetchone() is not None:
            raise DuplicateDocument(
                "重复入库：%s / %s / %s / #%d" % (
                    doc.doc_id, doc.section, doc.version, doc.claim_index))
        digest = content_hash(doc.text)
        if not allow_duplicate_content:
            # 只拦「同一个 doc_id 内部」的副本？
            # 不是 —— 只拦**不同 doc_id** 的同内容副本。同一文档的分块、
            # 或同内容的版本提升（v1 -> v2）都是合法操作，不该被内容规则挡。
            same = self.find_by_content(digest, exclude_doc_id=doc.doc_id)
            if same is not None:
                raise DuplicateContent(same.ref, digest)
        self._con.execute(
            "INSERT INTO documents (doc_id, section, version, claim_index, "
            "doc_version, content_hash, text, authority, effective_from, "
            "effective_to, answers, ingested_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (doc.doc_id, doc.section, doc.version, int(doc.claim_index),
             str(doc.doc_version or ""), digest, doc.text, int(doc.authority),
             doc.effective_from, doc.effective_to, _pack(doc.answers),
             time.time()))
        self._con.commit()
        return doc

    # --- 只读契约：显式禁止原地改（但允许「标记失效 + 追加新版本」） ---

    def update(self, *args, **kwargs):
        raise ReadOnlyViolation(
            "知识库只读：修订请以新 version 重新 ingest，不要原地改")

    def delete(self, *args, **kwargs):
        raise ReadOnlyViolation("知识库只读：不允许删除条目")

    def deprecate(self, doc_id: str, section: str, *,
                  claim_index: int | None = None,
                  when: float | None = None) -> int:
        """把某段知识标记为失效（effective_to=when），**行保留**用于审计。

        这不是“改内容”，而是关闭有效期 —— 知识库永远只追加、不销毁。
        """
        when = time.time() if when is None else when
        sql = ("UPDATE documents SET effective_to=? "
               "WHERE doc_id=? AND section=?")
        params: list = [when, doc_id, section]
        if claim_index is not None:
            sql += " AND claim_index=?"
            params.append(int(claim_index))
        cur = self._con.execute(sql, tuple(params))
        self._con.commit()
        return int(cur.rowcount)

    def refresh(self, doc_id: str, section: str, text: str, *,
                claim_index: int = 1, when: float | None = None,
                authority: int | None = None,
                answers: tuple[str, ...] | None = None,
                doc_version: str | None = None) -> str:
        """重验证落库：旧版本标记失效 + 写入新版本，返回新版本号。"""
        if not str(text).strip():
            raise ProvenanceError("重验证内容为空")
        rows = self._con.execute(
            "SELECT version, authority, answers FROM documents "
            "WHERE doc_id=? AND section=? AND claim_index=? "
            "ORDER BY version", (doc_id, section, int(claim_index))).fetchall()
        if not rows:
            raise KeyError("没有可刷新的旧条目：%s#%s/%d"
                           % (doc_id, section, int(claim_index)))
        new_version = _next_version([r["version"] for r in rows])
        auth = (int(authority) if authority is not None
                else int(rows[-1]["authority"]))
        ans = (_unpack(rows[-1]["answers"]) if answers is None else answers)
        old_doc = self.get(doc_id, section, int(claim_index))
        self.deprecate(doc_id, section, claim_index=claim_index, when=when)
        self.ingest(KnowledgeDoc(
            doc_id=doc_id, section=section, text=text, version=new_version,
            authority=auth, claim_index=int(claim_index), answers=tuple(ans),
            doc_version=(old_doc.doc_version if doc_version is None
                         else str(doc_version))))
        return new_version

    # --- 读 ---

    def documents(self) -> list[KnowledgeDoc]:
        rows = self._con.execute(
            "SELECT * FROM documents "
            "ORDER BY doc_id, section, version, claim_index").fetchall()
        return [self._row_to_doc(r) for r in rows]

    def get(self, doc_id: str, section: str,
            claim_index: int = 1) -> KnowledgeDoc | None:
        """取该锚点的**最新库内版本**（按修订号数值，不是字典序）。"""
        rows = [r for r in self._con.execute(
            "SELECT * FROM documents WHERE doc_id=? AND section=? "
            "AND claim_index=?", (doc_id, section, int(claim_index)))]
        if not rows:
            return None
        row = max(rows, key=lambda r: _version_key(r["version"]))
        return self._row_to_doc(row)

    def find_by_content(self, digest: str, now: float | None = None,
                        exclude_doc_id: str | None = None
                        ) -> KnowledgeDoc | None:
        """按内容指纹找**仍有效**的条目；已失效的不算重复。

        exclude_doc_id：跳过这个 doc_id 下的条目 —— 同一文档的分块/新版本
        不该被当成「别人复制过来的副本」。
        """
        for row in self._con.execute(
                "SELECT * FROM documents WHERE content_hash=?", (str(digest),)):
            doc = self._row_to_doc(row)
            if exclude_doc_id is not None and doc.doc_id == exclude_doc_id:
                continue
            if doc.is_effective(now):
                return doc
        return None

    def candidates(self, now: float | None = None) -> list[KnowledgeDoc]:
        return [d for d in self.documents() if d.is_effective(now)]

    def __len__(self) -> int:
        return int(self._con.execute(
            "SELECT COUNT(*) FROM documents").fetchone()[0])

    @staticmethod
    def _row_to_doc(r) -> KnowledgeDoc:
        return KnowledgeDoc(
            doc_id=r["doc_id"], section=r["section"], text=r["text"],
            version=r["version"], authority=r["authority"],
            effective_from=r["effective_from"], effective_to=r["effective_to"],
            answers=_unpack(r["answers"]), claim_index=r["claim_index"],
            doc_version=r["doc_version"],
            content_hash=r["content_hash"])

    def close(self) -> None:
        self._con.close()


# ---------------------------------------------------------------- 记忆库

@dataclass(frozen=True)
class MemoryRecord:
    """一条记忆：必须能回答「谁说的、多可信、现在还成立吗」。"""
    key: str
    content: str
    source: str
    kind: str = "semantic"
    confidence: float = 0.5
    valid_to: float | None = None
    version: int = 1
    supersedes: int | None = None
    answers: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not str(self.source).strip():
            raise ProvenanceError("记忆条目必须带 source（无来源不入库）")
        if self.kind not in MEMORY_KINDS:
            raise ValueError("kind 必须是 %s" % (MEMORY_KINDS,))
        if not str(self.key).strip():
            raise ProvenanceError("记忆条目必须带 key")
        if not 0.0 <= float(self.confidence) <= 1.0:
            raise ValueError("confidence 必须在 0..1")

    def is_valid(self, now: float | None = None) -> bool:
        """同样按半开区间 [.., valid_to) 处理。"""
        if self.valid_to is None:
            return True
        now = time.time() if now is None else now
        return now < self.valid_to


_MEMORY_SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    key        TEXT NOT NULL,
    version    INTEGER NOT NULL,
    content    TEXT NOT NULL,
    source     TEXT NOT NULL,
    kind       TEXT NOT NULL,
    confidence REAL NOT NULL,
    valid_to   REAL,
    supersedes INTEGER,
    answers    TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    PRIMARY KEY (key, version)
);
CREATE TABLE IF NOT EXISTS episodes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    task       TEXT NOT NULL,
    content    TEXT NOT NULL,
    source     TEXT NOT NULL,
    outcome    REAL NOT NULL DEFAULT 0.0,
    created_at REAL NOT NULL
);
"""


class MemoryStore:
    """内部记忆库：source 强制，版本化，情景只追加。"""

    def __init__(self, path: str = ":memory:"):
        self.path = path
        self._con = sqlite3.connect(path, check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._con.executescript(_MEMORY_SCHEMA)

    # --- 写 ---

    def write(self, record: MemoryRecord) -> MemoryRecord:
        cur = self._current(record.key)
        if cur is None:
            if record.supersedes is not None:
                raise VersionConflict(
                    "%s 还没有任何版本，supersedes=%s 无从取代"
                    % (record.key, record.supersedes))
            self._insert(record, version=1)
            return self._current(record.key)  # type: ignore[return-value]
        if record.supersedes != cur.version:
            raise VersionConflict(
                "%s 当前版本 %d，写入必须显式 supersedes=%d（冲突未裁决不许覆盖）"
                % (record.key, cur.version, cur.version))
        if record.content.strip() == cur.content.strip():
            return cur
        self._insert(record, version=cur.version + 1)
        return self._current(record.key)  # type: ignore[return-value]

    def _insert(self, record: MemoryRecord, version: int) -> None:
        self._con.execute(
            "INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?,?)",
            (record.key, version, record.content, record.source, record.kind,
             float(record.confidence), record.valid_to, record.supersedes,
             _pack(record.answers), time.time()))
        self._con.commit()

    def append_episode(self, task: str, content: str, source: str = "runtime",
                       outcome: float = 0.0) -> int:
        if not str(source).strip():
            raise ProvenanceError("情景记忆必须带 source")
        cur = self._con.execute(
            "INSERT INTO episodes(task, content, source, outcome, created_at) "
            "VALUES (?,?,?,?,?)",
            (task, content, source, float(outcome), time.time()))
        self._con.commit()
        return int(cur.lastrowid)

    # --- 读 ---

    def _current(self, key: str) -> MemoryRecord | None:
        row = self._con.execute(
            "SELECT * FROM records WHERE key=? ORDER BY version DESC LIMIT 1",
            (key,)).fetchone()
        return self._row_to_record(row) if row else None

    def get(self, key: str) -> MemoryRecord | None:
        return self._current(key)

    def history(self, key: str) -> list[MemoryRecord]:
        rows = self._con.execute(
            "SELECT * FROM records WHERE key=? ORDER BY version", (key,)).fetchall()
        return [self._row_to_record(r) for r in rows]

    def all_records(self) -> list[MemoryRecord]:
        """含已失效的当前版本：诊断用，区分「库里没有」与「有但过期」。"""
        rows = self._con.execute(
            "SELECT * FROM records r WHERE r.version = "
            "(SELECT MAX(version) FROM records WHERE key = r.key)").fetchall()
        return [self._row_to_record(x) for x in rows]

    def candidates(self, now: float | None = None) -> list[MemoryRecord]:
        return [r for r in self.all_records() if r.is_valid(now)]

    def episodes(self) -> list[dict]:
        rows = self._con.execute(
            "SELECT * FROM episodes ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def __len__(self) -> int:
        return int(self._con.execute(
            "SELECT COUNT(*) FROM records").fetchone()[0])

    @staticmethod
    def _row_to_record(r) -> MemoryRecord:
        return MemoryRecord(
            key=r["key"], content=r["content"], source=r["source"],
            kind=r["kind"], confidence=r["confidence"],
            valid_to=r["valid_to"], version=r["version"],
            supersedes=r["supersedes"], answers=_unpack(r["answers"]))

    def close(self) -> None:
        self._con.close()


# ---------------------------------------------------------------- 迁移

def migrate_from_store(store, knowledge: KnowledgeStore | None = None,
                       memory: MemoryStore | None = None) -> dict:
    """把旧单库里的内容按「出处形态」分流。

    旧库的 facts / rules 都带 source，属于**学到的记忆**，进 MemoryStore；
    旧库没有 doc_id 概念，所以**一条都不进 KnowledgeStore** —— 这正是原来
    知识层与记忆层混在一起的证据。返回统计，被挡下的条目会记在 skipped。
    """
    stats = {"facts": 0, "rules": 0, "episodes": 0, "skipped": 0}
    if memory is None:
        return stats
    for f in store.all_facts():
        try:
            memory.write(MemoryRecord(
                key=str(f["id"]), content=str(f["text"]),
                source=str(f.get("source") or ""),
                kind="semantic", confidence=float(f.get("confidence") or 0.5)))
            stats["facts"] += 1
        except (ProvenanceError, VersionConflict):
            stats["skipped"] += 1
    for r in store.all_rules():
        try:
            memory.write(MemoryRecord(
                key=str(r["id"]), content=str(r["text"]),
                source=str(r.get("source") or ""),
                kind="procedural", confidence=float(r.get("confidence") or 0.5)))
            stats["rules"] += 1
        except (ProvenanceError, VersionConflict):
            stats["skipped"] += 1
    for e in store.all_episodes():
        memory.append_episode(str(e.get("task") or ""),
                              str(e.get("summary") or ""),
                              source="episode")
        stats["episodes"] += 1
    return stats

