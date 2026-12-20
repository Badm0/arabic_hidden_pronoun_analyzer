"""Context-aware Arabic verb / subject analyzer (محرك تحليل الفاعل).

How it works, in short:
  1. CAMeL Tools gives EVERY possible morphological reading of each word
     (not only the top one) with a frequency score.
  2. If the user typed diacritics, readings that contradict them are removed
     (ذهبتُ ≠ ذهبتْ).
  3. Readings CAMeL does not know are added by rule: imperatives (اكتبوا،
     ادعُ، قم ...), أسماء الأفعال, فعل التعجب, نعم/بئس, عسى ...
  4. The sentence context re-ranks the readings: particles before the word
     (في ← اسم، لم ← فعل مضارع)، a pronoun or noun before the verb, a noun
     after the verb that can be its subject, agreement in gender/number,
     transitivity, rationality (عاقل/غير عاقل), vocative, question mark...
  5. The subject is then classified the way grammar books do:
       اسم ظاهر  |  ضمير متصل بارز (تاء الفاعل، نا، ألف الاثنين، واو الجماعة،
       ياء المخاطبة، نون النسوة)  |  ضمير مستتر وجوباً / جوازاً
     with special roles for المبني للمجهول (نائب فاعل) and الأفعال الناسخة
     (اسم كان ...), and a full إعراب sentence is produced.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from irab import OBJECT_PRON_NAMES, attached_subject, subject_irab, verb_irab
from lexicon import get_lexicon, norm, strip_conj, strip_diacritics
from utils import ensure_cameltools_data

# ----------------------------------------------------------------------------
# constants
# ----------------------------------------------------------------------------
FATHA, DAMMA, KASRA, SUKUN, SHADDA = "\u064E", "\u064F", "\u0650", "\u0652", "\u0651"
FATHATAN, DAMMATAN, KASRATAN = "\u064B", "\u064C", "\u064D"
VOWELS = {FATHA, DAMMA, KASRA, FATHATAN, DAMMATAN, KASRATAN}
ALL_MARKS = VOWELS | {SUKUN, SHADDA}

WORD_RE = re.compile(r"[\u0621-\u063A\u0641-\u064A\u0671-\u06D3\u064B-\u0652\u0670\u0640]+|[A-Za-z0-9]+|[^\s]")
SENTENCE_END = set(".!؟?؛;\n")
QUESTION = set("؟?")

PRONOUN_LABEL = {
    ("1", "", "S"): "أنا", ("1", "", "P"): "نحن",
    ("2", "MASC", "S"): "أنتَ", ("2", "FEM", "S"): "أنتِ", ("2", "", "D"): "أنتما",
    ("2", "MASC", "P"): "أنتم", ("2", "FEM", "P"): "أنتنّ",
    ("3", "MASC", "S"): "هو", ("3", "FEM", "S"): "هي", ("3", "MASC", "D"): "هما", ("3", "FEM", "D"): "هما",
    ("3", "MASC", "P"): "هم", ("3", "FEM", "P"): "هنّ",
}
TENSE_LABEL = {"p": "ماضٍ", "i": "مضارع", "c": "أمر"}

NONE = "لا يوجد"

# verbs whose object is very often لفظ الجلالة (so الله after them is not the subject)
ALLAH_OBJECT_VERBS = {"استغفر", "اتقي", "عبد", "ذكر", "حمد", "شكر", "سبح", "دعا", "اطاع", "عصي", "خشي",
                      "خاف", "رجا", "سال", "احب", "اتبع", "نسي", "عرف", "كبر", "وحد", "قدس", "مجد", "توكل"}

# passives that are much more frequent than their active twin even without diacritics
COMMON_PASSIVES = {"قيل", "يقال", "ولد", "توفي", "يتوفي", "سئل", "اصيب", "عني", "يعني_"}

TARF_MUDAF = {"فوق", "تحت", "امام", "خلف", "وراء", "بين", "عند", "لدي", "قبل", "بعد", "حول", "دون", "مع", "يمين",
              "يسار", "حين", "صباح", "مساء", "يوم", "ساعة", "لحظة"}
TIME_NOUNS = {"صباح", "مساء", "يوم", "ليلة", "ساعة", "اسبوع", "شهر", "عام", "سنة", "وقت", "حين", "لحظة", "دقيقة",
              "صباحا", "مساء", "يوما", "عام", "ليل", "نهار", "اليوم", "الوقت", "الليل", "النهار"}

PREFIX_PARTICLES_SKIP = {"بد", "لابد", "قد", "لقد", "لا", "لم", "لن", "سوف", "ما", "لما", "ثم", "كي", "لكي", "ان", "اذا", "اذ",
                         "حين", "عندما", "كلما", "ربما", "طالما", "انما", "حتي"}


def _gen(g: str) -> str:
    return {"m": "MASC", "f": "FEM"}.get(g, "")


def _num(n: str) -> str:
    return {"s": "S", "d": "D", "p": "P"}.get(n, "")


# ----------------------------------------------------------------------------
# data classes
# ----------------------------------------------------------------------------
@dataclass
class Reading:
    asp: str          # p ماضٍ | i مضارع | c أمر
    per: str
    gen: str
    num: str
    vox: str          # a معلوم | p مجهول
    enc: str          # enclitic object pronoun (CAMeL enc0) or "0"
    lex: str
    root: str
    diac: str
    bw: str
    stemcat: str
    prc: Tuple[str, str, str]
    score: float
    source: str = "camel"
    note: str = ""
    ctx: float = 0.0
    why: List[str] = field(default_factory=list)
    alt_lex: set = field(default_factory=set)   # other lemmas with the same form

    @property
    def key(self) -> tuple:
        return (self.asp, self.per, self.gen, self.num, self.vox, self.enc)

    @property
    def pron(self) -> str:
        return PRONOUN_LABEL.get((self.per, self.gen, self.num), "")

    @property
    def lex_norm(self) -> str:
        return norm(self.lex)


@dataclass
class Tok:
    i: int
    raw: str
    bare: str
    n: str
    conj: str
    core: str
    has_diac: bool
    sent: int
    clause: int
    q_clause: bool = False
    next_al: bool = False        # the next word starts with «ال» (for تاء التأنيث المكسورة)
    diac_decided: bool = False   # the user's diacritics removed some person readings
    excl_sent: bool = False
    analyses: list = field(default_factory=list)   # [(score, analysis)]
    verbs: List[Reading] = field(default_factory=list)
    nouns: list = field(default_factory=list)      # [(score, analysis)]
    is_verb: bool = False
    special: str = ""                              # ism_fiil / taajjub / praise / asa / except
    chosen: Optional[Reading] = None
    vscore: float = 0.0
    nscore: float = 0.0

    @property
    def best_noun(self) -> Optional[dict]:
        return self.nouns[0][1] if self.nouns else None


@dataclass
class Row:
    word: str
    is_verb: bool
    verb_type: str = ""
    morph_pronoun: str = NONE
    subject_status: str = "لا فعل"
    explicit_subject: str = ""
    pronoun: str = NONE
    confidence: float = 0.0
    category: str = "ليس فعلاً"
    voice: str = ""
    verb_kind: str = ""
    subject_role: str = ""
    subject_form: str = ""
    hidden_type: str = ""
    attached_subject: str = ""
    suffix_note: str = ""
    object_pronoun: str = ""
    mood: str = ""
    antecedent: str = ""
    irab: str = ""
    subject_irab: str = ""
    diacritized: str = ""
    lemma: str = ""
    root: str = ""
    reasons: List[str] = field(default_factory=list)
    alternatives: List[str] = field(default_factory=list)


# ----------------------------------------------------------------------------
# diacritics helpers
# ----------------------------------------------------------------------------
def _letters(word: str) -> List[Tuple[str, set]]:
    out: List[Tuple[str, set]] = []
    for ch in word:
        if ch in ALL_MARKS or ch == "\u0670":
            if out:
                out[-1][1].add(ch)
            continue
        if ch == "\u0640":
            continue
        out.append((norm(ch) or ch, set()))
    return out


def diac_compatible(user_word: str, candidate: str) -> bool:
    """True unless the user's diacritics contradict the candidate's."""
    a, b = _letters(user_word), _letters(candidate)
    if len(a) != len(b):
        # proclitics / dropped alif make alignment unsafe: compare from the end
        if not a or not b:
            return True
        k = min(len(a), len(b))
        a, b = a[-k:], b[-k:]
    for (la, da), (lb, db) in zip(a, b):
        if la != lb:
            return True  # alignment broken -> do not judge
        va = da & VOWELS
        vb = db & VOWELS
        if va and vb and not (va & vb):
            # tanween vs plain vowel of the same family is still compatible
            fam = {FATHA: "a", FATHATAN: "a", DAMMA: "u", DAMMATAN: "u", KASRA: "i", KASRATAN: "i"}
            if {fam[x] for x in va} != {fam[x] for x in vb}:
                return False
        if SUKUN in da and vb:
            return False
        if va and SUKUN in db:
            return False
    return True


def diac_unconfirmed(user_word: str, candidate: str) -> int:
    """How many of the user's marks (inside the word) the candidate leaves unspecified.

    ضربْنا: the verb ضَرَبْنا confirms the sukun on ب, the noun ضَرْبنا says nothing about it.
    The last letter is skipped (CAMeL leaves the case / mood ending open)."""
    a, b = _letters(user_word), _letters(candidate)
    if len(a) != len(b) or len(a) < 2:
        return 0
    miss = 0
    for (la, da), (lb, db) in list(zip(a, b))[:-1]:
        marks = da & (VOWELS | {SUKUN})
        if not marks or la != lb:
            continue
        if not (db & (VOWELS | {SUKUN})):
            miss += 1
    return miss


def _drop_letters(raw: str, k: int) -> str:
    """Remove the first k letters (with their diacritics) – e.g. the و / س / ل proclitics."""
    out = raw
    for _ in range(k):
        out = out[1:]
        while out and (out[0] in ALL_MARKS or out[0] == "\u0670"):
            out = out[1:]
    return out


def _final_case_mark(raw: str) -> str:
    """nom/acc/gen from the user's own diacritic on the last letter."""
    letters = _letters(raw)
    if not letters:
        return ""
    marks = letters[-1][1]
    if len(letters) >= 2 and letters[-1][0] == "ا" and not marks:
        marks = letters[-2][1]  # كتاباً
    if marks & {DAMMA, DAMMATAN}:
        return "nom"
    if marks & {FATHA, FATHATAN}:
        return "acc"
    if marks & {KASRA, KASRATAN}:
        return "gen"
    return ""


# ----------------------------------------------------------------------------
# CAMeL backend
# ----------------------------------------------------------------------------
class CamelBackend:
    def __init__(self) -> None:
        self.mle = None
        self._cache: Dict[str, list] = {}
        try:
            ensure_cameltools_data()
            from camel_tools.disambig.mle import MLEDisambiguator  # type: ignore

            self.mle = MLEDisambiguator.pretrained(top=1000)
        except Exception:
            self.mle = None

    def available(self) -> bool:
        return self.mle is not None

    def analyses(self, bare: str) -> list:
        if not self.mle or not bare:
            return []
        if bare not in self._cache:
            try:
                res = self.mle.disambiguate([bare])[0]
                self._cache[bare] = [(float(sa.score), sa.analysis) for sa in res.analyses]
            except Exception:
                self._cache[bare] = []
        return self._cache[bare]


