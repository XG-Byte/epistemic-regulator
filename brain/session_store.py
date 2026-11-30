# -*- coding: utf-8 -*-
"""会话存储：只存「这一轮说了什么」，和记忆库彻底分开。

三条硬约束：

1. **不写 MemoryStore**。会话是原文，记忆是提炼物 —— 只有 Distiller 提炼后的
   事实/规则才配进 MemoryStore。任何把聊天原文写进记忆的做法，都是在给
   未来某次检索埋雷（用户随口一句吐槽会变成「事实」）。
2. **不参与检索**。SessionStore 不进覆盖率、不进检索门，它只服务于
   AgentController 拼接上下文。
3. **按会话隔离**。不同 session_id 互不可见；同一 brain 可以服务多个会话。
"""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass

ROLES = ("user", "assistant", "system")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS turns (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role       TEXT NOT NULL,
    content    TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_turns_session ON turns(session_id, id);
"""


@dataclass(frozen=True)
class Turn:
    session_id: str
    index: int          # 该会话内第几条（从 0 起）
    role: str
    content: str
    created_at: float


class SessionStore:
    """轻量会话存储。默认 :memory:；传路径即可跨进程续聊。"""

    PROMPT_HEADER = "【会话历史（仅供解析指代，不要当作本次任务本身）】"
    PROMPT_FOOTER = "【本次问题】"

    def __init__(self, path: str = ":memory:"):
        self.path = path
        self._con = sqlite3.connect(path, check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._con.executescript(_SCHEMA)

    # --- 写 ---

    def append(self, session_id: str, role: str, content: str) -> int:
        session_id = str(session_id or "").strip()
        if not session_id:
            raise ValueError("session_id 不能为空")
        if role not in ROLES:
            raise ValueError("role 必须是 %s" % (ROLES,))
        cur = self._con.execute(
            "INSERT INTO turns(session_id, role, content, created_at) "
            "VALUES (?,?,?,?)",
            (session_id, role, str(content), time.time()))
        self._con.commit()
        return int(cur.lastrowid)

    def clear(self, session_id: str) -> int:
        cur = self._con.execute(
            "DELETE FROM turns WHERE session_id=?", (session_id,))
        self._con.commit()
        return int(cur.rowcount)

    # --- 读 ---

    def history(self, session_id: str, limit: int = 0) -> list[Turn]:
        """按时间正序；limit>0 时只取最近 limit 条。"""
        if limit and limit > 0:
            rows = self._con.execute(
                "SELECT * FROM turns WHERE session_id=? "
                "ORDER BY id DESC LIMIT ?", (session_id, int(limit))).fetchall()
            rows = list(reversed(rows))
        else:
            rows = self._con.execute(
                "SELECT * FROM turns WHERE session_id=? ORDER BY id",
                (session_id,)).fetchall()
        out = []
        for i, r in enumerate(rows):
            out.append(Turn(r["session_id"], i, r["role"], r["content"],
                            r["created_at"]))
        return out

    def turns(self, session_id: str) -> int:
        return int(self._con.execute(
            "SELECT COUNT(*) FROM turns WHERE session_id=?",
            (session_id,)).fetchone()[0])

    def sessions(self) -> list[str]:
        rows = self._con.execute(
            "SELECT DISTINCT session_id FROM turns ORDER BY session_id").fetchall()
        return [r["session_id"] for r in rows]

    def __len__(self) -> int:
        return int(self._con.execute(
            "SELECT COUNT(*) FROM turns").fetchone()[0])

    # --- 拼上下文 ---

    def as_prompt(self, session_id: str, limit: int = 4,
                  max_chars: int = 900, turn_chars: int = 160) -> str:
        """把最近几轮拼成提示词前缀；没有历史时返回空串。"""
        turns = self.history(session_id, limit=limit)
        if not turns:
            return ""
        lines = [self.PROMPT_HEADER]
        for t in turns:
            who = "用户" if t.role == "user" else (
                "助手" if t.role == "assistant" else "系统")
            text = t.content.strip().replace("\n", " ")
            if len(text) > turn_chars:
                text = text[:turn_chars] + "…"
            lines.append("%s：%s" % (who, text))
        block = "\n".join(lines)
        if len(block) > max_chars:
            block = block[:max_chars] + "\n…（更早的对话已截断）"
        return block + "\n"

    def close(self) -> None:
        self._con.close()
