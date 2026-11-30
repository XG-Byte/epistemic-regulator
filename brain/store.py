# -*- coding: utf-8 -*-
"""SQLite 存储层：episodes / facts / rules / logs。"""
from __future__ import annotations

import json
import hashlib
import sqlite3
import threading
import time
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS raw_events (
  id TEXT PRIMARY KEY,
  ts REAL,
  kind TEXT,
  task TEXT,
  content TEXT,
  source TEXT,
  content_hash TEXT,
  meta TEXT
);
CREATE TABLE IF NOT EXISTS traces (
  trace_id TEXT PRIMARY KEY,
  ts REAL,
  task_id TEXT,
  task TEXT,
  arm TEXT,
  policy_version INTEGER,
  kind TEXT,
  rules TEXT,
  evidence TEXT,
  cost REAL,
  gate TEXT,
  outcome TEXT,
  meta TEXT
);
CREATE TABLE IF NOT EXISTS episodes (
  id TEXT PRIMARY KEY,
  ts REAL,
  task TEXT,
  summary TEXT,
  outcome REAL,
  meta TEXT
);
CREATE TABLE IF NOT EXISTS facts (
  id TEXT PRIMARY KEY,
  ts REAL,
  text TEXT,
  source TEXT,
  confidence REAL,
  valid_from REAL,
  valid_to REAL,
  meta TEXT
);
CREATE TABLE IF NOT EXISTS rules (
  id TEXT PRIMARY KEY,
  ts REAL,
  text TEXT,
  source TEXT,
  confidence REAL,
  meta TEXT
);
CREATE TABLE IF NOT EXISTS logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL,
  level TEXT,
  event TEXT,
  payload TEXT
);
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL,
  task_id TEXT,
  constraint_id TEXT,
  choice TEXT,
  payload TEXT
);
CREATE TABLE IF NOT EXISTS meta_rules (
  id TEXT NOT NULL,
  level TEXT NOT NULL,
  content TEXT NOT NULL,
  version INTEGER NOT NULL,
  status TEXT NOT NULL,
  created_at REAL,
  killed_by_condition TEXT,
  check_spec TEXT,
  scope TEXT,
  evidence TEXT,
  PRIMARY KEY (id, version)
);
CREATE TABLE IF NOT EXISTS lab_episodes (
  id TEXT PRIMARY KEY,
  ts REAL,
  lab TEXT,
  task TEXT,
  target TEXT,
  actions TEXT,
  outcome REAL,
  success INTEGER,
  cost REAL,
  meta TEXT
);
CREATE TABLE IF NOT EXISTS policy (
  key TEXT PRIMARY KEY,
  value TEXT,
  updated_at REAL
);
CREATE TABLE IF NOT EXISTS policy_versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  key TEXT NOT NULL,
  version INTEGER NOT NULL,
  value TEXT NOT NULL,
  status TEXT NOT NULL,
  created_at REAL,
  reason TEXT,
  UNIQUE (key, version)
);
CREATE TABLE IF NOT EXISTS eval_tasks (
  id TEXT PRIMARY KEY,
  task TEXT,
  expected TEXT,
  tags TEXT,
  meta TEXT
);
CREATE TABLE IF NOT EXISTS canary_samples (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL,
  key TEXT,
  version INTEGER,
  arm TEXT,
  task_id TEXT,
  score REAL,
  cost REAL,
  scope_violation INTEGER,
  confirmed INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS canary_tasks (
  task_id TEXT PRIMARY KEY,
  key TEXT NOT NULL,
  version INTEGER,
  arm TEXT,
  created_at REAL,
  updated_at REAL,
  asks INTEGER DEFAULT 0,
  status TEXT DEFAULT 'open',
  terminal_score REAL,
  user_score REAL,
  scope_violation INTEGER DEFAULT 0,
  meta TEXT
);
CREATE TABLE IF NOT EXISTS canary_holds (
  key TEXT PRIMARY KEY,
  version INTEGER,
  reason TEXT,
  created_at REAL,
  released INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS task_unknowns (
  task_id TEXT NOT NULL,
  unknown_key TEXT NOT NULL,
  value TEXT,
  source TEXT,
  round INTEGER,
  ts REAL,
  delta_before REAL,
  delta_after REAL,
  rank_before INTEGER,
  answer_impact REAL,
  PRIMARY KEY (task_id, unknown_key)
);
CREATE TABLE IF NOT EXISTS task_rounds (
  task_id TEXT PRIMARY KEY,
  round INTEGER DEFAULT 0,
  status TEXT DEFAULT 'open',
  last_conclusion REAL,
  updated_at REAL
);
CREATE TABLE IF NOT EXISTS task_frozen (
  task_id TEXT NOT NULL,
  unknown_key TEXT NOT NULL,
  round INTEGER,
  payload TEXT,
  PRIMARY KEY (task_id, unknown_key)
);
"""


class Store:
    def __init__(self, path: str = ":memory:"):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self.conn.executescript(SCHEMA)
        self._ensure_column("canary_samples", "confirmed",
                            "INTEGER DEFAULT 0")
        self._ensure_column("traces", "task_id", "TEXT")
        self._ensure_column("traces", "kind", "TEXT")
        self._ensure_column("meta_rules", "check_spec", "TEXT")
        self._ensure_column("meta_rules", "scope", "TEXT")
        self._ensure_column("meta_rules", "evidence", "TEXT")
        self._ensure_column("task_unknowns", "delta_before", "REAL")
        self._ensure_column("task_unknowns", "delta_after", "REAL")
        self._ensure_column("task_unknowns", "rank_before", "INTEGER")
        self._ensure_column("task_unknowns", "answer_impact", "REAL")
        self._ensure_column("task_rounds", "last_conclusion", "REAL")
        self._ensure_column("task_frozen", "payload", "TEXT")

    def _ensure_column(self, table: str, name: str, decl: str) -> None:
        with self._lock:
            cols = [r["name"] for r in self.conn.execute(
                "PRAGMA table_info(%s)" % table)]
            if name not in cols:
                self.conn.execute(
                    "ALTER TABLE %s ADD COLUMN %s %s" % (table, name, decl))
                self.conn.commit()

    def _id(self) -> str:
        return uuid.uuid4().hex

    def _exec(self, sql: str, params: tuple = ()) -> None:
        with self._lock:
            self.conn.execute(sql, params)
            self.conn.commit()

    def _all(self, sql: str, params: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, params)]

    def add_episode(self, task: str, summary: str, outcome: float = 0.0,
                    meta: dict | None = None) -> str:
        i = self._id()
        self._exec(
            "INSERT INTO episodes VALUES (?,?,?,?,?,?)",
            (i, time.time(), task, summary, outcome,
             json.dumps(meta or {}, ensure_ascii=False)),
        )
        return i

    def add_raw_event(self, kind: str, task: str, content: str,
                      source: str = "", meta: dict | None = None) -> str:
        i = self._id()
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        self._exec(
            "INSERT INTO raw_events"
            " (id, ts, kind, task, content, source, content_hash, meta)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (i, time.time(), kind, task, content, source, digest,
             json.dumps(meta or {}, ensure_ascii=False)),
        )
        return i

    def all_raw_events(self) -> list[dict]:
        return self._all("SELECT * FROM raw_events ORDER BY ts")

    def add_trace(self, task: str, arm: str = "",
                  policy_version: int = 0,
                  rules: list | None = None,
                  evidence: list | None = None,
                  cost: float = 0.0, gate: str = "",
                  outcome: str = "", meta: dict | None = None,
                  task_id: str = "", kind: str = "") -> str:
        trace_id = self._id()
        self._exec(
            "INSERT INTO traces"
            " (trace_id, ts, task_id, task, arm, policy_version, kind,"
            "  rules, evidence, cost, gate, outcome, meta)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (trace_id, time.time(), task_id, task, arm, policy_version,
             kind or outcome,
             json.dumps(rules or [], ensure_ascii=False),
             json.dumps(evidence or [], ensure_ascii=False),
             cost, gate, outcome,
             json.dumps(meta or {}, ensure_ascii=False)),
        )
        return trace_id

    def all_traces(self) -> list[dict]:
        return self._all("SELECT * FROM traces ORDER BY ts")

    def add_fact(self, text: str, source: str = "observed",
                 confidence: float = 0.5, valid_from: float | None = None,
                 valid_to: float | None = None, meta: dict | None = None) -> str:
        i = self._id()
        self._exec(
            "INSERT INTO facts VALUES (?,?,?,?,?,?,?,?)",
            (i, time.time(), text, source, confidence, valid_from, valid_to,
             json.dumps(meta or {}, ensure_ascii=False)),
        )
        return i

    def add_rule(self, text: str, source: str = "declared",
                 confidence: float = 0.5, meta: dict | None = None) -> str:
        i = self._id()
        self._exec(
            "INSERT INTO rules VALUES (?,?,?,?,?,?)",
            (i, time.time(), text, source, confidence,
             json.dumps(meta or {}, ensure_ascii=False)),
        )
        return i

    def log(self, event: str, payload: dict | None = None,
            level: str = "info") -> None:
        self._exec(
            "INSERT INTO logs (ts, level, event, payload) VALUES (?,?,?,?)",
            (time.time(), level, event,
             json.dumps(payload or {}, ensure_ascii=False)),
        )

    def add_feedback(self, task_id: str, constraint_id: str, choice: str,
                     payload: dict | None = None) -> None:
        self._exec(
            "INSERT INTO feedback (ts, task_id, constraint_id, choice, payload)"
            " VALUES (?,?,?,?,?)",
            (time.time(), task_id, constraint_id, choice,
             json.dumps(payload or {}, ensure_ascii=False)),
        )

    def feedback_for(self, task_id: str) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM feedback WHERE task_id=? ORDER BY id",
                (task_id,),
            )
            return [dict(r) for r in rows]

    def set_status(self, table: str, item_id: str, status: str) -> bool:
        if table not in ("facts", "rules"):
            raise ValueError("table must be facts/rules")
        with self._lock:
            row = self.conn.execute(
                "SELECT meta FROM %s WHERE id=?" % table, (item_id,)
            ).fetchone()
            if row is None:
                return False
            meta = json.loads(row["meta"] or "{}")
            meta["status"] = status
            self.conn.execute(
                "UPDATE %s SET meta=? WHERE id=?" % table,
                (json.dumps(meta, ensure_ascii=False), item_id),
            )
            self.conn.commit()
            return True

    def table_for(self, item_id: str) -> str | None:
        for table in ("facts", "rules"):
            with self._lock:
                row = self.conn.execute(
                    "SELECT 1 FROM %s WHERE id=?" % table, (item_id,)
                ).fetchone()
            if row:
                return table
        return None

    def delete_item(self, table: str, item_id: str) -> bool:
        if table not in ("facts", "rules"):
            raise ValueError("table must be facts/rules")
        with self._lock:
            cur = self.conn.execute(
                "DELETE FROM %s WHERE id=?" % table, (item_id,))
            self.conn.commit()
            return cur.rowcount > 0

    def get_item(self, table: str, item_id: str) -> dict | None:
        if table not in ("facts", "rules"):
            raise ValueError("table must be facts/rules")
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM %s WHERE id=?" % table, (item_id,)
            ).fetchone()
        return dict(row) if row else None

    def append_meta_rule(self, rule_id: str, level: str, content: str,
                         status: str = "active",
                         killed_by_condition: str = "",
                         check_spec: str | None = None,
                         scope: list | None = None,
                         evidence: list | None = None) -> int:
        with self._lock:
            row = self.conn.execute(
                "SELECT MAX(version) FROM meta_rules WHERE id=?", (rule_id,)
            ).fetchone()
            version = int(row[0] or 0) + 1
            self.conn.execute(
                "UPDATE meta_rules SET status='archived'"
                " WHERE id=? AND status='active'", (rule_id,))
            self.conn.execute(
                "INSERT INTO meta_rules"
                " (id, level, content, version, status, created_at,"
                "  killed_by_condition, check_spec, scope, evidence)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (rule_id, level, content, version, status, time.time(),
                 killed_by_condition, check_spec,
                 json.dumps(scope or [], ensure_ascii=False),
                 json.dumps(evidence or [], ensure_ascii=False)),
            )
            self.conn.commit()
            return version

    def active_meta_rules(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM meta_rules WHERE status='active'"
                " ORDER BY id, version"
            ).fetchall()
        latest: dict[str, dict] = {}
        for row in rows:
            d = dict(row)
            latest[d["id"]] = d
        return list(latest.values())

    def meta_versions(self, rule_id: str) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM meta_rules WHERE id=? ORDER BY version",
                (rule_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def meta_rule_at(self, rule_id: str, version: int) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM meta_rules WHERE id=? AND version=?",
                (rule_id, version),
            ).fetchone()
        return dict(row) if row else None

    def add_lab_episode(self, episode_id: str, lab: str, task: str,
                        target: str, meta: dict | None = None) -> None:
        self._exec(
            "INSERT INTO lab_episodes"
            " (id, ts, lab, task, target, actions, outcome, success, cost, meta)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (episode_id, time.time(), lab, task, target, "[]", 0.0, 0, 0.0,
             json.dumps(meta or {}, ensure_ascii=False)),
        )

    def get_lab_episode(self, episode_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM lab_episodes WHERE id=?", (episode_id,)
            ).fetchone()
        return dict(row) if row else None

    def update_lab_episode(self, episode_id: str,
                           actions: list | None = None,
                           outcome: float | None = None,
                           success: bool | None = None,
                           cost: float | None = None,
                           meta: dict | None = None) -> bool:
        row = self.get_lab_episode(episode_id)
        if row is None:
            return False
        values = {
            "actions": json.dumps(actions, ensure_ascii=False)
            if actions is not None else row["actions"],
            "outcome": outcome if outcome is not None else row["outcome"],
            "success": int(success) if success is not None else row["success"],
            "cost": cost if cost is not None else row["cost"],
            "meta": json.dumps(meta, ensure_ascii=False)
            if meta is not None else row["meta"],
        }
        with self._lock:
            self.conn.execute(
                "UPDATE lab_episodes SET actions=?, outcome=?, success=?,"
                " cost=?, meta=? WHERE id=?",
                (values["actions"], values["outcome"], values["success"],
                 values["cost"], values["meta"], episode_id),
            )
            self.conn.commit()
        return True

    def lab_episodes(self) -> list[dict]:
        return self._all("SELECT * FROM lab_episodes ORDER BY ts")

    def set_policy(self, key: str, value: dict) -> None:
        self._exec(
            "INSERT INTO policy (key, value, updated_at) VALUES (?,?,?)"
            " ON CONFLICT(key) DO UPDATE SET value=excluded.value,"
            " updated_at=excluded.updated_at",
            (key, json.dumps(value, ensure_ascii=False), time.time()),
        )

    def get_policy(self, key: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT value FROM policy WHERE key=?", (key,)
            ).fetchone()
        if row is None:
            return None
        try:
            return json.loads(row["value"])
        except Exception:
            return None

    def append_policy_version(self, key: str, value: dict,
                              status: str = "candidate",
                              reason: str = "") -> int:
        with self._lock:
            row = self.conn.execute(
                "SELECT MAX(version) FROM policy_versions WHERE key=?", (key,)
            ).fetchone()
            version = int(row[0] or 0) + 1
            if status == "active":
                self.conn.execute(
                    "UPDATE policy_versions SET status='archived'"
                    " WHERE key=? AND status='active'", (key,))
            self.conn.execute(
                "INSERT INTO policy_versions"
                " (key, version, value, status, created_at, reason)"
                " VALUES (?,?,?,?,?,?)",
                (key, version, json.dumps(value, ensure_ascii=False),
                 status, time.time(), reason),
            )
            self.conn.commit()
            return version

    def policy_versions(self, key: str) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM policy_versions WHERE key=? ORDER BY version",
                (key,),
            ).fetchall()
        return [dict(r) for r in rows]

    def active_policy_version(self, key: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM policy_versions"
                " WHERE key=? AND status='active' ORDER BY version DESC"
                " LIMIT 1", (key,),
            ).fetchone()
        return dict(row) if row else None

    def policy_version_at(self, key: str, version: int) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM policy_versions WHERE key=? AND version=?",
                (key, version),
            ).fetchone()
        return dict(row) if row else None

    def activate_policy_version(self, key: str, version: int) -> bool:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM policy_versions WHERE key=? AND version=?",
                (key, version),
            ).fetchone()
            if row is None:
                return False
            self.conn.execute(
                "UPDATE policy_versions SET status='archived'"
                " WHERE key=? AND status='active'", (key,))
            self.conn.execute(
                "UPDATE policy_versions SET status='active'"
                " WHERE key=? AND version=?", (key, version))
            self.conn.commit()
            return True

    def archive_policy_version(self, key: str, version: int) -> bool:
        with self._lock:
            cur = self.conn.execute(
                "UPDATE policy_versions SET status='archived'"
                " WHERE key=? AND version=? AND status!='archived'",
                (key, version))
            self.conn.commit()
            return cur.rowcount > 0

    def add_eval_task(self, task_id: str, task: str, expected: str = "",
                      tags: list | None = None,
                      meta: dict | None = None) -> None:
        self._exec(
            "INSERT OR REPLACE INTO eval_tasks"
            " (id, task, expected, tags, meta) VALUES (?,?,?,?,?)",
            (task_id, task, expected,
             json.dumps(tags or [], ensure_ascii=False),
             json.dumps(meta or {}, ensure_ascii=False)),
        )

    def eval_tasks(self) -> list[dict]:
        return self._all("SELECT * FROM eval_tasks ORDER BY id")

    def set_task_unknown(self, task_id: str, unknown_key: str,
                         value: str = "", source: str = "assumed",
                         round_no: int = 0,
                         delta_before: float | None = None,
                         delta_after: float | None = None,
                         rank_before: int | None = None,
                         answer_impact: float | None = None) -> None:
        self._exec(
            "INSERT INTO task_unknowns"
            " (task_id, unknown_key, value, source, round, ts,"
            "  delta_before, delta_after, rank_before, answer_impact)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(task_id, unknown_key) DO UPDATE SET"
            " value=excluded.value, source=excluded.source,"
            " round=excluded.round, ts=excluded.ts,"
            " delta_before=COALESCE(excluded.delta_before,"
            "                       task_unknowns.delta_before),"
            " delta_after=COALESCE(excluded.delta_after,"
            "                      task_unknowns.delta_after),"
            " rank_before=COALESCE(excluded.rank_before,"
            "                      task_unknowns.rank_before),"
            " answer_impact=COALESCE(excluded.answer_impact,"
            "                       task_unknowns.answer_impact)",
            (task_id, unknown_key, value, source, round_no, time.time(),
             delta_before, delta_after, rank_before, answer_impact),
        )

    def task_unknowns(self, task_id: str) -> list[dict]:
        return self._all(
            "SELECT * FROM task_unknowns WHERE task_id=? ORDER BY ts",
            (task_id,))

    def task_unknown_keys(self, task_id: str) -> set[str]:
        return {r["unknown_key"] for r in self.task_unknowns(task_id)}

    def task_unknown_values(self, task_id: str) -> dict:
        return {r["unknown_key"]: r["value"]
                for r in self.task_unknowns(task_id)
                if r["source"] in ("user", "assumed") and r["value"]}

    def freeze_task_unknowns(self, task_id: str, keys: list[str],
                             round_no: int) -> None:
        for key in keys:
            self._exec(
                "INSERT OR IGNORE INTO task_frozen"
                " (task_id, unknown_key, round) VALUES (?,?,?)",
                (task_id, key, round_no))

    def freeze_task_constraints(self, task_id: str, constraints: list,
                                round_no: int) -> None:
        for c in constraints:
            key = c.key or c.dimension or c.text
            self._exec(
                "INSERT INTO task_frozen"
                " (task_id, unknown_key, round, payload) VALUES (?,?,?,?)"
                " ON CONFLICT(task_id, unknown_key) DO UPDATE SET"
                " payload=excluded.payload",
                (task_id, key, round_no,
                 json.dumps(c.to_dict(), ensure_ascii=False)))

    def task_frozen_constraints(self, task_id: str) -> list[dict]:
        rows = self._all(
            "SELECT payload FROM task_frozen"
            " WHERE task_id=? AND payload IS NOT NULL", (task_id,))
        out = []
        for r in rows:
            try:
                out.append(json.loads(r["payload"]))
            except Exception:
                pass
        return out

    def task_frozen_keys(self, task_id: str) -> set[str]:
        rows = self._all(
            "SELECT unknown_key FROM task_frozen WHERE task_id=?",
            (task_id,))
        return {r["unknown_key"] for r in rows}

    def increment_task_round(self, task_id: str) -> int:
        self._exec(
            "INSERT INTO task_rounds (task_id, round, status, updated_at)"
            " VALUES (?,1,'open',?)"
            " ON CONFLICT(task_id) DO UPDATE SET"
            " round=round+1, updated_at=excluded.updated_at",
            (task_id, time.time()),
        )
        row = self.conn.execute(
            "SELECT round FROM task_rounds WHERE task_id=?",
            (task_id,)).fetchone()
        return int(row["round"]) if row else 1

    def task_round(self, task_id: str) -> int:
        row = self.conn.execute(
            "SELECT round FROM task_rounds WHERE task_id=?",
            (task_id,)).fetchone()
        return int(row["round"]) if row else 0

    def task_last_conclusion(self, task_id: str) -> float | None:
        row = self.conn.execute(
            "SELECT last_conclusion FROM task_rounds WHERE task_id=?",
            (task_id,)).fetchone()
        return None if row is None else row["last_conclusion"]

    def set_task_conclusion(self, task_id: str, value: float) -> None:
        self._exec(
            "UPDATE task_rounds SET last_conclusion=?, updated_at=?"
            " WHERE task_id=?", (value, time.time(), task_id))

    def set_task_status(self, task_id: str, status: str) -> None:
        self._exec(
            "UPDATE task_rounds SET status=?, updated_at=? WHERE task_id=?",
            (status, time.time(), task_id))

    def add_canary_sample(self, key: str, version: int, arm: str,
                          task_id: str, score: float, cost: float,
                          scope_violation: bool = False,
                          confirmed: bool = False) -> None:
        self._exec(
            "INSERT INTO canary_samples"
            " (ts, key, version, arm, task_id, score, cost, scope_violation,"
            "  confirmed)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (time.time(), key, version, arm, task_id, score, cost,
             int(scope_violation), int(confirmed)),
        )

    def update_canary_score(self, task_id: str, score: float,
                            scope_violation: bool | None = None) -> bool:
        with self._lock:
            row = self.conn.execute(
                "SELECT id FROM canary_samples WHERE task_id=?"
                " ORDER BY id DESC LIMIT 1", (task_id,)
            ).fetchone()
            if row is None:
                return False
            if scope_violation is None:
                self.conn.execute(
                    "UPDATE canary_samples SET score=?, confirmed=1"
                    " WHERE id=?", (score, row["id"]))
            else:
                self.conn.execute(
                    "UPDATE canary_samples SET score=?, confirmed=1,"
                    " scope_violation=? WHERE id=?",
                    (score, int(scope_violation), row["id"]))
            self.conn.commit()
            return True

    def canary_samples(self, key: str, arm: str | None = None) -> list[dict]:
        with self._lock:
            if arm is None:
                rows = self.conn.execute(
                    "SELECT * FROM canary_samples WHERE key=? ORDER BY id",
                    (key,)).fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT * FROM canary_samples WHERE key=? AND arm=?"
                    " ORDER BY id", (key, arm)).fetchall()
        return [dict(r) for r in rows]

    def begin_canary_task(self, task_id: str, key: str, version: int,
                          arm: str) -> None:
        now = time.time()
        self._exec(
            "INSERT INTO canary_tasks"
            " (task_id, key, version, arm, created_at, updated_at, asks,"
            "  status, meta)"
            " VALUES (?,?,?,?,?,?,0,'open','{}')"
            " ON CONFLICT(task_id) DO UPDATE SET updated_at=excluded.updated_at",
            (task_id, key, version, arm, now, now),
        )

    def record_canary_ask(self, task_id: str) -> None:
        self._exec(
            "UPDATE canary_tasks SET asks=asks+1, updated_at=?"
            " WHERE task_id=?", (time.time(), task_id))

    def finish_canary_task(self, task_id: str, score: float = 1.0,
                           scope_violation: bool = False) -> None:
        self._exec(
            "UPDATE canary_tasks SET status='terminal', terminal_score=?,"
            " scope_violation=?, updated_at=? WHERE task_id=?",
            (score, int(scope_violation), time.time(), task_id))

    def abandon_canary_task(self, task_id: str) -> None:
        self._exec(
            "UPDATE canary_tasks SET status='abandoned', updated_at=?"
            " WHERE task_id=? AND status='open'",
            (time.time(), task_id))

    def set_canary_user_score(self, task_id: str, score: float) -> None:
        self._exec(
            "UPDATE canary_tasks SET user_score=?, updated_at=?"
            " WHERE task_id=?", (score, time.time(), task_id))

    def canary_task(self, task_id: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM canary_tasks WHERE task_id=?", (task_id,)
            ).fetchone()
        return dict(row) if row else None

    def canary_tasks(self, key: str,
                     arm: str | None = None) -> list[dict]:
        with self._lock:
            if arm is None:
                rows = self.conn.execute(
                    "SELECT * FROM canary_tasks WHERE key=? ORDER BY created_at",
                    (key,)).fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT * FROM canary_tasks WHERE key=? AND arm=?"
                    " ORDER BY created_at", (key, arm)).fetchall()
        return [dict(r) for r in rows]

    def sweep_canary_tasks(self, key: str, cutoff: float) -> int:
        with self._lock:
            cur = self.conn.execute(
                "UPDATE canary_tasks SET status='abandoned', updated_at=?"
                " WHERE key=? AND status='open' AND updated_at<=?",
                (time.time(), key, cutoff))
            self.conn.commit()
            return cur.rowcount

    def set_canary_hold(self, key: str, version: int, reason: str) -> None:
        self._exec(
            "INSERT INTO canary_holds (key, version, reason, created_at,"
            " released) VALUES (?,?,?,?,0)"
            " ON CONFLICT(key) DO UPDATE SET version=excluded.version,"
            " reason=excluded.reason, created_at=excluded.created_at,"
            " released=0",
            (key, version, reason, time.time()))

    def get_canary_hold(self, key: str) -> dict | None:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM canary_holds WHERE key=? AND released=0",
                (key,)).fetchone()
        return dict(row) if row else None

    def release_canary_hold(self, key: str) -> None:
        self._exec(
            "UPDATE canary_holds SET released=1 WHERE key=?", (key,))

    def drafts(self) -> list[dict]:
        out = []
        for table in ("facts", "rules"):
            with self._lock:
                rows = self.conn.execute("SELECT * FROM %s" % table).fetchall()
            for row in rows:
                d = dict(row)
                meta = json.loads(d.get("meta") or "{}")
                if meta.get("status") == "draft":
                    d["table"] = table
                    d["kind"] = meta.get("kind", "fact")
                    out.append(d)
        return out

    def all_facts(self) -> list[dict]:
        return self._all("SELECT * FROM facts")

    def all_rules(self) -> list[dict]:
        return self._all("SELECT * FROM rules")

    def all_episodes(self) -> list[dict]:
        return self._all("SELECT * FROM episodes")

    def close(self) -> None:
        with self._lock:
            self.conn.close()
