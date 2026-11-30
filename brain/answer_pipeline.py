# -*- coding: utf-8 -*-
"""端到端回答管线：模型无关，输出 reframe / ask / answer + 发散选项。"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class PipelineResult:
    kind: str
    text: str
    questions: list[dict] = field(default_factory=list)
    options: list[dict] = field(default_factory=list)
    reframe: dict | None = None
    cost: float = 0.0
    knowledge: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "kind": self.kind, "text": self.text,
            "questions": self.questions, "options": self.options,
            "reframe": self.reframe, "cost": self.cost,
            "knowledge": self.knowledge,
        }


class AnswerPipeline:
    def __init__(self, brain, generator=None):
        self.brain = brain
        self.generator = generator or brain.instantiator

    def learn(self, task: str, answer: str, feedback: str,
              kind: str = "correction"):
        return self.brain.learn_feedback(task, answer, feedback, kind)

    def run(self, task: str, task_id: str | None = None) -> PipelineResult:
        out = self.brain.think(task, task_id=task_id)
        if out.kind == "reframe":
            return PipelineResult("reframe", out.text,
                                  reframe=out.reframe, cost=out.cost)
        if out.kind == "ask":
            return PipelineResult("ask", out.text, questions=out.choices,
                                  cost=out.cost)

        roots = getattr(self.brain, "last_roots", [])
        hits = self.brain.memory.search(task, k=3)
        options = self.brain.instantiate_options(task, hits)
        return PipelineResult(
            "answer", out.text,
            options=[o.__dict__ for o in options],
            cost=out.cost, knowledge=hits)
