# -*- coding: utf-8 -*-
"""SessionStore 与 AgentController 的会话上下文。

关键约束：会话原文只进 SessionStore，**绝不进 MemoryStore**。
"""
import unittest
from types import SimpleNamespace

from brain.agent_loop import AgentController
from brain.core import ExternalBrain
from brain.session_store import SessionStore


class _Cov:
    def __init__(self, diagnosis="none"):
        self.diagnosis = SimpleNamespace(value=diagnosis)


class _Out:
    def __init__(self, text, kind="answer"):
        self.text = text
        self.kind = kind


class CaptureBrain:
    def __init__(self):
        self.queries = []
        self.engine = SimpleNamespace(state=SimpleNamespace(refreshed=[]))
        self.last_coverage = _Cov("none")

    def think(self, query):
        self.queries.append(query)
        return _Out("答复%d" % len(self.queries))


class TestSessionStore(unittest.TestCase):
    def setUp(self):
        self.s = SessionStore()

    def test_append_and_order(self):
        self.s.append("a", "user", "你好")
        self.s.append("a", "assistant", "在的")
        turns = self.s.history("a")
        self.assertEqual([t.role for t in turns], ["user", "assistant"])
        self.assertEqual([t.content for t in turns], ["你好", "在的"])
        self.assertEqual(self.s.turns("a"), 2)
        self.assertEqual(len(self.s), 2)

    def test_limit_keeps_recent(self):
        for i in range(6):
            self.s.append("a", "user", "q%d" % i)
        self.assertEqual([t.content for t in self.s.history("a", limit=2)],
                         ["q4", "q5"])

    def test_isolation_between_sessions(self):
        self.s.append("a", "user", "A 的话")
        self.s.append("b", "user", "B 的话")
        self.assertEqual([t.content for t in self.s.history("a")], ["A 的话"])
        self.assertEqual(sorted(self.s.sessions()), ["a", "b"])

    def test_clear(self):
        self.s.append("a", "user", "x")
        self.assertEqual(self.s.clear("a"), 1)
        self.assertEqual(self.s.turns("a"), 0)

    def test_as_prompt(self):
        self.assertEqual(self.s.as_prompt("nobody"), "")
        self.s.append("a", "user", "第一个问题")
        self.s.append("a", "assistant", "第一个回答")
        block = self.s.as_prompt("a")
        self.assertIn("【会话历史", block)
        self.assertIn("用户：第一个问题", block)
        self.assertIn("助手：第一个回答", block)

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            self.s.append("", "user", "x")
        with self.assertRaises(ValueError):
            self.s.append("a", "robot", "x")


class TestControllerContext(unittest.TestCase):
    def test_second_turn_carries_history(self):
        b = CaptureBrain()
        s = SessionStore()
        ctl = AgentController(b, sessions=s, log=lambda *_: None)

        ctl.chat("第一个问题")
        self.assertNotIn("【会话历史", b.queries[0])     # 首轮没有历史

        ctl.chat("第二个问题")
        prompt = b.queries[1]
        self.assertIn("【会话历史", prompt)
        self.assertIn("第一个问题", prompt)
        self.assertIn("答复1", prompt)                   # 历史里带上一轮回答
        self.assertIn("【本次问题】\n第二个问题", prompt)

    def test_history_stores_raw_not_decorated(self):
        b = CaptureBrain()
        s = SessionStore()
        ctl = AgentController(b, sessions=s, log=lambda *_: None)
        for q in ("q1", "q2", "q3"):
            ctl.chat(q)
        turns = s.history("default")
        self.assertEqual([t.content for t in turns],
                         ["q1", "答复1", "q2", "答复2", "q3", "答复3"])
        # 历史没有被自我复制：第二次的 prompt 里 q1 只出现一次
        self.assertEqual(b.queries[1].count("q1"), 1)

    def test_history_turns_is_capped(self):
        b = CaptureBrain()
        s = SessionStore()
        ctl = AgentController(b, sessions=s, log=lambda *_: None,
                              history_turns=2)
        for q in ("q1", "q2", "q3", "q4"):
            ctl.chat(q)
        prompt = b.queries[-1]
        self.assertIn("q3", prompt)
        self.assertNotIn("q1", prompt)      # 只带最近 2 条

    def test_context_mode_off(self):
        b = CaptureBrain()
        ctl = AgentController(b, log=lambda *_: None, context_mode="off")
        ctl.chat("q1")
        ctl.chat("q2")
        self.assertNotIn("【会话历史", b.queries[1])

    def test_session_isolation(self):
        b = CaptureBrain()
        ctl = AgentController(b, log=lambda *_: None)
        ctl.chat("会话A的问题", session_id="A")
        ctl.chat("会话B的问题", session_id="B")
        self.assertNotIn("会话A的问题", b.queries[1])
        self.assertIn("会话A的问题", ctl.sessions.history("A")[0].content)


class TestNoPollution(unittest.TestCase):
    """会话绝不写进 MemoryStore —— 这是防污染的硬约束。"""

    def test_chat_does_not_touch_memory_store(self):
        brain = ExternalBrain(db_path=":memory:")
        sessions = SessionStore()
        ctl = AgentController(brain, sessions=sessions, log=lambda *_: None)
        try:
            for q in ("你好", "手续费是多少", "再说一遍"):
                ctl.chat(q)
            self.assertEqual(len(sessions), 6)              # 3 轮问答
            self.assertEqual(len(brain.memory_store), 0)    # 记忆库干净
            self.assertEqual(brain.memory_store.episodes(), [])
        finally:
            brain.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
