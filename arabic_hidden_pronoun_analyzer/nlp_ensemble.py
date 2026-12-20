"""Kept for backward compatibility (app.py / main.py / evaluate.py import from here).

The old three-engine vote (CAMeL + Stanza + word lists) was replaced by one
context-aware engine (engine.py) that uses ALL of CAMeL's readings plus grammar
rules and the knowledge base in data/arabic_lexicon.json.
"""
from engine import HiddenPronounAnalyzer, Row  # noqa: F401

__all__ = ["HiddenPronounAnalyzer", "Row"]
