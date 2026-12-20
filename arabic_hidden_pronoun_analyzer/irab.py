"""Builds the traditional إعراب sentence for a verb and its subject.

Everything here is deterministic grammar: it receives the decisions the
engine already made (tense, person, mood, attached pronouns...) and turns
them into the wording used in Arabic grammar classes.
"""
from __future__ import annotations

from typing import Optional

# --- attached subject pronouns (ضمائر الرفع المتصلة) -----------------------------
# key: (tense, person, gender, number)  tense: p past, i present, c imperative
# value: (short name used in the إعراب, full grammatical name, بناء)
_PAST_SUBJ = {
    ("1", "", "S"): ("التاء", "تاء الفاعل", "الضم"),
    ("2", "MASC", "S"): ("التاء", "تاء الفاعل", "الفتح"),
    ("2", "FEM", "S"): ("التاء", "تاء الفاعل", "الكسر"),
    ("2", "", "D"): ("التاء", "تاء الفاعل", "الضم"),
    ("2", "MASC", "P"): ("التاء", "تاء الفاعل", "الضم"),
    ("2", "FEM", "P"): ("التاء", "تاء الفاعل", "الضم"),
    ("1", "", "P"): ("نا", "نا الفاعلين", "السكون"),
    ("3", "MASC", "D"): ("الألف", "ألف الاثنين", "السكون"),
    ("3", "FEM", "D"): ("الألف", "ألف الاثنين", "السكون"),
    ("3", "MASC", "P"): ("الواو", "واو الجماعة", "السكون"),
    ("3", "FEM", "P"): ("النون", "نون النسوة", "الفتح"),
}
_PAST_EXTRA = {
    ("2", "", "D"): "، والميم حرف عماد، والألف حرف دالّ على التثنية",
    ("2", "MASC", "P"): "، والميم علامة جمع الذكور",
    ("2", "FEM", "P"): "، والنون المشدّدة علامة جمع الإناث",
}
_PRESENT_SUBJ = {
    ("2", "FEM", "S"): ("الياء", "ياء المخاطبة", "السكون"),
    ("2", "", "D"): ("الألف", "ألف الاثنين", "السكون"),
    ("3", "MASC", "D"): ("الألف", "ألف الاثنين", "السكون"),
    ("3", "FEM", "D"): ("الألف", "ألف الاثنين", "السكون"),
    ("2", "MASC", "P"): ("الواو", "واو الجماعة", "السكون"),
    ("3", "MASC", "P"): ("الواو", "واو الجماعة", "السكون"),
    ("2", "FEM", "P"): ("النون", "نون النسوة", "الفتح"),
    ("3", "FEM", "P"): ("النون", "نون النسوة", "الفتح"),
}

# --- attached object pronouns (CAMeL enc0 values) -----------------------------
_OBJECT_PRON = {
    "3ms_dobj": ("الهاء", "الضم"),
    "3fs_dobj": ("الهاء (ها)", "السكون"),
    "3d_dobj": ("هما", "السكون"),
    "3mp_dobj": ("هم", "السكون"),
    "3fp_dobj": ("هنّ", "الفتح"),
    "2ms_dobj": ("الكاف", "الفتح"),
    "2fs_dobj": ("الكاف", "الكسر"),
    "2d_dobj": ("كما", "السكون"),
    "2mp_dobj": ("كم", "السكون"),
    "2fp_dobj": ("كنّ", "الفتح"),
    "1s_dobj": ("الياء", "السكون"),
    "1p_dobj": ("نا", "السكون"),
}

OBJECT_PRON_NAMES = {
    "3ms_dobj": "هاء الغائب (ـه)", "3fs_dobj": "ها الغائبة", "3d_dobj": "هما", "3mp_dobj": "هم",
    "3fp_dobj": "هنّ", "2ms_dobj": "كاف المخاطَب", "2fs_dobj": "كاف المخاطَبة", "2d_dobj": "كما",
    "2mp_dobj": "كم", "2fp_dobj": "كنّ", "1s_dobj": "ياء المتكلم (مع نون الوقاية)", "1p_dobj": "نا (مفعول به)",
}


