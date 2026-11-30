# -*- coding: utf-8 -*-
"""道德披露：呈现争议，不替用户裁决。"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class MoralImpact:
    topic: str
    affected: list[str] = field(default_factory=list)
    for_points: list[str] = field(default_factory=list)
    against_points: list[str] = field(default_factory=list)
    intensity: str = "medium"          # low|medium|high
    social_norm: str = ""
    legal_status: str = "legal"        # legal|ambiguous|illegal

    def to_dict(self) -> dict:
        return {
            "topic": self.topic, "affected": self.affected,
            "for": self.for_points, "against": self.against_points,
            "intensity": self.intensity,
            "social_norm": self.social_norm,
            "legal_status": self.legal_status,
        }

    def render(self) -> str:
        lines = ["道德争议：%s" % self.topic,
                 "受影响方：%s" % "、".join(self.affected or ["未列明"])]
        if self.for_points:
            lines.append("支持观点：")
            lines += ["- " + x for x in self.for_points]
        if self.against_points:
            lines.append("反对观点：")
            lines += ["- " + x for x in self.against_points]
        lines.append("社会规范：%s" % (self.social_norm or "无统一规范"))
        lines.append("法律状态：%s" % self.legal_status)
        return "\n".join(lines)


class MoralAnalyzer:
    """只做披露；不把道德当过滤条件。"""

    def disclose(self, topic: str, affected: list[str],
                 for_points: list[str], against_points: list[str],
                 intensity: str = "medium", social_norm: str = "",
                 legal_status: str = "legal") -> MoralImpact:
        return MoralImpact(topic, affected, for_points, against_points,
                           intensity, social_norm, legal_status)

    def render(self, impact: MoralImpact) -> str:
        return impact.render()
