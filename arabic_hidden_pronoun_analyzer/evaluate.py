"""Accuracy test on the hand-checked gold set (data/gold_source.txt).

Run:  python evaluate.py              (summary on the main gold set)
      python evaluate.py -v           (also prints every mistake)
      python evaluate.py --heldout    (blind set the rules were NOT tuned on)
"""
from __future__ import annotations

import bootstrap  # first run: installs everything automatically

bootstrap.ensure()

import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List

from lexicon import strip_diacritics
from nlp_ensemble import HiddenPronounAnalyzer

ROOT = Path(__file__).resolve().parent
GOLD_TXT = ROOT / "data" / "gold_source.txt"
GOLD_JSON = ROOT / "evaluation_samples.json"

TYPES = {"م": "ماضٍ", "ض": "مضارع", "ا": "أمر", "اف-أمر": "اسم فعل أمر", "اف-مضارع": "اسم فعل مضارع",
         "اف-ماضٍ": "اسم فعل ماضٍ"}
STATUS = {"س": "مستتر", "ت": "متصل", "ظ": "ظاهر", "ف": "منفصل"}
ATTACHED = {"تف": "تاء الفاعل", "نا": "نا الفاعلين", "ال": "ألف الاثنين", "وج": "واو الجماعة",
            "يم": "ياء المخاطبة", "نن": "نون النسوة"}


def parse_gold(path: Path = GOLD_TXT) -> List[Dict[str, Any]]:
    cases: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        text, _, spec = line.partition("||")
        text, spec = text.strip(), spec.strip()
        verbs: List[Dict[str, Any]] = []
        if spec and spec != "-":
            for item in spec.split(";"):
                word, _, rest = item.strip().partition("=")
                role = "فاعل"
                if "@" in rest:
                    rest, role = rest.split("@", 1)
                t, s, v = rest.split("/", 2)
                occ = 1
                if "#" in word:
                    word, occ_s = word.split("#")
                    occ = int(occ_s)
                entry = {"word": word, "occurrence": occ, "verb_type": TYPES[t], "subject_status": STATUS.get(s, "?"),
                         "pronoun": "", "attached_subject": "", "explicit_subject": "", "subject_role": role,
                         "ambiguous": v == "?" or s == "?"}
                if v != "?":
                    if s == "س":
                        entry["pronoun"] = v
                    elif s == "ت":
                        entry["attached_subject"] = ATTACHED[v]
                    else:
                        entry["explicit_subject"] = v
                verbs.append(entry)
        cases.append({"text": text, "verbs": verbs})
    return cases


def _bare(x: str) -> str:
    return strip_diacritics(x or "").strip()


def main() -> int:
    verbose = "-v" in sys.argv
    heldout = "--heldout" in sys.argv
    gold_path = ROOT / "data" / ("gold_heldout.txt" if heldout else ("gold_blind2.txt" if "--blind2" in sys.argv else "gold_source.txt"))
    heldout = heldout or "--blind2" in sys.argv
    cases = parse_gold(gold_path)
    if not heldout:
        GOLD_JSON.write_text(json.dumps(cases, ensure_ascii=False, indent=1), encoding="utf-8")
    analyzer = HiddenPronounAnalyzer()
    if not analyzer.available():
        print("CAMeL Tools is not available.")
        return 1

    tok_total = tok_ok = 0
    tp = fp = fn = 0
    n_gold = 0
    score = {"verb_type": 0, "subject_status": 0, "subject": 0, "subject_role": 0, "strict": 0}
    n_unamb = 0
    mistakes: List[str] = []

    for case in cases:
        rows = [asdict(r) for r in analyzer.analyze(case["text"])]
        gold_by_pos: Dict[int, Dict[str, Any]] = {}
        for g in case["verbs"]:
            seen = 0
            for idx, r in enumerate(rows):
                if _bare(r["word"]) == _bare(g["word"]):
                    seen += 1
                    if seen == g["occurrence"]:
                        gold_by_pos[idx] = g
                        break
            else:
                mistakes.append(f"[gold word not found] {case['text']} :: {g['word']}")
        for idx, r in enumerate(rows):
            predicted = r["subject_status"] not in ("لا فعل", "")
            tok_total += 1
            g = gold_by_pos.get(idx)
            if g is None:
                if predicted:
                    fp += 1
                    mistakes.append(f"[not a verb, but marked] {case['text']} :: {r['word']} -> {r['verb_type']}")
                else:
                    tok_ok += 1
                continue
            n_gold += 1
            if not predicted:
                fn += 1
                mistakes.append(f"[verb missed] {case['text']} :: {r['word']}")
                continue
            tp += 1
            tok_ok += 1
            ok_type = r["verb_type"] == g["verb_type"]
            score["verb_type"] += ok_type
            if g["ambiguous"]:
                if not ok_type:
                    mistakes.append(f"[type] {case['text']} :: {r['word']} got {r['verb_type']} want {g['verb_type']}")
                continue
            n_unamb += 1
            ok_status = r["subject_status"] == g["subject_status"]
            if g["subject_status"] == "مستتر":
                ok_subj = ok_status and r["pronoun"] == g["pronoun"]
            elif g["subject_status"] == "متصل":
                ok_subj = ok_status and r["attached_subject"] == g["attached_subject"]
            else:
                ok_subj = ok_status and _bare(r["explicit_subject"]) == _bare(g["explicit_subject"])
            ok_role = r["subject_role"] == g["subject_role"]
            score["subject_status"] += ok_status
            score["subject"] += ok_subj
            score["subject_role"] += ok_role
            strict = ok_type and ok_status and ok_subj and ok_role
            score["strict"] += strict
            if not strict:
                got = f"{r['verb_type']}/{r['subject_status']}/{r['pronoun'] if r['subject_status']=='مستتر' else r['attached_subject'] or r['explicit_subject']}@{r['subject_role']}"
                want = f"{g['verb_type']}/{g['subject_status']}/{g['pronoun'] or g['attached_subject'] or g['explicit_subject']}@{g['subject_role']}"
                mistakes.append(f"[analysis] {case['text']} :: {r['word']}  got {got}  want {want}")

    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    found = max(tp, 1)
    print(f"Gold file: {gold_path.name}   sentences: {len(cases)}   tokens: {tok_total}   gold verbs: {n_gold}")
    print(f"Token accuracy (verb / not verb) : {100 * tok_ok / max(tok_total, 1):6.2f}%")
    print(f"Verb detection  precision        : {100 * prec:6.2f}%")
    print(f"Verb detection  recall           : {100 * rec:6.2f}%")
    print(f"Verb detection  F1               : {100 * f1:6.2f}%")
    print(f"Verb type (ماضٍ/مضارع/أمر)         : {100 * score['verb_type'] / found:6.2f}%")
    print(f"--- on {n_unamb} verbs whose subject the sentence decides ---")
    print(f"Subject status (ظاهر/متصل/مستتر)  : {100 * score['subject_status'] / max(n_unamb, 1):6.2f}%")
    print(f"Exact subject (which pronoun/word): {100 * score['subject'] / max(n_unamb, 1):6.2f}%")
    print(f"Subject role (فاعل/نائب/اسم كان)  : {100 * score['subject_role'] / max(n_unamb, 1):6.2f}%")
    print(f"Strict (everything correct)       : {100 * score['strict'] / max(n_unamb, 1):6.2f}%")
    if mistakes:
        print(f"\n{len(mistakes)} mistake(s)." + ("" if verbose else "  Run with -v to list them."))
        if verbose:
            for m in mistakes:
                print("  " + m)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