def attached_subject(tense: str, per: str, gen: str, num: str) -> Optional[tuple]:
    if per == "1" or (per == "2" and num == "D"):
        gen = ""
    key = (per, gen, num)
    if tense == "p":
        return _PAST_SUBJ.get(key)
    return _PRESENT_SUBJ.get(key)


def _role_phrase(role: str) -> str:
    return f"في محل رفع {role}"


def verb_irab(
    *,
    tense: str,
    per: str,
    gen: str,
    num: str,
    passive: bool,
    role: str,
    kind_label: str,
    mood: str,
    mood_particle: str,
    weak: str,
    weak_deleted: bool,
    alif_final_lemma: bool,
    hidden_pronoun: str,
    hidden_type: str,
    explicit_subject: str,
    enc: str,
    proclitic_notes: list,
    ta_kasra: bool = False,
) -> str:
    """Return the full إعراب of the verb (without the separate subject noun)."""
    parts: list[str] = []
    head = {"p": "فعل ماضٍ", "i": "فعل مضارع", "c": "فعل أمر"}[tense]
    if kind_label:
        head += f" {kind_label}"
    if passive:
        head += " مبني للمجهول"

    key_num = num
    is_nun_niswa = gen == "FEM" and num == "P" and per in ("2", "3")
    att = attached_subject(tense, per, gen, num)

    # ---- بناء / إعراب الفعل نفسه ----
    if tense == "p":
        moving = per in ("1", "2") or is_nun_niswa
        if moving:
            name = att[1] if att else "ضمير الرفع المتحرك"
            body = f"مبني على السكون لاتصاله ب{name}"
        elif per == "3" and key_num == "P":
            if alif_final_lemma:
                body = "مبني على الضم المقدّر على الألف المحذوفة لالتقاء الساكنين، لاتصاله بواو الجماعة"
            else:
                body = "مبني على الضم لاتصاله بواو الجماعة"
        else:
            if alif_final_lemma and key_num == "S" and gen == "MASC":
                body = "مبني على الفتح المقدّر على الألف منع من ظهوره التعذّر"
            elif alif_final_lemma and gen == "FEM":
                body = "مبني على الفتح المقدّر على الألف المحذوفة لالتقاء الساكنين"
            else:
                body = "مبني على الفتح"
        parts.append(f"{head} {body}")
        if per == "3" and gen == "FEM" and num == "S":
            if ta_kasra:
                parts.append("والتاء تاء التأنيث الساكنة، حُرّكت بالكسر لالتقاء الساكنين، حرف لا محل له من الإعراب")
            else:
                parts.append("والتاء تاء التأنيث الساكنة حرف مبني على السكون لا محل له من الإعراب")
        if per == "3" and gen == "FEM" and num == "D":
            parts.append("والتاء تاء التأنيث (حُرّكت بالفتح لمناسبة الألف) حرف لا محل له من الإعراب")
    elif tense == "i":
        if is_nun_niswa:
            where = {"رفع": "رفع", "نصب": "نصب", "جزم": "جزم"}.get(mood, "رفع")
            body = f"مبني على السكون لاتصاله بنون النسوة في محل {where}"
        else:
            five = att is not None  # ياء المخاطبة / ألف الاثنين / واو الجماعة
            by = f" ب{mood_particle}" if mood_particle else ""
            if mood_particle == "جواب الشرط":
                by = " لأنه جواب الشرط"
            if mood == "نصب":
                if five:
                    body = f"منصوب{by} وعلامة نصبه حذف النون لأنه من الأفعال الخمسة"
                elif weak == "alif":
                    body = f"منصوب{by} وعلامة نصبه الفتحة المقدّرة على الألف منع من ظهورها التعذّر"
                else:
                    body = f"منصوب{by} وعلامة نصبه الفتحة الظاهرة على آخره"
            elif mood == "جزم":
                if five:
                    body = f"مجزوم{by} وعلامة جزمه حذف النون لأنه من الأفعال الخمسة"
                elif weak in ("alif", "wy") or weak_deleted:
                    body = f"مجزوم{by} وعلامة جزمه حذف حرف العلة من آخره"
                else:
                    body = f"مجزوم{by} وعلامة جزمه السكون"
            else:
                if five:
                    body = "مرفوع لتجرّده من الناصب والجازم، وعلامة رفعه ثبوت النون لأنه من الأفعال الخمسة"
                elif weak == "alif":
                    body = "مرفوع لتجرّده من الناصب والجازم، وعلامة رفعه الضمة المقدّرة على الألف منع من ظهورها التعذّر"
                elif weak == "wy":
                    body = "مرفوع لتجرّده من الناصب والجازم، وعلامة رفعه الضمة المقدّرة على آخره منع من ظهورها الثقل"
                else:
                    body = "مرفوع لتجرّده من الناصب والجازم، وعلامة رفعه الضمة الظاهرة على آخره"
        parts.append(f"{head} {body}")
    else:  # أمر
        if is_nun_niswa:
            body = "مبني على السكون لاتصاله بنون النسوة"
        elif att is not None:
            body = "مبني على حذف النون لأن مضارعه من الأفعال الخمسة"
        elif weak_deleted:
            body = "مبني على حذف حرف العلة من آخره"
        else:
            body = "مبني على السكون"
        parts.append(f"{head} {body}")

    # ---- الفاعل / نائب الفاعل / اسم الناسخ ----
    if att is not None:
        short, _full, bina = att
        extra = _PAST_EXTRA.get((per, "" if num == "D" else gen, num), "") if tense == "p" else ""
        parts.append(f"و{short} ضمير متصل مبني على {bina} {_role_phrase(role)}{extra}")
    elif explicit_subject:
        pass  # the noun gets its own إعراب line
    elif hidden_pronoun:
        role_word = {"فاعل": "والفاعل", "نائب فاعل": "ونائب الفاعل"}.get(role, f"و{role}")
        parts.append(f"{role_word} ضمير مستتر {hidden_type} تقديره ({hidden_pronoun})")

    # ---- المفعول به المتصل ----
    if enc in _OBJECT_PRON and not passive:
        name, bina = _OBJECT_PRON[enc]
        if enc == "1s_dobj":
            parts.append("والنون نون الوقاية حرف مبني على الكسر لا محل له من الإعراب، والياء ضمير متصل مبني على السكون في محل نصب مفعول به")
        else:
            parts.append(f"و{name} ضمير متصل مبني على {bina} في محل نصب مفعول به")

    return "، ".join(parts) + "."


