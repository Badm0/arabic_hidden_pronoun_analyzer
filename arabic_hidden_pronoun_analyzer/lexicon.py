"""Grammar knowledge base loader.

All lists live in data/arabic_lexicon.json so they can be extended without
touching the code. Every word there is written without diacritics and with
unified hamza/alif forms (see `norm`).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, FrozenSet, Tuple

DATA_FILE = Path(__file__).resolve().parent / "data" / "arabic_lexicon.json"

DIACRITICS_RE = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
TATWEEL = "\u0640"

_UNIFY = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ؤ": "و", "ئ": "ي", "ى": "ي"})


def strip_diacritics(text: str) -> str:
    return DIACRITICS_RE.sub("", text).replace(TATWEEL, "")


def norm(text: str) -> str:
    """Diacritic-free, hamza-unified form used for every dictionary lookup."""
    return strip_diacritics(text).translate(_UNIFY).strip()


def strip_conj(word_norm: str) -> Tuple[str, str]:
    """Split a leading conjunction و / ف (only when something is left)."""
    if len(word_norm) > 2 and word_norm[0] in "وف":
        return word_norm[0], word_norm[1:]
    return "", word_norm


class Lexicon:
    def __init__(self, path: Path = DATA_FILE) -> None:
        with path.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)
        self.raw = raw

        self.intransitive: FrozenSet[str] = frozenset(raw["intransitive_verbs"]["items"])
        self.transitive_tafaala: FrozenSet[str] = frozenset(raw["transitive_tafaala"]["items"])

        nw = raw["nawasikh"]
        self.kana: FrozenSet[str] = frozenset(nw["kana"])
        self.kana_after_neg: FrozenSet[str] = frozenset(nw["kana_after_negation"])
        self.kana_after_ma: FrozenSet[str] = frozenset(nw["kana_after_ma"])
        self.muqaraba: FrozenSet[str] = frozenset(nw["muqaraba"])
        self.raja: FrozenSet[str] = frozenset(nw["raja"])
        self.shuruu: FrozenSet[str] = frozenset(nw["shuruu_when_followed_by_present"])

        jv = raw["jamid_verbs"]
        self.praise_verbs: Dict[str, str] = dict(jv["praise"])
        self.exception_verbs: Dict[str, str] = dict(jv["exception"])

        self.asma_afal: Dict[str, dict] = dict(raw["asma_afal"]["items"])

        si = raw["short_imperatives"]
        self.short_imp_masc: Dict[str, str] = dict(si["masc_sing"])
        self.short_imp_forms: Dict[str, list] = dict(si["plural_forms"])
        self.short_imp_ambiguous: FrozenSet[str] = frozenset(si["ambiguous_with_nouns"])

        names = raw["names"]
        self.masc_names_ta: FrozenSet[str] = frozenset(names["masculine_with_ta"])
        self.masc_names: FrozenSet[str] = frozenset(names["masculine"]) | self.masc_names_ta
        self.fem_names: FrozenSet[str] = frozenset(names["feminine"])

        self.adverbs: FrozenSet[str] = frozenset(raw["adverbs"]["items"])

        pt = raw["particles"]
        self.prepositions: FrozenSet[str] = frozenset(pt["prepositions"])
        self.verb_only_before: FrozenSet[str] = frozenset(pt["verb_only_before"])
        self.nawasib: FrozenSet[str] = frozenset(pt["nawasib"])
        self.jawazim: FrozenSet[str] = frozenset(pt["jawazim"])
        self.conditional: FrozenSet[str] = frozenset(pt["conditional_jazm"])
        self.vocative: FrozenSet[str] = frozenset(pt["vocative"])

        self.pronouns: Dict[str, Tuple[str, str, str]] = {k: tuple(v) for k, v in raw["pronouns"].items()}
        self.never_verbs: FrozenSet[str] = frozenset(raw["never_verbs"])


@lru_cache(maxsize=1)
def get_lexicon() -> Lexicon:
    return Lexicon()
