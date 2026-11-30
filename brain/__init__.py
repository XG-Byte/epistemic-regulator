# -*- coding: utf-8 -*-
"""外置大脑：本地持久层 + 决策/输出骨架。"""
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