def _reading_from(a: dict, score: float) -> Optional[Reading]:
    if a.get("pos") != "verb":
        return None
    asp = a.get("asp", "")
    if asp not in ("p", "i", "c"):
        return None
    per = a.get("per", "") if a.get("per") in ("1", "2", "3") else ""
    gen, num = _gen(a.get("gen", "")), _num(a.get("num", ""))
    if per == "1" or (per == "2" and num == "D"):
        gen = ""
    if not per or not num:
        return None
    return Reading(
        asp=asp, per=per, gen=gen, num=num,
        vox="p" if a.get("vox") == "p" else "a",
        enc=a.get("enc0", "0") or "0",
        lex=a.get("lex", ""), root=a.get("root", ""), diac=a.get("diac", ""), bw=a.get("bw", ""),
        stemcat=a.get("stemcat", ""),
        prc=(a.get("prc0", "0"), a.get("prc1", "0"), a.get("prc2", "0")),
        score=score,
    )


# ----------------------------------------------------------------------------
# the analyzer
# ----------------------------------------------------------------------------
class HiddenPronounAnalyzer:
    """Public entry point (same name as the old class so app/main keep working)."""

    _ENCLITICS = [("هما", "3d_dobj"), ("هم", "3mp_dobj"), ("هن", "3fp_dobj"), ("ها", "3fs_dobj"),
                  ("ني", "1s_dobj"), ("نا", "1p_dobj"), ("ه", "3ms_dobj")]

    def __init__(self) -> None:
        self.lex = get_lexicon()
        self.camel = CamelBackend()
        self.mle = self.camel.mle  # kept for app.py compatibility

    def available(self) -> bool:
        return self.camel.available()

    # ------------------------------------------------------------------ tokens
    def _tokenize(self, text: str) -> List[Tok]:
        toks: List[Tok] = []
        sent = clause = 0
        pieces = WORD_RE.findall(text.replace("\u0640", ""))
        pending: List[Tok] = []
        for piece in pieces:
            if len(piece) == 1 and not re.match(r"[\u0621-\u064A\u0671-\u06D3A-Za-z0-9]", piece):
                # punctuation: closes the current clause (and sentence)
                if piece in QUESTION:
                    for t in pending:
                        t.q_clause = True
                if piece == "!":
                    for t in toks:
                        if t.sent == sent:
                            t.excl_sent = True
                clause += 1
                if piece in SENTENCE_END:
                    sent += 1
                pending = []
                continue
            bare = strip_diacritics(piece)
            if not bare:
                continue
            n = norm(piece)
            conj, core = strip_conj(n)
            t = Tok(i=len(toks), raw=piece, bare=bare, n=n, conj=conj, core=core,
                    has_diac=bare != piece.replace("\u0640", ""), sent=sent, clause=clause)
            toks.append(t)
            pending.append(t)
        return toks

    # --------------------------------------------------------------- helpers
    def _prev(self, toks: List[Tok], i: int, same_clause: bool = True) -> Optional[Tok]:
        if i <= 0:
            return None
        p = toks[i - 1]
        if same_clause and p.clause != toks[i].clause:
            return None
        return p

    def _next(self, toks: List[Tok], i: int, same_clause: bool = True) -> Optional[Tok]:
        if i + 1 >= len(toks):
            return None
        nx = toks[i + 1]
        if same_clause and nx.clause != toks[i].clause:
            return None
        return nx

    def _is_prep(self, t: Optional[Tok]) -> bool:
        return bool(t) and (t.n in self.lex.prepositions or t.core in self.lex.prepositions)

    def _has_prep_proclitic(self, t: Tok) -> bool:
        a = t.best_noun
        return bool(a) and a.get("prc1", "0") not in ("0", "na", "") and a.get("prc1", "").endswith("_prep")

    def _noun_like(self, t: Optional[Tok]) -> bool:
        if t is None or t.is_verb or t.special:
            return False
        a = t.best_noun
        return bool(a) and a.get("pos") in ("noun", "noun_prop", "noun_quant", "noun_num", "adj")

    def _rational(self, t: Tok, a: dict) -> bool:
        if t.core in self.lex.masc_names or t.core in self.lex.fem_names or t.n in self.lex.fem_names:
            return True
        if norm(a.get("lex", "")) == "الله":
            return True
        if a.get("rat") in ("r", "y"):
            return True
        # صفة معرّفة (المسلم، المؤمن): عاقلة إذا كان أحد تحليلاتها الاسمية عاقلاً
        return a.get("pos") == "adj" and any(x.get("rat") in ("r", "y") for _s, x in t.nouns[:8])

    def _noun_gender(self, t: Tok, a: dict) -> Tuple[str, str, bool]:
        """(gender, number, broken_plural) of a candidate subject noun."""
        g, nmb = a.get("gen", ""), a.get("num", "")
        broken = nmb == "p" and a.get("form_num") == "s"
        if t.core in self.lex.masc_names:
            g = "m"
        elif t.core in self.lex.fem_names:
            g = "f"
        if g not in ("m", "f"):
            g = "f" if t.core.endswith("ة") and t.core not in self.lex.masc_names else "m"
        return g, nmb or "s", broken

    def _agrees(self, r: Reading, t: Tok, a: dict) -> bool:
        if r.per != "3" or r.num != "S":
            return False
        g, nmb, broken = self._noun_gender(t, a)
        if r.gen == "MASC":
            return g == "m" or (nmb == "p" and broken)
        return g == "f" or (nmb == "p" and (broken or not self._rational(t, a)))

    def _topic_agrees(self, r: Reading, t: Tok, a: dict) -> bool:
        """Agreement of a verb with a noun/pronoun that PRECEDES it (مبتدأ / مرجع)."""
        if r.per != "3":
            return False
        g, nmb, broken = self._noun_gender(t, a)
        human = self._rational(t, a)
        if nmb == "s":
            return r.num == "S" and ((r.gen == "MASC") == (g == "m"))
        if nmb == "d":
            return r.num == "D" and ((r.gen == "MASC") == (g == "m"))
        if not human:
            return (r.num == "S" and r.gen == "FEM") or (r.num == "P" and r.gen == "FEM")
        return r.num == "P" and ((r.gen == "MASC") == (g == "m"))

    def _intransitive(self, r: Reading) -> bool:
        ln = r.lex_norm
        if ln in self.lex.intransitive or any(x in self.lex.intransitive for x in r.alt_lex):
            return True
        if "_intr" in r.stemcat:
            return True
        lex = r.lex
        if ln.startswith("ان") and lex[:2] in ("ٱِ", "اِ") and len(ln) == 5:  # انفعل
            return True
        if ln.startswith("ت") and len(ln) in (4, 5) and ln not in self.lex.transitive_tafaala:  # تفعّل / تفاعل
            if SHADDA in lex or (len(ln) == 5 and ln[2] == "ا"):
                return True
        base = strip_diacritics(lex)
        if len(base) == 3 and len(lex) >= 4:
            letters = _letters(lex)
            if len(letters) == 3 and DAMMA in letters[1][1]:  # فَعُلَ: كَرُمَ، حَسُنَ
                return True
        return False

    # ------------------------------------------------------- candidate sets
    def _collect(self, t: Tok) -> None:
        raw_an = self.camel.analyses(t.bare)
        an = raw_an
        if t.has_diac:
            user_last = _letters(t.raw)[-1][1] if _letters(t.raw) else set()

            def cand_diac(a: dict) -> str:
                d = a.get("diac", "")
                bw = a.get("bw", "")
                if a.get("pos") == "verb" and bw.endswith("PVSUFF_SUBJ:3FS") and d.endswith("ت"):
                    # تاء التأنيث ساكنة، وتُكسر فقط لالتقاء الساكنين إذا جاء بعدها «ال»: ذهبتِ الطالبةُ
                    d += KASRA if (KASRA in user_last and t.next_al) else SUKUN
                return d
            filt = [(s * (0.4 ** diac_unconfirmed(t.raw, cand_diac(a))), a)
                    for (s, a) in raw_an if diac_compatible(t.raw, cand_diac(a))]
            if filt:
                top = max(x for x, _a in filt) or 1.0
                an = [(x / top, a) for x, a in filt]  # re-normalise after filtering
                t.diac_decided = len({(a.get("per"), a.get("gen"), a.get("num")) for _x, a in filt
                                      if a.get("pos") == "verb"}) < len({(a.get("per"), a.get("gen"), a.get("num"))
                                                                         for _x, a in raw_an if a.get("pos") == "verb"})
        # the user wrote ه or ة explicitly: readings that swap them are unlikely
        last = t.bare[-1:]
        if last in ("ه", "ة"):
            adj = []
            for s_, a in an:
                d_last = strip_diacritics(a.get("diac", ""))[-1:]
                if d_last in ("ه", "ة") and d_last != last:
                    s_ *= 0.3
                adj.append((s_, a))
            an = adj
        # the user wrote a hamza explicitly (أقرأ، يقرأ): readings without it there are unlikely
        if any(ch in "أإؤئ" for ch in t.bare[1:]):
            adj = []
            for s_, a in an:
                d = strip_diacritics(a.get("diac", ""))
                if len(d) == len(t.bare) and any(u in "أإؤئ" and u != v for u, v in zip(t.bare, d)):
                    s_ *= 0.3
                adj.append((s_, a))
            an = adj
        t.analyses = an
        nouns, verbs = [], []
        for s, a in an:
            r = _reading_from(a, s)
            if r is not None:
                verbs.append(r)
            elif a.get("pos") != "verb":
                nouns.append((s, a))
        nouns.sort(key=lambda x: -x[0])
        t.nouns = nouns
        t.verbs = verbs
        self._add_marked_passive(t, raw_an)
        # is the first و/ف a conjunction or a root letter (وجد، فاز)? ask the best analysis
        if t.conj and an:
            top = max(an, key=lambda x: x[0])[1]
            if not str(top.get("prc2", "0")).startswith(("wa_", "fa_")):
                t.conj, t.core = "", t.n

    def _add_marked_passive(self, t: Tok, raw_an: list) -> None:
        """فُعِلَ / أُفْعِلَ: the diacritics show a passive past that the dictionary lacks (أُكرِمَ الضيفُ)."""
        def fits(r: Reading) -> bool:
            d = r.diac + (SUKUN if r.per == "3" and r.gen == "FEM" and r.num == "S" and r.diac.endswith("ت") else "")
            return diac_compatible(t.raw, d)
        if not t.has_diac or any(r.asp == "p" and r.vox == "p" and fits(r) for r in t.verbs):
            return
        lets = _letters(t.raw[len(t.conj):] if t.conj and t.raw.startswith(t.conj) else t.raw)
        if len(lets) < 3 or DAMMA not in lets[0][1]:
            return
        fem = lets[-1][0] == "ت" and SUKUN in lets[-1][1] and len(lets) >= 4
        stem = lets[:-1] if fem else lets
        if not (KASRA in stem[-2][1] and (FATHA in stem[-1][1] or not stem[-1][1])):
            return
        for sc, a in raw_an:
            if a.get("pos") == "verb" and a.get("asp") == "p" and a.get("per") == "3" and a.get("num") == "s" \
                    and (a.get("gen") == "f") == fem and a.get("enc0", "0") in ("0", ""):
                r = _reading_from(a, 1.0)
                if r is None:
                    continue
                r.vox = "p"
                r.source = "rule"
                r.note = "التشكيل على وزن «فُعِلَ» يدلّ على المبني للمجهول"
                # keep only readings that agree with what the user wrote
                t.verbs = [x for x in t.verbs if fits(x)] + [r]
                t.nouns = [(sc2 * 0.2, a2) for sc2, a2 in t.nouns if not diac_compatible(t.raw, a2.get("diac", ""))] + \
                          [(sc2, a2) for sc2, a2 in t.nouns if diac_compatible(t.raw, a2.get("diac", ""))]
                t.nouns.sort(key=lambda x: -x[0])
                t.diac_decided = True
                t.marked_passive = True
                return

    def _present_analyses(self, present: str) -> list:
        return [a for _s, a in self.camel.analyses(present) if a.get("pos") == "verb" and a.get("asp") == "i"
                and a.get("per") == "2" and a.get("vox") != "p"]

    def _imperative_readings(self, t: Tok) -> List[Reading]:
        """Imperatives CAMeL does not generate: derived from the matching 2nd-person present."""
        out: List[Reading] = []
        first_char = t.bare[len(t.conj):][:1] if t.conj else t.bare[:1]
        bare_alif = first_char == "ا"
        hamza_alif = first_char in ("أ", "إ")
        # keep the user's hamza (اقرئي ← تقرئين) but unify the first alif
        word = t.bare[len(t.conj):] if t.conj else t.bare
        word = (norm(word[:1]) + word[1:].replace("ى", "ي")) if word else word
        stems = [(word, "0")]
        if word != t.core:
            stems.append((t.core, "0"))
        for base in list({word, t.core}):
            for enc, tag in self._ENCLITICS:
                if base.endswith(enc) and len(base) - len(enc) >= 2:
                    stems.append((base[: -len(enc)], tag))

        def make(per_gen_num, lex, root, prior, enc, note, stemcat=""):
            g, nm = per_gen_num
            return Reading(asp="c", per="2", gen=g, num=nm, vox="a", enc=enc, lex=lex, root=root,
                           diac="", bw="CV(rule)", stemcat=stemcat, prc=("0", "0", t.conj and f"{t.conj}_conj" or "0"),
                           score=prior, source="rule", note=note)

        forms = {"2MS": ("MASC", "S"), "2FS": ("FEM", "S"), "2D": ("", "D"), "2MP": ("MASC", "P"), "2FP": ("FEM", "P")}
        for stem, enc in stems:
            # 1) lexicon of short / irregular imperatives
            if stem in self.lex.short_imp_masc:
                prior = 0.55 if stem in self.lex.short_imp_ambiguous else 1.15
                past = self.lex.short_imp_masc[stem]
                out.append(make(forms["2MS"], past, "", prior, enc, "من قائمة أفعال الأمر القصيرة/الشاذة"))
            if stem in self.lex.short_imp_forms:
                past, code = self.lex.short_imp_forms[stem]
                out.append(make(forms[code], past, "", 1.1, enc, "من قائمة أفعال الأمر القصيرة/الشاذة"))
            # 2) derivation from the present tense
            if (len(stem) < 3 and first_char != "آ") or "ة" in stem or len(stem) < 2:
                continue
            if first_char == "آ":
                # آ = همزة قطع + ألف: أمر من «أفعل» المهموز الفاء (آمِنوا، آتِنا) مضارعه تُؤ...
                for suf, psuf, code in [("", "", "2MS"), ("وا", "ون", "2MP"), ("ي", "ين", "2FS")]:
                    if suf and not stem.endswith(suf):
                        continue
                    b = stem[1:len(stem) - len(suf)] if suf else stem[1:]
                    if not b:
                        continue
                    g, nm = forms[code]
                    for a in self._present_analyses("تؤ" + b + psuf):
                        if a.get("enc0", "0") in ("0", "") and _num(a.get("num", "")) == nm and \
                                (nm == "D" or _gen(a.get("gen", "")) == g):
                            out.append(make((g, nm), a.get("lex", ""), a.get("root", ""), 0.6, enc,
                                            "أمر من «أفعل» (آ = همزة قطع)، مضارعه «تؤ" + b + psuf + "»"))
                            break
                continue
            body = stem[1:] if stem[0] == "ا" else stem
            starts_alif = stem[0] == "ا"
            if enc != "0" and body.endswith("و"):
                body += "ا"  # ادعوني ← ادعوا + ني
            variants = [("", "", "2MS"), ("وا", "ون", "2MP"), ("ي", "ين", "2FS"), ("ا", "ان", "2D"), ("ن", "ن", "2FP")]
            for suf, psuf, code in variants:
                if suf and not body.endswith(suf):
                    continue
                b = body[: -len(suf)] if suf else body
                if len(b) < 2:
                    continue
                present = "ت" + b + psuf
                g, nm = forms[code]
                match = None
                for a in self._present_analyses(present):
                    if a.get("enc0", "0") not in ("0", "") or a.get("prc2", "0") not in ("0", "") \
                            or a.get("prc1", "0") not in ("0", ""):
                        continue
                    if _num(a.get("num", "")) == nm and (nm == "D" or _gen(a.get("gen", "")) == g):
                        lets = _letters(a.get("diac", ""))
                        sukun_after_prefix = len(lets) > 1 and SUKUN in lets[1][1]
                        if starts_alif != sukun_after_prefix:
                            continue
                        match = a
                        break
                if not match:
                    continue
                lex = match.get("lex", "")
                form_iv = lex.startswith("أَ")
                wasl_form = lex.startswith("ٱ") or lex.startswith("اِ")
                if starts_alif:
                    if hamza_alif:
                        prior = 0.75 if form_iv else 0.05
                    elif bare_alif:
                        prior = 0.45 if form_iv else (0.9 if wasl_form else 1.15)
                    else:
                        prior = 0.3
                else:
                    prior = 0.12  # فعّل / فاعل : ambiguous with the past, needs context
                if code == "2FP" and suf and any(x.num == "S" and x.gen == "MASC" and x.source == "rule" for x in out):
                    prior *= 0.35  # stem that really ends in ن (اسكن) -> 2MS is likelier
                if t.conj:
                    prior *= 0.6
                out.append(make((g, nm), lex, match.get("root", ""), prior, enc,
                                "اشتُقّ من المضارع «" + present + "» بقاعدة صياغة الأمر", match.get("stemcat", "")))
        # an imperative normally opens its clause (or follows و/ف/ثم or a vocative)
        if not self._imperative_position_ok(t):
            for r in out:
                r.score *= 0.15
        # keep the best per key
        best: Dict[tuple, Reading] = {}
        for r in out:
            if r.key not in best or r.score > best[r.key].score:
                best[r.key] = r
        return list(best.values())

    _VOCATIVE_NOUNS = {"رب", "ربنا", "ربي", "اللهم", "الهي", "الهنا"}

    def _imperative_position_ok(self, t: Tok) -> bool:
        toks = self._all
        prev = self._prev(toks, t.i)
        if prev is None or t.conj:
            return True
        if prev.n in ("ثم",) or prev.n in self.lex.vocative or prev.core in self.lex.vocative \
                or prev.n in self._VOCATIVE_NOUNS:
            return True
        pp = self._prev(toks, prev.i)
        if pp is not None and (pp.n in self.lex.vocative or pp.core in self.lex.vocative):  # يا محمد اكتب / ويا محمد اكتب
            return True
        if prev.n in ("انت", "انتم", "انتما", "انتن"):
            return True
        return False

    # ---------------------------------------------------- pass 1: word class
    def _special_words(self, toks: List[Tok]) -> None:
        lx = self.lex
        for t in toks:
            prev, nxt = self._prev(toks, t.i), self._next(toks, t.i)
            c = t.core if t.core not in lx.never_verbs or t.n == t.core else t.n
            if t.n in lx.asma_afal:
                t.special = "ism_fiil"
            elif t.n in ("نعم", "بئس", "ساء") and nxt is not None and (nxt.n.startswith("ال") or nxt.n == "ما"):
                t.special = "praise"
            elif t.core == "عسي" or t.n == "عسي":
                t.special = "asa"
            elif t.n in lx.exception_verbs and prev is not None and prev.n == "ما":
                t.special = "except"
            elif (prev is not None and prev.n == "ما" and len(c) in (3, 4) and c[0] == "ا" and nxt is not None
                  and (t.excl_sent or nxt.n.startswith("ال") or nxt.n in lx.masc_names or nxt.n in lx.fem_names
                       or _final_case_mark(nxt.raw) == "acc")
                  and any(a.get("stemcat", "").startswith("Nel") or (a.get("pos") == "verb" and a.get("asp") == "p")
                          for _s, a in t.analyses)):
                t.special = "taajjub"

    def _decide_class(self, toks: List[Tok]) -> None:
        lx = self.lex
        for t in toks:
            if t.special:
                t.is_verb = t.special in ("praise", "asa", "except", "taajjub")
                continue
            if t.n in lx.never_verbs or t.core in lx.never_verbs or t.n in lx.pronouns or t.core in lx.pronouns \
                    or t.n in lx.adverbs or any(m in t.raw for m in (FATHATAN, DAMMATAN, KASRATAN)):
                # التنوين علامة الاسم: لا يُنوَّن الفعل أبداً (زيداً، كتابٌ)
                t.is_verb = False
                t.verbs = []
                continue
            imps = self._imperative_readings(t)
            if t.has_diac:
                lets = _letters(t.raw)
                lastm = lets[-1][1] if lets else set()
                # أمر المفرد المذكر آخره ساكن أو محذوف، فلا يكون آخره فتحة أو ضمة أو كسرة
                def weak_final(r: Reading) -> bool:
                    root = (r.root or "").replace(".", "")
                    return bool(root) and root[-1] in ("و", "ي", "ى", "#")
                if DAMMA in lastm:
                    imps = [r for r in imps if not (r.num == "S" and r.gen == "MASC" and r.enc == "0")]
                elif lastm & {FATHA, KASRA}:
                    # اسعَ / امشِ / ارمِ: حُذف حرف العلة وبقيت الحركة قبله، فهي أمر صحيح
                    imps = [r for r in imps if not (r.num == "S" and r.gen == "MASC" and r.enc == "0" and not weak_final(r))]
                if lets and DAMMA in lets[0][1] and lets[0][0] != "ا":
                    imps = []  # الأمر لا يبدأ بحرف مضموم إلا همزة الوصل في «اُكتبْ»
            t.verbs.extend(imps)
            prev = self._prev(toks, t.i)
            nxt = self._next(toks, t.i)
            # special context for كُلّ / كُلْ
            for r in t.verbs:
                if r.source == "rule" and t.core in lx.short_imp_ambiguous:
                    if nxt is not None and nxt.best_noun is not None and not self._is_prep(nxt) \
                            and nxt.n not in lx.never_verbs and nxt.n not in ("من", "ما", "مما", "منه", "منها") \
                            and nxt.best_noun.get("pos") in ("noun", "noun_prop", "adj", "noun_quant", "pron_dem"):
                        r.score *= 0.05  # كُلُّ الطلاب / كُلَّ يوم: اسم
                    elif t.core == "كل" and self._prev(toks, t.i) is None:
                        r.score = 1.2    # كُلْ من هذا / كُلْ واشربْ: فعل أمر
            vs = max((r.score for r in t.verbs), default=0.0)
            ns = max((s for s, _a in t.nouns), default=0.0)
            if prev is not None and not t.n.startswith("ال") and t.verbs and not self._is_prep(self._prev(toks, prev.i)):
                pp = self._prev(toks, prev.i)
                topic_like = (not prev.is_verb and prev.n.startswith("ال") and (pp is None or pp.n in ("ان", "لكن"))
                              and prev.best_noun is not None and prev.best_noun.get("pos") in ("noun", "adj"))
                after_relative = prev.is_verb and pp is not None and pp.n in ("الذي", "التي", "الذين")
                last_adj = self._next(toks, t.i) is None and any(a.get("pos") in ("adj", "noun") for _s, a in t.nouns[:3])
                if not last_adj and (topic_like and any(r.per == "3" and self._topic_agrees(r, prev, prev.best_noun) for r in t.verbs)) \
                        or after_relative:
                    vs *= 2.0  # مبتدأ + خبر جملة فعلية: الطفلُ بكى، الطالبُ الذي نجح فرِح
            if prev is not None and prev.n in self._VOCATIVE_NOUNS and any(r.asp == "c" for r in t.verbs):
                vs *= 2.0  # ربنا آتنا / ربِّ اغفر لي: دعاء بصيغة الأمر
            if prev is None and nxt is not None and (nxt.n.startswith("ال") or nxt.n in lx.masc_names) \
                    and any(r.enc.endswith("_dobj") and r.per == "3" and r.num == "S" for r in t.verbs):
                vs *= 2.5  # ضربه الولدُ: المفعول ضمير متصل والفاعل بعده
            # contextual evidence
            if prev is not None:
                if self._is_prep(prev):
                    vs *= 0.03
                elif prev.n in lx.vocative:
                    vs *= 0.1
                elif prev.core in lx.verb_only_before or prev.n in lx.verb_only_before or prev.core in lx.nawasib \
                        or prev.core in lx.jawazim:
                    vs = vs * 3 if vs else 0.0
                elif prev.n in ("ان",) and prev.raw.startswith(("أ", "ا")) and SHADDA not in prev.raw:
                    vs = vs * 2 if vs else 0.0
                elif prev.is_verb and not t.conj and t.bare[:1] not in ("و", "ف") and t.verbs and all(r.asp in ("p", "c") for r in t.verbs) \
                        and not any(norm(r.lex) == "قال" for r in prev.verbs[:3]) \
                        and not (self._prev(toks, prev.i) is not None and self._prev(toks, prev.i).n in ("الذي", "التي", "الذين")):
                    vs *= 0.1 if (prev.verbs and prev.verbs and max(prev.verbs, key=lambda r: r.score).asp == "c") else 0.3
                elif prev.n in ("الذي", "التي", "الذين", "اللذان", "اللتان", "اللاتي", "اللائي"):
                    vs = vs * 2.5 if vs else 0.0
                elif prev.n in ("من", "ما") and (self._prev(toks, prev.i) is None):
                    vs = vs * 2.0 if vs else 0.0
                elif prev.best_noun is not None and prev.best_noun.get("pos") == "prep" and prev.n not in lx.prepositions:
                    vs *= 0.4  # بعد جار ومجرور مثل «به»
            if t.n.startswith("ال") and any(a.get("prc0") == "Al_det" for _s, a in t.nouns[:3]):
                vs *= 0.2
            if prev is not None and prev.n in ("كل", "بعض", "اي", "غير", "سوي", "جميع", "معظم", "اكثر"):
                vs *= 0.05  # كلّ طالبٍ: ما بعد «كل» مضاف إليه
            if nxt is not None and t.nouns and not nxt.n.startswith("ال") and not nxt.bare.endswith("ا") \
                    and nxt.nouns and nxt.nouns[0][1].get("pos") == "adj" and not nxt.verbs \
                    and self._next(toks, nxt.i) is None and prev is not None:
                vs *= 0.4  # اسم + صفة نكرة في آخر الجملة: «كتبٌ كثيرة»
            pp0 = self._prev(toks, prev.i) if prev is not None else None
            if pp0 is not None and self._is_prep(pp0) and self._prev(toks, pp0.i) is None and nxt is not None \
                    and self._next(toks, nxt.i) is None and not nxt.n.startswith("ال") and not nxt.bare.endswith("ا") \
                    and t.nouns and nxt.nouns and not nxt.verbs:
                vs *= 0.4  # خبر مقدّم + مبتدأ مؤخر: «في المكتبة كتبٌ كثيرة»
            if t.n in lx.masc_names or t.n in lx.fem_names:
                ns = max(ns, 1.0) * 1.5
            if prev is None and vs >= 0.7 * ns and not t.n.startswith("ال"):
                vs *= 1.3  # الجملة الفعلية تبدأ بالفعل
            if prev is None and nxt is None and len(toks) == 1 and vs >= 0.3 * ns and not t.n.startswith("ال"):
                vs = max(vs, ns * 1.01)  # كلمة واحدة مكتوبة وحدها: المقصود تحليلها فعلاً (ضربَنا، ذهبتْ)
            if prev is None and vs > 0 and not t.n.startswith("ال") and nxt is not None and not self._is_prep(nxt) \
                    and (nxt.n.startswith("ال") or nxt.n in lx.masc_names or nxt.n in lx.fem_names) \
                    and any(r.per == "3" and r.num == "S" for r in t.verbs):
                # فعل + اسم معرفة: جملة فعلية (كتب الطالب ...) إلا إذا جاء بعدهما خبر نكرة (عمل الخير واجب)
                n2 = self._next(toks, nxt.i)
                nominal = False
                if n2 is not None and self._next(toks, n2.i) is None and not n2.n.startswith("ال") \
                        and not self._is_prep(n2) and not self._has_prep_proclitic(n2) and n2.best_noun is not None \
                        and n2.best_noun.get("pos") in ("adj", "noun") and not n2.bare.endswith("ا") \
                        and n2.n not in lx.adverbs and n2.nouns[0][0] >= max((r.score for r in n2.verbs), default=0.0):
                    nominal = True
                vs *= 0.7 if nominal else 2.0
            t.vscore, t.nscore = vs, ns
            t.is_verb = vs > 0 and vs >= ns
            if not t.is_verb:
                t.verbs = []

    # ------------------------------------------------- pass 2: verb readings
    def _left_context(self, toks: List[Tok], i: int) -> Optional[Tok]:
        """Nearest preceding content word in the clause, skipping verbal particles."""
        j = i - 1
        while j >= 0 and toks[j].clause == toks[i].clause:
            p = toks[j]
            if p.core in PREFIX_PARTICLES_SKIP or p.n in PREFIX_PARTICLES_SKIP:
                j -= 1
                continue
            return p
        return None

    def _subject_candidate(self, toks: List[Tok], vi: int, r: Reading, role: str) -> Tuple[Optional[Tok], str, float]:
        """Find a noun after the verb that can be its فاعل / نائب فاعل / اسم الناسخ."""
        lx = self.lex
        j = vi + 1
        skipped_pp = False
        while j < len(toks) and toks[j].clause == toks[vi].clause:
            t = toks[j]
            if t.is_verb or t.special:
                return None, "", 0.0
            if t.n in lx.adverbs or t.core in lx.adverbs:
                j += 2 if t.n in TARF_MUDAF and j + 1 < len(toks) and toks[j + 1].clause == toks[vi].clause else 1
                continue
            if t.n in ("كل", "بعض", "طوال", "طيلة") and j + 1 < len(toks) and norm(toks[j + 1].bare) in TIME_NOUNS:
                j += 2  # كلَّ صباحٍ: ظرف زمان
                continue
            if self._is_prep(t) or self._has_prep_proclitic(t):
                if skipped_pp:
                    return None, "", 0.0
                skipped_pp = True
                j += 2 if self._is_prep(t) else 1
                # a second genitive noun (إضافة) may follow
                if j < len(toks) and toks[j].clause == toks[vi].clause and toks[j].best_noun is not None \
                        and not toks[j].n.startswith("ال") and toks[j].n not in lx.adverbs and False:
                    j += 1
                continue
            if t.n in lx.pronouns or t.core in lx.pronouns:
                return None, "", 0.0
            if t.conj and t.best_noun is not None and t.best_noun.get("prc2", "0") not in ("0", ""):
                return None, "", 0.0
            a = t.best_noun
            if a is not None and a.get("pos") == "adj" and t.n.startswith("ال"):
                pass  # صفة معرّفة تقوم مقام الموصوف: المسلم، المؤمن، النبي
            elif a is None or a.get("pos") not in ("noun", "noun_prop", "noun_quant", "noun_num"):
                return None, "", 0.0
            top_s = t.nouns[0][0] if t.nouns else 0.0
            cases = {x.get("cas") for sc, x in t.nouns if sc >= 0.8 * top_s}
            if t.nouns and not (cases & {"n", "u"}):
                return None, "", 0.0  # لا يكون مرفوعاً (والدَيك، مجتهداً)
            nx1 = toks[j + 1] if j + 1 < len(toks) and toks[j + 1].clause == toks[vi].clause else None
            if t.bare.endswith("ا") and not t.has_diac and any("CASE_INDEF_ACC" in x.get("bw", "") for _s, x in t.nouns[:3]) \
                    and not (nx1 is not None and nx1.best_noun is not None and nx1.n.startswith("ال")):
                return None, "", 0.0  # تنوين نصب مكتوب بالألف: مجتهداً، كتاباً
            case = _final_case_mark(t.raw) if t.has_diac else ""
            if case in ("acc", "gen"):
                return None, "", 0.0
            if not self._agrees(r, t, a):
                return None, "", 0.0
            human = self._rational(t, a)
            if (a.get("pos") == "noun_quant" or t.n in ("كل", "بعض", "جميع", "معظم")) and j + 1 < len(toks) and toks[j + 1].best_noun is not None:
                human = human or self._rational(toks[j + 1], toks[j + 1].best_noun)  # كلُّ طالبٍ
            definite = t.n in ("كل", "بعض", "جميع", "معظم") or t.n.startswith("ال") or a.get("pos") == "noun_prop" or a.get("enc0", "0").endswith("_poss") \
                or human and (t.core in lx.masc_names or t.core in lx.fem_names)
            nxt = toks[j + 1] if j + 1 < len(toks) and toks[j + 1].clause == toks[vi].clause else None
            followed_by_noun = (nxt is not None and not nxt.is_verb and nxt.best_noun is not None
                                and nxt.best_noun.get("pos") in ("noun", "noun_prop") and not self._is_prep(nxt)
                                and not nxt.conj and nxt.n not in lx.adverbs and nxt.n not in lx.never_verbs)
            if case == "nom":
                return t, "الاسم بعده مرفوع بالضمة (من التشكيل)", 0.98
            if role != "فاعل":
                return t, f"الاسم المرفوع بعد الفعل يكون {role}", 0.9 if not skipped_pp else 0.7
            if t.n == "الله" and r.lex_norm in ALLAH_OBJECT_VERBS and not followed_by_noun:
                return None, "", 0.0
            if r.enc.endswith("_dobj"):
                return t, "المفعول به ضمير متصل بالفعل، فالاسم بعده هو الفاعل", 0.96
            if definite and followed_by_noun and nxt is not None and (nxt.n.startswith("ال") or nxt.best_noun.get("pos") == "noun_prop"
                                                                        or not t.n.startswith("ال")):
                if t.n.startswith("ال") or a.get("pos") == "noun_prop" or human:
                    return t, "جاء بعد الفعل اسمان: الأول فاعل والثاني مفعول به (جملة فعلية تامة)", 0.9
            if human and not skipped_pp:
                return t, "الاسم بعد الفعل عاقل ومطابق للفعل فهو الفاعل", 0.88
            if self._intransitive(r):
                return t, "الفعل لازم (لا يأخذ مفعولاً به) فالاسم بعده فاعل", 0.9 if not skipped_pp else 0.75
            if human and skipped_pp:
                return t, "الاسم العاقل بعد شبه الجملة فاعل مؤخَّر", 0.7
            return None, "الاسم بعد الفعل غير عاقل والفعل متعدٍّ، فالأرجح أنه مفعول به", 0.0
        return None, "", 0.0

    def _sentence_clitic_votes(self, toks: List[Tok], vi: int) -> Dict[Tuple[str, str, str], float]:
        votes: Dict[Tuple[str, str, str], float] = {}
        mapping = {"1s": ("1", "", "S"), "1p": ("1", "", "P"), "2ms": ("2", "MASC", "S"), "2fs": ("2", "FEM", "S"),
                   "2mp": ("2", "MASC", "P"), "2fp": ("2", "FEM", "P"), "2d": ("2", "", "D")}
        for t in toks:
            if t.sent != toks[vi].sent or t.i == vi:
                continue
            src = t.chosen.enc if (t.is_verb and t.chosen) else (t.best_noun or {}).get("enc0", "0")
            for k, v in mapping.items():
                if src.startswith(k):
                    votes[v] = votes.get(v, 0.0) + 0.25
            if t.is_verb and t.chosen is not None and t.chosen.per in ("1", "2"):
                key = (t.chosen.per, t.chosen.gen, t.chosen.num)
                if len({(r.per, r.gen, r.num) for r in t.verbs}) == 1:
                    votes[key] = votes.get(key, 0.0) + 0.35
        return votes

    def _rank_readings(self, toks: List[Tok], vi: int) -> List[Reading]:
        lx = self.lex
        t = toks[vi]
        best: Dict[tuple, Reading] = {}
        lemmas: Dict[tuple, set] = {}
        for r in t.verbs:
            lemmas.setdefault(r.key, set()).add(r.lex_norm)
            if r.key not in best or r.score > best[r.key].score:
                best[r.key] = r
        cands = list(best.values())
        for r in cands:
            r.alt_lex = lemmas.get(r.key, set())
        first = (t.bare[len(t.conj):] if t.conj else t.bare)[:1]
        left = self._left_context(toks, vi)
        prev = self._prev(toks, vi)
        voc_before = any((x.n in lx.vocative or x.core in lx.vocative or (x.n in self._VOCATIVE_NOUNS and x.i < vi))
                         for x in toks if x.sent == t.sent and x.i != vi)
        prev_verb = next((x for x in reversed(toks[:vi]) if x.sent == t.sent and x.is_verb and x.chosen is not None), None)
        coordinated = bool(t.conj) or (prev is not None and prev.n in ("ثم", "او"))
        votes = self._sentence_clitic_votes(toks, vi)

        for r in cands:
            r.ctx = r.score
            r.why = []
            if r.score < 0.05 and r.source == "camel":
                continue  # قراءة نادرة جداً (صَرَّنا): لا تُرفع بالقرائن
            # orthography of the first letter (همزة القطع / الوصل)
            if first == "ا" and r.asp == "i" and r.per == "1" and r.num == "S":
                r.ctx *= 0.35
            if first == "ا" and r.asp == "p" and r.lex.startswith("أَ"):
                r.ctx *= 0.5
            if first in ("أ", "إ") and r.asp == "p" and (r.lex.startswith("ٱ") or r.lex.startswith("اِ")):
                r.ctx *= 0.3
            # نون النسوة on a root that already ends in ن (تحزن) is very rare without diacritics
            if r.gen == "FEM" and r.num == "P" and r.asp in ("i", "c") and not t.has_diac \
                    and any(not (x.gen == "FEM" and x.num == "P") for x in cands):
                r.ctx *= 0.15 if r.root.replace(".", "").endswith("ن") else 0.3
            if r.enc.endswith("_dobj") and (r.lex_norm in lx.kana or r.lex_norm in lx.intransitive):
                r.ctx *= 0.1  # الفعل الناسخ/اللازم لا يتصل به مفعول به (صِرْنا ≠ صارَنا)
            # ت + فعل: المضارع أشيع من ماضي «تفعّل» النادر (تشرق ≠ تَشَرَّقَ)
            if r.asp == "p" and r.lex.startswith("تَ") and first == "ت" and \
                    any(x.asp == "i" and x.score >= 0.4 and not x.lex.startswith("تَ") for x in cands):
                r.ctx *= 0.4
            # بلا تشكيل ولا قرينة: التاء المتحركة تُحمل على المتكلم (أنا) قبل المخاطَب
            if not t.has_diac and r.asp == "p" and r.per == "1" and r.num == "S":
                r.ctx += 0.12
            # الفتحة على آخر المضارع لا تكون إلا بعد ناصب (أُكرِمَ ماضٍ مجهول لا مضارع)
            if t.has_diac and r.asp == "i" and not t.bare.endswith("ن"):
                lets = _letters(t.raw)
                lastm = lets[-1][1] if lets else set()
                has_nasib = prev is not None and prev.core in ("ان", "لن", "كي", "لكي", "حتي", "اذن")
                if FATHA in lastm and not has_nasib and not str(r.prc[1] or "").startswith("li"):
                    r.ctx *= 0.2
            # passive is unlikely unless the diacritics prove it or it is a very common passive
            marked_passive = getattr(t, "marked_passive", False)
            diac_proves_passive = marked_passive or (t.has_diac and not any(
                x.vox == "a" and x.source == "camel" and x.asp in ("p", "i") for x in cands))
            # التشكيل أثبت المجهول (أُكرِمَ): القراءات الأخرى لا تصمد أمامه مهما كان السياق
            if marked_passive and not (r.vox == "p" and r.asp == "p"):
                r.ctx *= 0.1
            if r.vox == "p" and not diac_proves_passive and t.core not in COMMON_PASSIVES:
                r.ctx *= 0.3
            if r.vox == "a" and t.core in COMMON_PASSIVES and not t.has_diac:
                r.ctx *= 0.6
            # particles that require a present verb
            if prev is not None and (prev.core in lx.jawazim or prev.core in lx.nawasib or prev.core in ("لم", "لن", "سوف")):
                if r.asp != "i":
                    r.ctx *= 0.1
            if prev is not None and prev.core == "لا" and r.asp == "p":
                r.ctx *= 0.4
            if prev is not None and prev.core == "لا" and r.asp == "i" and r.per == "2" \
                    and (prev.i == 0 or toks[prev.i - 1].clause != prev.clause or prev.conj):
                r.ctx += 0.45 if r.num == "S" else 0.2
                r.why.append("«لا» في أول الكلام قبل المضارع المبدوء بالتاء تناسب النهي للمخاطَب")
            if r.asp == "c" and prev is not None and prev.n in ("الذي", "التي", "الذين", "اللذان", "اللتان", "اللاتي", "اللائي", "من", "ما"):
                r.ctx *= 0.1
            # independent pronoun before the verb
            if left is not None and (left.core in lx.pronouns or left.n in lx.pronouns):
                p, g, nm = lx.pronouns.get(left.core) or lx.pronouns[left.n]
                if left.has_diac and left.core == "انت":
                    g = "FEM" if KASRA in left.raw else "MASC"
                match = r.per == p and r.num == nm and (not g or not r.gen or r.gen == g or nm == "D")
                if match:
                    r.ctx += 2.0
                    r.why.append(f"سبقه الضمير المنفصل «{left.raw}» فطابقه الفعل")
                else:
                    r.ctx -= 1.0
            # noun before the verb (مبتدأ / مرجع)
            elif left is not None and not left.is_verb and left.best_noun is not None \
                    and left.best_noun.get("pos") in ("noun", "noun_prop") and left.n not in lx.adverbs \
                    and not self._is_prep(self._prev(toks, left.i)):
                if r.per == "3" and self._topic_agrees(r, left, left.best_noun):
                    r.ctx += 1.0
                    r.why.append(f"سبقه الاسم «{left.raw}» وهو مطابق للفعل فالضمير يعود عليه")
                elif r.per in ("1", "2"):
                    r.ctx -= 0.4
            # a noun after the verb that can be its subject
            if r.per == "3" and r.num == "S" and not (r.vox == "p" and not diac_proves_passive and t.core not in COMMON_PASSIVES):
                role = "نائب فاعل" if r.vox == "p" else "فاعل"
                cand, why, strength = self._subject_candidate(toks, vi, r, role)
                if cand is not None and strength >= 0.7:
                    g, nmb, broken = self._noun_gender(cand, cand.best_noun or {})
                    weak_agree = r.gen == "MASC" and nmb == "p" and g == "f"
                    r.ctx += 1.2 * strength * (0.5 if weak_agree else 1.0)
                    r.why.append(f"بعده «{cand.raw}» يصلح فاعلاً له ({why})")
            # vocative / question / imperative mood
            if voc_before and r.per == "2":
                r.ctx += 0.5
                if r.asp == "c":
                    r.ctx += 0.4
                r.why.append("في الجملة نداء، والنداء يناسب المخاطَب")
            if prev is not None and prev.core == "ان" and prev.raw.lstrip("وف").startswith("إ") and r.per == "2" and r.num == "S":
                r.ctx += 0.3  # إنْ تدرسْ تنجحْ: الشرط في كتب النحو يخاطِب في الغالب
            if r.per == "2" and r.num == "S" and r.asp == "i" and any(
                    x.sent == t.sent and x.core == "ان" and x.raw.lstrip("وف").startswith("إ") and x.i < vi
                    and x.i != (prev.i if prev else -1) for x in toks):
                r.ctx += 0.3
            if t.q_clause and r.per == "2" and (left is None or left.n in ("هل", "ا")):
                r.ctx += 0.3
            # verbs joined by و / ف / ثم usually share the same subject person
            if coordinated and prev_verb is not None and prev_verb.chosen is not None:
                pc = prev_verb.chosen
                if (pc.per, pc.gen, pc.num) == (r.per, r.gen, r.num):
                    r.ctx += 0.5
                    if pc.asp == "c" and r.asp == "c":
                        r.ctx += 0.5
                    r.why.append(f"معطوف على «{prev_verb.raw}» فيشاركه في الضمير")
            # persons used elsewhere in the same sentence
            v = votes.get((r.per, r.gen, r.num), 0.0)
            nx = self._next(toks, vi)
            nx_enc = (nx.best_noun or {}).get("enc0", "0") if nx is not None else "0"
            if r.asp == "c" and nx_enc.startswith("2"):
                v += 0.5  # احترمْ والديك: ضمير المخاطَب في المفعول يناسب الأمر
            if nx_enc.startswith("3") and nx_enc.endswith("_poss"):
                v += 0.3 if r.per == "3" else (-0.3 if r.per == "2" else 0.0)  # دعَوا ربَّهم
            if v:
                r.ctx += min(v, 0.6)
                r.why.append("الضمائر الأخرى في الجملة تدل على نفس الشخص")
        cands.sort(key=lambda r: (-r.ctx, r.asp != "p", r.vox == "p"))
        # بلا تشكيل ولا قرينة: تاء الفاعل تُحمل على المتكلم (أنا)
        if cands and not t.has_diac and cands[0].asp == "p" and cands[0].per == "2" and cands[0].num == "S" and not cands[0].why:
            first_p = next((x for x in cands if x.asp == "p" and x.per == "1" and x.num == "S" and x.enc == cands[0].enc), None)
            if first_p is not None and first_p.ctx >= 0.6 * cands[0].ctx:
                first_p.ctx = cands[0].ctx + 0.01
                cands.sort(key=lambda r: (-r.ctx, r.asp != "p", r.vox == "p"))
        return cands

    # ------------------------------------------------------------- mood
    def _mood(self, toks: List[Tok], vi: int, r: Reading) -> Tuple[str, str]:
        lx = self.lex
        if r.asp != "i":
            return "", ""
        t = toks[vi]
        prev = self._prev(toks, vi)
        lam = r.prc[1] if r.prc else "0"
        if lam in ("li_prep", "li_sub", "li_jus") or (r.source == "camel" and t.core.startswith("ل") and lam.startswith("li")):
            at_start = prev is None or t.conj
            if at_start or lam == "li_jus":
                return "جزم", "لام الأمر"
            return "نصب", "أنْ المضمرة بعد لام التعليل"
        if prev is not None:
            pc = prev.core
            if pc in ("لم", "لما"):
                return "جزم", pc
            if pc in ("لن", "كي", "لكي", "اذن"):
                return "نصب", {"لن": "لن", "كي": "كي", "لكي": "لكي", "اذن": "إذن"}[pc]
            if pc == "حتي":
                return "نصب", "أنْ المضمرة بعد حتى"
            if pc == "ان" and SHADDA not in prev.raw:
                if prev.raw.startswith("إ") or prev.raw.lstrip("وف").startswith("إ"):
                    return "جزم", "إنْ الشرطية"
                return "نصب", "أنْ"
            if pc == "لا" and r.per == "2" and (prev.i == 0 or toks[prev.i - 1].clause != prev.clause or prev.conj):
                return "جزم", "لا الناهية"
        # جواب الشرط: a present verb after an earlier conditional إنْ in the same sentence
        for x in toks[:vi]:
            if x.sent == t.sent and x.core == "ان" and x.raw.lstrip("وف").startswith("إ") and SHADDA not in x.raw:
                between = [y for y in toks[x.i + 1:vi] if y.is_verb]
                if between:
                    return "جزم", "جواب الشرط"
        if t.has_diac:
            letters = _letters(t.raw)
            if letters and SUKUN in letters[-1][1]:
                return "جزم", ""
        return "رفع", ""

    # ------------------------------------------------------------- nasikh
    def _nasikh(self, toks: List[Tok], vi: int, r: Reading) -> Tuple[str, str]:
        """Return (role label, kind label) for الأفعال الناسخة."""
        lx = self.lex
        L = r.lex_norm
        prev = self._prev(toks, vi)
        display = {"كان": "كان", "اصبح": "أصبح", "اضحي": "أضحى", "امسي": "أمسى", "ظل": "ظلّ", "بات": "بات",
                   "صار": "صار", "ليس": "ليس", "زال": "زال", "برح": "برح", "فتئ": "فتئ", "انفك": "انفكّ", "دام": "دام",
                   "كاد": "كاد", "اوشك": "أوشك", "كرب": "كرب", "عسي": "عسى", "حري": "حرى", "اخلولق": "اخلولق",
                   "شرع": "شرع", "انشا": "أنشأ", "طفق": "طفق", "اخذ": "أخذ", "جعل": "جعل", "بدا": "بدأ", "هب": "هبّ",
                   "علق": "علق", "قام": "قام"}
        name = display.get(L, L)
        if L in lx.kana:
            return f"اسم {name}", "ناقص (من كان وأخواتها)"
        if L in lx.kana_after_neg and prev is not None and prev.core in ("ما", "لا", "لم", "لن"):
            return f"اسم {name}", "ناقص (من كان وأخواتها)"
        if L in lx.kana_after_ma and prev is not None and prev.core == "ما":
            return f"اسم {name}", "ناقص (من كان وأخواتها)"
        if L in lx.muqaraba:
            return f"اسم {name}", "ناقص (من أفعال المقاربة)"
        if L in lx.shuruu and r.asp == "p":
            for k in (1, 2):
                if vi + k < len(toks) and toks[vi + k].clause == toks[vi].clause:
                    nx = toks[vi + k]
                    if nx.is_verb and nx.verbs and any(x.asp == "i" for x in nx.verbs):
                        return f"اسم {name}", "ناقص (من أفعال الشروع)"
                    if nx.is_verb:
                        break
        return "فاعل", ""

    def _antecedent(self, toks: List[Tok], vi: int, r: Reading) -> str:
        if r.per != "3":
            return ""
        for j in range(vi - 1, -1, -1):
            x = toks[j]
            if x.sent != toks[vi].sent:
                break
            if x.is_verb or x.special:
                continue
            if x.core in self.lex.pronouns or x.n in self.lex.pronouns:
                p, g, nm = self.lex.pronouns.get(x.core) or self.lex.pronouns[x.n]
                if p == "3" and nm == r.num and (not g or g == r.gen):
                    return x.raw
                continue
            a = x.best_noun
            if a is None or a.get("pos") not in ("noun", "noun_prop") or x.n in self.lex.adverbs:
                continue
            if self._topic_agrees(r, x, a) and (self._rational(x, a) or r.gen == "FEM" or j == vi - 1):
                return x.raw
        return ""

    # ------------------------------------------------------------- row building
    def _weak_info(self, t: Tok, r: Reading) -> Tuple[str, bool, bool]:
        """(weak_final_kind, final_weak_letter_deleted, alif_final_lemma)."""
        root = r.root.replace(".", "") if r.root else ""
        lexn = r.lex_norm
        weak_root = bool(root) and root[-1] in ("و", "ي", "ى", "#")  # CAMeL writes a weak radical as #
        if not weak_root and lexn and lexn[-1] in ("ا", "ي") and len(lexn) >= 3 and r.lex.endswith(("ا", "ى", "َى")):
            weak_root = True
        alif_final = bool(r.lex) and strip_diacritics(r.lex)[-1:] in ("ا", "ى")
        stem = t.core
        for enc, tag in self._ENCLITICS:
            if r.enc == tag and stem.endswith(enc):
                stem = stem[: -len(enc)]
                break
        last = stem[-1:] if stem else ""
        bare_last = (t.bare[-1:] if t.bare else "")
        kind = ""
        deleted = False
        if weak_root:
            if r.asp == "i" and r.num == "S" and not (r.per == "2" and r.gen == "FEM"):
                if bare_last in ("ى",) or (last == "ي" and alif_final and t.bare.endswith("ى")):
                    kind = "alif"
                elif last in ("و", "ي"):
                    kind = "alif" if t.bare.endswith("ى") else "wy"
                elif last == "ا":
                    kind = "alif"
                else:
                    deleted = True
            if r.asp == "c" and r.num == "S" and r.gen == "MASC":
                deleted = last not in ("و", "ي", "ا")
        return kind, deleted, alif_final and weak_root

    # ---------------------------------------------------- الفاعل ضمير منفصل (أسلوب الحصر)
    _SEP_PRON = {  # الضمير المنفصل: (بناؤه، الضمير)
        "انا": ("السكون", "أنا"), "نحن": ("الضم", "نحن"), "انت": ("الفتح", "أنتَ"),
        "انتما": ("السكون", "أنتما"), "انتم": ("السكون", "أنتم"), "انتن": ("الفتح", "أنتنّ"),
        "هو": ("الفتح", "هو"), "هي": ("الفتح", "هي"), "هما": ("السكون", "هما"),
        "هم": ("السكون", "هم"), "هن": ("الفتح", "هنّ"),
    }
    _NEG_PARTICLES = {
        "ما": "ما: حرف نفي مبني على السكون لا محل له من الإعراب.",
        "لا": "لا: حرف نفي مبني على السكون لا محل له من الإعراب.",
        "لم": "لم: حرف نفي وجزم وقلب مبني على السكون لا محل له من الإعراب.",
        "لن": "لن: حرف نفي ونصب واستقبال مبني على السكون لا محل له من الإعراب.",
        "ان": "إنْ: حرف نفي بمعنى «ما» مبني على السكون لا محل له من الإعراب.",
    }

    def _hasr_separate_pronoun(self, toks: List[Tok], vi: int):
        """نفي + فعل + … + إلا + ضمير منفصل  ←  الضمير المنفصل هو الفاعل (ما نجحَ إلا أنتَ).

        يعيد (رمز النفي، رمز إلا، رمز الضمير، بناء الضمير، الضمير بحركته) أو None.
        """
        t = toks[vi]
        neg = self._prev(toks, vi)
        if neg is None or neg.core not in self._NEG_PARTICLES or neg.is_verb:
            return None
        if neg.core == "ان" and not strip_diacritics(neg.raw).startswith("إ") and strip_diacritics(neg.raw) != "ان":
            return None
        j = vi + 1
        while j < len(toks) and toks[j].clause == t.clause and j - vi <= 4:
            w = toks[j]
            if w.is_verb:
                return None
            bare = strip_diacritics(w.raw).replace("ـ", "")
            if bare in ("إلا", "الا"):
                if j + 1 < len(toks) and toks[j + 1].clause == t.clause:
                    p = toks[j + 1]
                    info = self._SEP_PRON.get(p.core)
                    if info and not p.conj:
                        bina, shown = info
                        if p.core == "انت" and KASRA in "".join(m for _c, ms in _letters(p.raw)[-1:] for m in ms):
                            bina, shown = "الكسر", "أنتِ"
                        return neg, w, p, bina, shown
                    # اسم ظاهر بعد «إلا»: ما نجحَ إلا محمدٌ
                    if not p.is_verb and p.core not in self._SEP_PRON and p.best_noun is not None \
                            and p.best_noun.get("pos") in ("noun", "noun_prop", "adj") and not self._is_prep(p):
                        return neg, w, p, "", ""
                return None
            j += 1
        return None

    def _build_verb_row(self, toks: List[Tok], vi: int, ranked: List[Reading]) -> Row:
        t = toks[vi]
        r = ranked[0]
        t.chosen = r
        role, kind_label = self._nasikh(toks, vi, r)
        if r.vox == "p":
            role = "نائب فاعل"
        reasons = list(r.why)
        if r.source == "rule" and r.note:
            reasons.insert(0, f"صيغة أمر: {r.note}")

        explicit_tok: Optional[Tok] = None
        status, hidden_type, hidden, attached_name, subj_form = "", "", "", "", ""
        att = attached_subject(r.asp, r.per, r.gen, r.num)
        hasr = None
        if att is not None:
            status = "متصل"
            attached_name = att[1]
            subj_form = f"ضمير متصل بارز ({att[1]})"
        else:
            hasr = self._hasr_separate_pronoun(toks, vi) if r.per == "3" else None
            if hasr is not None and not hasr[3]:
                neg_tok, illa_tok, explicit_tok = hasr[0], hasr[1], hasr[2]
                status = "ظاهر"
                subj_form = "اسم ظاهر"
                rdef = {"فاعل": "الفاعل", "نائب فاعل": "نائب الفاعل"}.get(role, role)
                reasons.append(f"«{explicit_tok.raw}»: أسلوب حصر (نفي + «إلا»)، وما بعد «إلا» هو {rdef}")
            elif hasr is not None:
                neg_tok, illa_tok, pron_tok, pron_bina, pron_shown = hasr
                explicit_tok = pron_tok
                status = "منفصل"
                subj_form = "ضمير منفصل"
                rdef = {"فاعل": "الفاعل", "نائب فاعل": "نائب الفاعل"}.get(role, role)
                reasons.append(f"أسلوب حصر (نفي + «إلا»): ما بعد «إلا» هو {rdef}، وجاء ضميراً منفصلاً «{pron_tok.raw}»؛ "
                               f"لأن الضمير المتصل لا يقع بعد «إلا»، فلا يكون {rdef} هنا ضميراً مستتراً")
            elif r.per == "3":
                cand, why, strength = self._subject_candidate(toks, vi, r, role)
                left = self._left_context(toks, vi)
                topic = (left is not None and not left.is_verb and (
                    (left.core in self.lex.pronouns and left.core.startswith("ه")) or
                    (left.best_noun is not None and left.best_noun.get("pos") in ("noun", "noun_prop")
                     and not self._is_prep(self._prev(toks, left.i)) and self._topic_agrees(r, left, left.best_noun))))
                if cand is not None and (not topic or strength >= 0.95):
                    explicit_tok = cand
                    status = "ظاهر"
                    subj_form = "اسم ظاهر"
                    reasons.append(f"الفاعل اسم ظاهر «{cand.raw}»: {why}" if role == "فاعل" else f"«{cand.raw}»: {why}")
                else:
                    if why and cand is None and not topic:
                        reasons.append(why)
                    status = "مستتر"
                    hidden_type = "جوازاً"
                    hidden = r.pron
            else:
                status = "مستتر"
                hidden_type = "وجوباً"
                hidden = r.pron
            if status == "مستتر":
                subj_form = f"ضمير مستتر {hidden_type} تقديره ({hidden})"

        mood, particle = self._mood(toks, vi, r)
        weak, deleted, alif_final = self._weak_info(t, r)
        proclitics = []
        if t.conj == "و":
            proclitics.append("الواو حرف عطف مبني على الفتح لا محل له من الإعراب")
        elif t.conj == "ف":
            proclitics.append("الفاء حرف عطف مبني على الفتح لا محل له من الإعراب")
        if r.prc[1] == "sa_fut" or (r.asp == "i" and t.core.startswith("س") and r.bw.startswith("سَ")):
            proclitics.append("السين حرف استقبال مبني على الفتح لا محل له من الإعراب")
        if particle == "لام الأمر":
            proclitics.append("اللام لام الأمر حرف جزم مبني على " + ("السكون (لأنها بعد الواو أو الفاء)" if t.conj else "الكسر")
                              + " لا محل له من الإعراب")
        elif particle.endswith("لام التعليل"):
            proclitics.append("اللام لام التعليل حرف جر مبني على الكسر، والفعل بعدها منصوب بأنْ المضمرة")

        ta_kasra = bool(t.has_diac and r.asp == "p" and r.enc == "0" and t.bare.endswith("ت") and r.per == "3"
                        and r.gen == "FEM" and KASRA in _letters(t.raw)[-1][1] and t.next_al)
        irab_text = verb_irab(
            tense=r.asp, per=r.per, gen=r.gen, num=r.num, passive=r.vox == "p", role=role,
            kind_label=kind_label, mood=mood, mood_particle=particle, weak=weak, weak_deleted=deleted,
            alif_final_lemma=alif_final, hidden_pronoun=hidden, hidden_type=hidden_type,
            explicit_subject=explicit_tok.raw if explicit_tok else "", enc=r.enc, proclitic_notes=proclitics,
            ta_kasra=ta_kasra,
        )
        s_irab = ""
        if status == "منفصل":
            s_irab = (f"{illa_tok.raw}: أداة حصر مبنية على السكون لا محل لها من الإعراب.\n"
                      f"{pron_tok.raw}: ضمير منفصل مبني على {pron_bina} في محل رفع {role}.")
        elif explicit_tok is not None:
            a = explicit_tok.best_noun or {}
            s_irab = f"{explicit_tok.raw}: " + subject_irab(role=role, noun_info={
                "bw": a.get("bw", ""), "lex_norm": norm(a.get("lex", "")), "enc": a.get("enc0", "0"),
                "bare": explicit_tok.bare, "root": a.get("root", ""), "pos": a.get("pos", ""),
                "num": a.get("num", ""), "form_num": a.get("form_num", ""), "raw": explicit_tok.raw,
                "weak_final": (a.get("root", "") or "").replace(".", "")[-1:] in ("و", "ي", "#"),
                "mudaf": explicit_tok.n in ("كل", "بعض", "جميع", "معظم") or (
                    not explicit_tok.n.startswith("ال") and a.get("pos") == "noun" and explicit_tok.i + 1 < len(toks)
                    and toks[explicit_tok.i + 1].clause == explicit_tok.clause and toks[explicit_tok.i + 1].n.startswith("ال")
                    and not toks[explicit_tok.i + 1].is_verb and a.get("enc0", "0") == "0"),
                "maqsur": explicit_tok.bare.endswith("ى"),
            })

        if hasr is not None and not hasr[3] and s_irab:
            s_irab = f"{illa_tok.raw}: أداة حصر مبنية على السكون لا محل لها من الإعراب.\n" + s_irab
        suffix_note = ""
        if r.asp == "p" and r.per == "3" and r.gen == "FEM":
            suffix_note = "التاء في آخره تاء التأنيث الساكنة (حرف لا محل له من الإعراب) وليست ضميراً"
        elif r.asp == "p" and r.per in ("1", "2") and r.num == "S":
            suffix_note = "التاء في آخره تاء الفاعل (ضمير متصل في محل رفع)"
            if role != "فاعل":
                suffix_note = f"التاء في آخره ضمير متصل في محل رفع {role}"

        # what the user's own diacritic on the final تاء says (ذهبتْ / ذهبتُ / ذهبتَ / ذهبتِ)
        if t.has_diac and r.asp == "p" and r.enc == "0" and t.bare.endswith("ت"):
            mk = _letters(t.raw)[-1][1]
            if ta_kasra:
                suffix_note = ("التاء تاء التأنيث الساكنة، وحُرّكت بالكسر لالتقاء الساكنين لأن بعدها «ال»، "
                               "فهي ليست تاء الفاعل")
                reasons.insert(0, "حُسم بالتشكيل: كسرة التاء هنا لالتقاء الساكنين (بعدها «ال») فهي تاء التأنيث، والفاعل ما بعدها أو ضمير مستتر")
            elif SUKUN in mk:
                reasons.insert(0, "حُسم بالتشكيل: السكون على التاء يدل على أنها تاء التأنيث الساكنة، فالفاعل ليس التاء بل (هي) أو اسم ظاهر")
            elif DAMMA in mk:
                reasons.insert(0, "حُسم بالتشكيل: الضمة على التاء تدل على تاء الفاعل للمتكلم (أنا)")
            elif FATHA in mk:
                reasons.insert(0, "حُسم بالتشكيل: الفتحة على التاء تدل على تاء الفاعل للمخاطَب (أنتَ)")
            elif KASRA in mk and t.next_al:
                reasons.insert(0, "الكسرة على التاء وبعدها «ال» تحتمل وجهين: تاء الفاعل للمخاطَبة (أنتِ)، أو تاء التأنيث "
                                  "المكسورة لالتقاء الساكنين (هي). رجّحنا بما بعد الفعل؛ ضمّة الاسم بعده تحسم أنه الفاعل")
            elif KASRA in mk:
                reasons.insert(0, "حُسم بالتشكيل: الكسرة على التاء تدل على تاء الفاعل للمخاطَبة (أنتِ)")
        elif t.has_diac and t.diac_decided:
            reasons.insert(0, "حُسم بالتشكيل المكتوب على الكلمة")
        reasons = [x for x in reasons if not x.startswith("بعده «")]  # the final reason is added below
        reasons = list(dict.fromkeys(reasons))
        antecedent = self._antecedent(toks, vi, r) if status == "مستتر" else ""
        alternatives = []
        seen = {(r.asp, r.per, r.gen, r.num, r.vox)}
        for alt in ([] if status == "منفصل" else ranked[1:]):
            k = (alt.asp, alt.per, alt.gen, alt.num, alt.vox)
            if k in seen or alt.ctx < 0.35 * max(r.ctx, 1e-6):
                continue
            seen.add(k)
            a_att = attached_subject(alt.asp, alt.per, alt.gen, alt.num)
            form = f"ضمير متصل ({a_att[1]})" if a_att else f"ضمير مستتر تقديره ({alt.pron})"
            voice = "مبنيًّا للمجهول" if alt.vox == "p" else ("مبنيًّا للمعلوم" if alt.vox != r.vox else "")
            who = "نائب الفاعل" if alt.vox == "p" else "الفاعل"
            as_acc = {"p": "فعلاً ماضياً", "i": "فعلاً مضارعاً", "c": "فعلَ أمر"}[alt.asp]
            alternatives.append(f"{as_acc}{' ' + voice if voice else ''} للضمير ({alt.pron})، و{who} {form}")
            if len(alternatives) >= 3:
                break

        # confidence: how clearly this reading beat the others, and verb-vs-noun margin
        second = ranked[1].ctx if len(ranked) > 1 else 0.0
        rm = r.ctx / (r.ctx + max(second, 0.0)) if r.ctx > 0 else 0.5
        cm = t.vscore / (t.vscore + t.nscore) if (t.vscore + t.nscore) > 0 else 0.6
        conf = 0.5 + 0.49 * (0.35 * max(0.0, min(1.0, (cm - 0.5) * 2)) + 0.65 * max(0.0, min(1.0, (rm - 0.5) * 2)))
        if t.has_diac and len(ranked) == 1:
            conf = max(conf, 0.95)
        if t.has_diac and (getattr(t, "diac_decided", False) or (t.bare.endswith("ت") and r.asp == "p")):
            conf = max(conf, 0.95)  # the user's diacritics settled the reading
        if status == "منفصل":
            conf = max(conf, 0.95)   # أسلوب الحصر نصٌّ في أن الضمير المنفصل هو الفاعل
        if status == "متصل" and len({(x.per, x.gen, x.num) for x in ranked if x.ctx >= 0.35 * r.ctx}) == 1:
            conf = max(conf, 0.9)

        verb_kind = kind_label or ("تامّ" if role == "فاعل" else "")
        return Row(
            word=t.raw, is_verb=True, verb_type=TENSE_LABEL[r.asp],
            morph_pronoun=r.pron or NONE,
            subject_status=status,
            explicit_subject=explicit_tok.raw if explicit_tok else "",
            pronoun=hidden if status == "مستتر" else NONE,
            confidence=round(conf, 2),
            category="فعل",
            voice="مبني للمجهول" if r.vox == "p" else "مبني للمعلوم",
            verb_kind=verb_kind,
            subject_role=role,
            subject_form=subj_form,
            hidden_type=hidden_type,
            attached_subject=attached_name,
            suffix_note=suffix_note,
            object_pronoun=OBJECT_PRON_NAMES.get(r.enc, "") if r.vox == "a" else "",
            mood={"رفع": "مرفوع", "نصب": "منصوب", "جزم": "مجزوم"}.get(mood, ""),
            antecedent=antecedent,
            irab=(self._NEG_PARTICLES[hasr[0].core] + "\n" if hasr is not None else "") + (
                (f"{t.raw}: " + "، و".join(proclitics) + f"؛ و«{_drop_letters(t.raw, len(proclitics))}» {irab_text}")
                if proclitics else f"{t.raw}: {irab_text}"),
            subject_irab=s_irab,
            diacritized=r.diac,
            lemma=r.lex,
            root=r.root,
            reasons=reasons,
            alternatives=alternatives,
        )

    def _special_row(self, toks: List[Tok], t: Tok) -> Row:
        lx = self.lex
        nxt = self._next(toks, t.i)
        if t.special == "ism_fiil":
            info = lx.asma_afal[t.n]
            kind = info["kind"]
            pron = info["pronoun"]
            bina = f"مبني على {info['bina']}" if info.get("bina") else "مبني"
            if kind == "ماضٍ" and nxt is not None and nxt.best_noun is not None and not self._is_prep(nxt):
                return Row(word=t.raw, is_verb=False, category="اسم فعل", verb_type=f"اسم فعل {kind}",
                           morph_pronoun=pron, subject_status="ظاهر", explicit_subject=nxt.raw, pronoun=NONE,
                           confidence=0.9, subject_role="فاعل", subject_form="اسم ظاهر",
                           irab=f"{t.raw}: اسم فعل ماضٍ بمعنى ({info['meaning']}) {bina} لا محل له من الإعراب.",
                           subject_irab=f"{nxt.raw}: فاعل مرفوع وعلامة رفعه الضمة الظاهرة على آخره.",
                           reasons=["اسم فعل ماضٍ، والاسم المرفوع بعده فاعله"])
            htype = "جوازاً" if kind == "ماضٍ" else "وجوباً"
            return Row(word=t.raw, is_verb=False, category="اسم فعل", verb_type=f"اسم فعل {kind}",
                       morph_pronoun=pron, subject_status="مستتر", pronoun=pron, confidence=0.93,
                       subject_role="فاعل", subject_form=f"ضمير مستتر {htype} تقديره ({pron})", hidden_type=htype,
                       irab=f"{t.raw}: اسم فعل {kind} بمعنى ({info['meaning']}) {bina} لا محل له من الإعراب، "
                            f"والفاعل ضمير مستتر {htype} تقديره ({pron}).",
                       reasons=["اسم الفعل ليس فعلاً لكنه يعمل عمله ويرفع فاعلاً"])
        if t.special == "taajjub":
            obj = nxt.raw if nxt is not None else ""
            return Row(word=t.raw, is_verb=True, category="فعل", verb_type="ماضٍ", morph_pronoun="هو",
                       subject_status="مستتر", pronoun="هو", confidence=0.93, voice="مبني للمعلوم",
                       verb_kind="جامد (فعل التعجب: ما أفعلَ)", subject_role="فاعل",
                       subject_form="ضمير مستتر وجوباً تقديره (هو)", hidden_type="وجوباً",
                       irab=f"{t.raw}: فعل ماضٍ جامد لإنشاء التعجب مبني على الفتح، والفاعل ضمير مستتر وجوباً "
                            f"تقديره (هو) يعود على «ما»" + (f"، و«{obj}» مفعول به منصوب." if obj else "."),
                       antecedent="ما (التعجبية)",
                       reasons=["أسلوب تعجب على صيغة «ما أفعلَ»: الفعل جامد وفاعله مستتر وجوباً"])
        if t.special == "except":
            return Row(word=t.raw, is_verb=True, category="فعل", verb_type="ماضٍ", morph_pronoun="هو",
                       subject_status="مستتر", pronoun="هو", confidence=0.88, voice="مبني للمعلوم",
                       verb_kind="جامد (للاستثناء)", subject_role="فاعل",
                       subject_form="ضمير مستتر وجوباً تقديره (هو)", hidden_type="وجوباً",
                       irab=f"{t.raw}: فعل ماضٍ جامد للاستثناء مبني على الفتح المقدّر على الألف منع من ظهوره التعذّر، والفاعل ضمير "
                            f"مستتر وجوباً تقديره (هو)، و«ما» قبله مصدرية.",
                       reasons=["«ما» + عدا/خلا/حاشا: فعل استثناء فاعله مستتر وجوباً"])
        if t.special == "praise":
            label = lx.praise_verbs.get(t.n, "فعل ماضٍ جامد")
            return Row(word=t.raw, is_verb=True, category="فعل", verb_type="ماضٍ", morph_pronoun="هو",
                       subject_status="ظاهر", explicit_subject=nxt.raw if nxt else "", pronoun=NONE,
                       confidence=0.9, voice="مبني للمعلوم", verb_kind="جامد (للمدح/الذم)", subject_role="فاعل",
                       subject_form="اسم ظاهر",
                       irab=f"{t.raw}: {label} مبني على الفتح.",
                       subject_irab=f"{nxt.raw}: فاعل مرفوع وعلامة رفعه الضمة الظاهرة على آخره." if nxt else "",
                       reasons=["«نعم/بئس» + اسم معرّف بأل: فعل مدح أو ذم والاسم بعده فاعل"])
        if t.special == "asa":
            if nxt is not None and nxt.core == "ان":
                return Row(word=t.raw, is_verb=True, category="فعل", verb_type="ماضٍ", morph_pronoun=NONE,
                           subject_status="ظاهر", explicit_subject="المصدر المؤول (أنْ + الفعل)", pronoun=NONE,
                           confidence=0.85, voice="مبني للمعلوم", verb_kind="جامد تامّ (للرجاء)",
                           subject_role="فاعل", subject_form="مصدر مؤول",
                           irab=f"{t.raw}: فعل ماضٍ جامد تامّ للرجاء مبني على الفتح المقدّر على الألف، "
                                f"والمصدر المؤول من «أنْ» والفعل في محل رفع فاعل.",
                           reasons=["«عسى» جاء بعده «أنْ» مباشرة فهو تامّ وفاعله المصدر المؤول"])
            if nxt is not None and nxt.best_noun is not None and not nxt.is_verb:
                return Row(word=t.raw, is_verb=True, category="فعل", verb_type="ماضٍ", morph_pronoun="هو",
                           subject_status="ظاهر", explicit_subject=nxt.raw, pronoun=NONE, confidence=0.88,
                           voice="مبني للمعلوم", verb_kind="ناقص جامد (من أفعال الرجاء)", subject_role="اسم عسى",
                           subject_form="اسم ظاهر",
                           irab=f"{t.raw}: فعل ماضٍ ناقص جامد للرجاء مبني على الفتح المقدّر على الألف.",
                           subject_irab=f"{nxt.raw}: اسم عسى مرفوع وعلامة رفعه الضمة الظاهرة على آخره.",
                           reasons=["«عسى» من أفعال الرجاء، والمرفوع بعده اسمها"])
            return Row(word=t.raw, is_verb=True, category="فعل", verb_type="ماضٍ", morph_pronoun="هو",
                       subject_status="مستتر", pronoun="هو", confidence=0.75, voice="مبني للمعلوم",
                       verb_kind="ناقص جامد (من أفعال الرجاء)", subject_role="اسم عسى",
                       subject_form="ضمير مستتر جوازاً تقديره (هو)", hidden_type="جوازاً",
                       irab=f"{t.raw}: فعل ماضٍ ناقص جامد للرجاء مبني على الفتح المقدّر على الألف، واسمه ضمير مستتر جوازاً تقديره (هو).")
        return Row(word=t.raw, is_verb=False)

    # ----------------------------------------------------------------- main
    def analyze(self, text: str) -> List[Row]:
        if not self.available():
            return []
        toks = self._tokenize(text or "")
        if not toks:
            return []
        self._all = toks
        for k, t in enumerate(toks):
            t.next_al = k + 1 < len(toks) and toks[k + 1].clause == t.clause and toks[k + 1].n.startswith("ال")
            self._collect(t)
        self._special_words(toks)
        self._decide_class(toks)

        rows: List[Optional[Row]] = [None] * len(toks)
        # rank readings twice: the second pass can use persons decided in the first
        for _pass in range(2):
            for t in toks:
                if t.is_verb and not t.special and t.verbs:
                    ranked = self._rank_readings(toks, t.i)
                    t.chosen = ranked[0]
        for t in toks:
            if t.special:
                rows[t.i] = self._special_row(toks, t)
            elif t.is_verb and t.verbs:
                rows[t.i] = self._build_verb_row(toks, t.i, self._rank_readings(toks, t.i))
            else:
                total = t.vscore + t.nscore
                conf = 0.5 + 0.49 * max(0.0, min(1.0, ((t.nscore / total) - 0.5) * 2)) if total > 0 else 0.9
                note = []
                if t.vscore > 0 and self._is_prep(self._prev(toks, t.i)):
                    note.append("جاء بعد حرف جر فهو اسم وليس فعلاً")
                rows[t.i] = Row(word=t.raw, is_verb=False, confidence=round(conf, 2), reasons=note)
        return [r for r in rows if r is not None]
