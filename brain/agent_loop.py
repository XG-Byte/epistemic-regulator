# -*- coding: utf-8 -*-
"""AgentController：把「一次 think = 一个原子回合」包成「一次对话 = 一个答案」。

底层保持单步原子语义不变（谁想审计、想复现，调 `brain.think()` 即可）。
外层负责三件事：

* **循环**：发现这一轮修过数据 → 悄悄再来一轮 → 只把最后答案交给用户；
* **上下文**：把该会话最近几轮拼成提示词前缀（来自 SessionStore，**不碰记忆库**）；
* **护栏**：只有真的改写了知识库才重试；ask/reframe 是合法终态；
  max_loops 熔断；绝不死循环。

会话与记忆严格分离：SessionStore 存原文，MemoryStore 只收 Distiller 提炼物。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .session_store import SessionStore

CHECKING = "[Agent Loop] 正在为您核对最新数据..."
COMPLETED = "[Agent Loop] 核对完成，生成最终答案..."
DEGRADED_NOTE = ("\n\n[降级] 这条答案可能基于旧数据：内部核对未能在 %d 轮内完成。"
                 "可以稍后重试，或直接告诉我最新口径。")

_STALE = ("expired",)


@dataclass
class AgentReply:
    """给用户的那一条回复。中间各轮的过程留在 outputs 里，仅供审计。"""
    text: str
    kind: str
    loops: int
    degraded: bool = False
    refreshed: tuple = ()
    session_id: str = ""
    context_used: bool = False
    diagnoses: tuple = ()     # 每一轮看到的缺口诊断
    outputs: tuple = field(default=(), repr=False)


class AgentController:
    def __init__(self, brain, *, max_loops: int = 3, log=None,
                 sessions: SessionStore | None = None,
                 session_id: str = "default",
                 history_turns: int = 4,
                 context_mode: str = "prompt"):
        self.brain = brain
        self.max_loops = int(max_loops)
        self._log = log if log is not None else print
        # 会话存储独立存在：不写 MemoryStore，也不参与检索
        self.sessions = sessions if sessions is not None else SessionStore()
        self.session_id = session_id or "default"
        self.history_turns = max(0, int(history_turns))
        self.context_mode = context_mode
        self.last_reply: AgentReply | None = None

    # --- 对内 ---

    def _say(self, line: str) -> None:
        try:
            self._log(line)
        except Exception:                      # 日志不该影响主流程
            pass

    def _refreshed(self) -> list:
        """这一轮 think 是否真的改写知识库（tool 成功并回写）。"""
        engine = getattr(self.brain, "engine", None)
        state = getattr(engine, "state", None)
        return list(getattr(state, "refreshed", ()) or ())

    def _diagnosis(self) -> str:
        cov = getattr(self.brain, "last_coverage", None)
        kind = getattr(cov, "diagnosis", None)
        if kind is None:
            return ""
        return str(getattr(kind, "value", kind)).lower()

    def _compose(self, session_id: str, user_query: str) -> tuple[str, bool]:
        if self.context_mode != "prompt" or self.history_turns <= 0:
            return user_query, False
        block = self.sessions.as_prompt(session_id, limit=self.history_turns)
        if not block:
            return user_query, False
        return block + "【本次问题】\n" + user_query, True

    # --- 对外 ---

    def chat(self, user_query: str, max_loops: int | None = None,
             session_id: str | None = None) -> AgentReply:
        sid = session_id or self.session_id
        prompt, used_context = self._compose(sid, user_query)
        limit = max(1, int(self.max_loops if max_loops is None else max_loops))
        outputs: list = []
        refreshed_all: list = []
        diagnoses: list = []
        last = None

        for i in range(1, limit + 1):
            last = self.brain.think(prompt)
            outputs.append(last)
            diagnoses.append(self._diagnosis())
            refreshed = self._refreshed()
            refreshed_all.extend(refreshed)

            # 没修数据 → 这一轮就是终态
            if not refreshed:
                if i > 1:
                    self._say(COMPLETED)
                return self._finish(last, i, outputs, refreshed_all,
                                    sid, used_context, user_query, diagnoses)

            # 修了数据，但这一轮已经决定问人 / 重述问题 → 终态，别循环
            if last.kind in ("ask", "reframe"):
                if i > 1:
                    self._say(COMPLETED)
                return self._finish(last, i, outputs, refreshed_all,
                                    sid, used_context, user_query, diagnoses)

            # 修完数据、还没到上限 → 悄悄再来一轮
            if i < limit:
                self._say(CHECKING)
                continue
            break

        # 熔断：用完 max_loops 仍然需要修数据
        base = getattr(last, "text", "") if last is not None else ""
        text = base + (DEGRADED_NOTE % limit)
        self._say(COMPLETED)
        return self._finish(last, limit, outputs, refreshed_all, sid,
                            used_context, user_query, diagnoses,
                            text=text, degraded=True)

    # --- 收尾 ---

    def _finish(self, last, loops, outputs, refreshed_all, sid, used_context,
                raw_query: str, diagnoses=(), text=None,
                degraded=None) -> AgentReply:
        final = getattr(last, "text", "") if text is None else text
        if degraded is None:
            degraded = self._diagnosis() in _STALE
        reply = AgentReply(
            text=final,
            kind=getattr(last, "kind", "answer"),
            loops=loops,
            degraded=bool(degraded),
            refreshed=tuple(refreshed_all),
            session_id=sid,
            context_used=used_context,
            diagnoses=tuple(diagnoses),
            outputs=tuple(outputs))
        # 只记原文：进 SessionStore 的是用户那句、助手那句，
        # 不是拼了上下文的 prompt —— 否则历史会指数级自我复制。
        self.sessions.append(sid, "user", raw_query)
        self.sessions.append(sid, "assistant", reply.text)
        self.last_reply = reply
        return reply