def subject_irab(*, role: str, noun_info: dict) -> str:
    """إعراب الاسم الظاهر المرفوع (فاعل / نائب فاعل / اسم الناسخ)."""
    sign = "الضمة الظاهرة على آخره"
    bw = noun_info.get("bw", "")
    lex_norm = noun_info.get("lex_norm", "")
    enc = noun_info.get("enc", "0")
    bare = noun_info.get("bare", "")
    weak_root = bool(noun_info.get("weak_final"))
    if "DU" in bw or noun_info.get("num") == "d" and noun_info.get("form_num") == "d":
        sign = "الألف لأنه مثنى"
    elif "MASC_PL" in bw:
        sign = "الواو لأنه جمع مذكر سالم"
    elif enc.startswith("1s"):
        sign = "الضمة المقدّرة على ما قبل ياء المتكلم منع من ظهورها اشتغال المحل بالحركة المناسبة"
    elif lex_norm in ("اب", "اخ", "حم", "فو", "ذو") and enc != "0" and "و" in bare[1:3]:
        sign = "الواو لأنه من الأسماء الخمسة"
    elif bare.endswith(("ى",)) or (bare.endswith("ا") and "اً" not in noun_info.get("raw", "") and noun_info.get("maqsur")):
        sign = "الضمة المقدّرة على الألف منع من ظهورها التعذّر"
    elif bare.endswith("ي") and weak_root and (bare.startswith("ال") or enc != "0") and noun_info.get("pos") != "noun_prop":
        sign = "الضمة المقدّرة على الياء منع من ظهورها الثقل"
    case_word = {"فاعل": "فاعل", "نائب فاعل": "نائب فاعل"}.get(role, role)
    text = f"{case_word} مرفوع وعلامة رفعه {sign}"
    if enc.endswith("_poss"):
        text += "، وهو مضاف، والضمير المتصل في محل جر مضاف إليه"
    elif noun_info.get("mudaf"):
        text += "، وهو مضاف"
    return text + "."
