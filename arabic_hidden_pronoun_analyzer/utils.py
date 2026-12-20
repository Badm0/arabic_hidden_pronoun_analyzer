from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Iterable, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent
CAMELTOOLS_DATA_DEFAULT = str((PROJECT_ROOT / "camel_tools_data").resolve())


def _resolve_cameltools_path(path: Optional[str] = None) -> str:
    if path:
        target = path.strip()
    else:
        project_default = Path(CAMELTOOLS_DATA_DEFAULT)
        env_target = (os.environ.get("CAMELTOOLS_DATA") or "").strip()
        if project_default.exists():
            target = str(project_default)
        elif env_target:
            target = env_target
        else:
            target = CAMELTOOLS_DATA_DEFAULT

    if not target:
        target = CAMELTOOLS_DATA_DEFAULT

    target_path = Path(target)
    if not target_path.is_absolute():
        target_path = PROJECT_ROOT / target_path

    return str(target_path.resolve())


def _unpack_compressed_models(target: str) -> None:
    """Models may ship as .gz to keep the download small: unpack each once, next to itself."""
    import gzip
    import shutil

    for root, _dirs, files in os.walk(target):
        for name in files:
            if not name.endswith(".gz"):
                continue
            packed = os.path.join(root, name)
            unpacked = packed[:-3]
            if os.path.exists(unpacked):
                continue
            tmp = unpacked + ".part"
            with gzip.open(packed, "rb") as src, open(tmp, "wb") as dst:
                shutil.copyfileobj(src, dst)
            os.replace(tmp, unpacked)


def ensure_cameltools_data(path: Optional[str] = None) -> str:
    target = _resolve_cameltools_path(path)
    try:
        if not os.path.isdir(target):
            os.makedirs(target, exist_ok=True)
    except Exception:
        pass
    try:
        _unpack_compressed_models(target)
    except Exception:
        pass

    os.environ["CAMELTOOLS_DATA"] = target
    return target


AR_PUNCT_CHARS = """!"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~،؛؟«»“”–—…‎\u061F\u060C\u061B\u0640\u066A\u066B\u066C\u066D\u06D4"""
AR_PUNCT_RE = re.compile(f"[{re.escape(AR_PUNCT_CHARS)}]")

ARABIC_SURFACE_NORMALIZATION = str.maketrans(
    {
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ؤ": "و",
        "ئ": "ي",
        "ى": "ي",
    }
)


NON_VERB_WORDS = {
    "الله",
    "اللهم",
    "احد",
    "احدا",
    "الى",
    "الي",
    "انا",
    "انت",
    "انتم",
    "انتن",
    "هو",
    "هي",
    "هم",
    "هن",
    "نحن",
    "هذا",
    "هذه",
    "ذلك",
    "تلك",
    "الذي",
    "التي",
    "الذين",
    "اللاتي",
    "اولئك",
    "امري",
    "امريء",
    "امرو",
    "اجر",
    "وانما",
    "انما",
    "لكل",
    "ما",
    "ذا",
    "اي",
    "ان",
    "لو",
    "ولو",
}

PREPOSITIONS = {
    "من",
    "الى",
    "عن",
    "على",
    "في",
    "ب",
    "بال",
    "ل",
    "لل",
    "ك",
    "حتى",
}

ATTACHED_PREPOSITION_PREFIXES = ("بال", "كال", "لل")

IRREGULAR_IMPERATIVE_MASC = {
    "قل",
    "خذ",
    "كل",
    "مر",
    "سل",
    "اسال",
    "فاسال",
    "دع",
    "هب",
    "تعال",
    "اذهب",
    "اسكن",
    "اذكر",
    "اكتب",
}

IRREGULAR_IMPERATIVE_FEM = {
    "قولي",
    "خذي",
    "كلي",
    "مري",
    "سلي",
    "اسالي",
    "دعي",
    "هبي",
    "تعالي",
    "اذهبي",
    "اسكني",
    "اذكري",
    "اكتبي",
}

IRREGULAR_IMPERATIVE_PLUR = {
    "قولوا",
    "خذوا",
    "كلوا",
    "اسالوا",
    "اذهبوا",
    "اسكنوا",
    "اذكروا",
    "امنوا",
    "فامنوا",
    "قاتلوا",
    "فقاتلوا",
}

IRREGULAR_IMPERATIVE_DUAL = {
    "قاتلا",
    "فقاتلا",
}

FIRST_PERSON_PRESENT_VERBS = {
    "احن",
    "اريد",
    "احب",
    "اعلم",
    "ادري",
    "اشعر",
    "اخاف",
    "ارى",
    "ارجو",
}

CONFIRMED_PAST_3MS_VERBS = {
    "سهل",
    "انهمر",
    "نوى",
    "قرا",
    "لمع",
}

CONFIRMED_PAST_3FS_VERBS = {
    "لمعت",
}

CONFIRMED_PRESENT_3MS_VERBS = {
    "يبعث",
    "يشعر",
    "يكتب",
    "يبلغني",
}

CONFIRMED_PRESENT_1P_VERBS = {
    "نكتب",
}

CLEAR_EXPLICIT_SUBJECTS = {
    "الله",
    "المطر",
    "الوحيد",
}

NOMINAL_PREP_CHAINS = {
    ("من", "عهد", "عاد"),
}


def clean_token(token: str) -> str:
    return AR_PUNCT_RE.sub("", token).strip()


def normalize_arabic_surface(token: str) -> str:
    return remove_diacritics(clean_token(token)).translate(ARABIC_SURFACE_NORMALIZATION).strip()


def _strip_leading_conjunction(norm: str) -> str:
    if len(norm) > 1 and norm[0] in {"و", "ف"}:
        return norm[1:]
    return norm


def normalized_forms(token: str) -> tuple[str, ...]:
    norm = normalize_arabic_surface(token)
    if not norm:
        return ("",)
    stripped = _strip_leading_conjunction(norm)
    if stripped != norm:
        return norm, stripped
    return (norm,)


def any_normalized_form_in(token: str, values: Iterable[str]) -> bool:
    value_set = set(values)
    return any(form in value_set for form in normalized_forms(token))


def is_non_verb_word(token: str) -> bool:
    return any_normalized_form_in(token, NON_VERB_WORDS)


def is_preposition_token(token: str) -> bool:
    return normalize_arabic_surface(token) in PREPOSITIONS


def has_attached_preposition(token: str) -> bool:
    norm = normalize_arabic_surface(token)
    return any(norm.startswith(prefix) and len(norm) > len(prefix) for prefix in ATTACHED_PREPOSITION_PREFIXES)


def is_after_preposition(tokens: list[str], index: int) -> bool:
    if index <= 0:
        return has_attached_preposition(tokens[index]) if 0 <= index < len(tokens) else False
    return is_preposition_token(tokens[index - 1]) or has_attached_preposition(tokens[index])


def is_in_nominal_prep_chain(tokens: list[str], index: int) -> bool:
    norms = [normalize_arabic_surface(token) for token in tokens]
    for chain in NOMINAL_PREP_CHAINS:
        size = len(chain)
        for start in range(max(0, index - size + 1), min(index + 1, len(norms) - size + 1)):
            if tuple(norms[start : start + size]) == chain and start <= index < start + size:
                return True
    return False


def normalize_feature_value(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None

    normalized = str(value).strip().upper()
    if normalized in {"1", "2", "3"}:
        return normalized
    if normalized in {"P1", "PER1"}:
        return "1"
    if normalized in {"P2", "PER2"}:
        return "2"
    if normalized in {"P3", "PER3"}:
        return "3"
    if normalized in {"M", "MASC", "MALE"}:
        return "MASC"
    if normalized in {"F", "FEM", "FEMALE"}:
        return "FEM"
    if normalized in {"S", "SG", "SING"}:
        return "S"
    if normalized in {"D", "DU", "DUAL"}:
        return "D"
    if normalized in {"P", "PL", "PLUR"}:
        return "P"
    return normalized


def parse_bw_tag(bw: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    if not bw:
        return None, None, None

    upper = bw.upper()
    match = re.search(r"[PI]V([123])([MF])([SPD])", upper)
    if not match:
        match = re.search(r"CVSUFF_SUBJ:(\d)([MF])([SPD])", upper)
    if not match:
        return None, None, None

    person = match.group(1)
    gender = "MASC" if match.group(2) == "M" else "FEM"
    number_map = {"S": "S", "D": "D", "P": "P"}
    number = number_map.get(match.group(3))
    return person, gender, number


def detect_verb_type(bw_or_asp: Optional[str]) -> str:
    if not bw_or_asp:
        return ""

    value = str(bw_or_asp).upper()
    if "PV" in value:
        return "ماضٍ"
    if "IV" in value:
        return "مضارع"
    if "IMP" in value or "CV" in value:
        return "أمر"
    return ""


def remove_diacritics(text: str) -> str:
    diac_re = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u0653-\u065F\u06D6-\u06ED]")
    return diac_re.sub("", text)


def map_features_to_pronoun(person: Optional[str], gender: Optional[str], number: Optional[str]) -> str:
    p = normalize_feature_value(person)
    g = normalize_feature_value(gender)
    n = normalize_feature_value(number)

    if p == "2" and n == "S" and g == "FEM":
        return "أنتِ"

    if p == "1":
        if n == "S":
            return "أنا"
        if n == "P":
            return "نحن"
        return "لا يوجد"

    if p == "2":
        if n == "S":
            return "أنت"
        if n == "D":
            return "أنتما"
        if n == "P":
            return "أنتم"
        return "لا يوجد"

    if p == "3":
        if n == "S":
            if g == "MASC":
                return "هو"
            if g == "FEM":
                return "هي"
            return "لا يوجد"
        if n == "D":
            return "هما"
        if n == "P":
            if g == "MASC":
                return "هم"
            if g == "FEM":
                return "هن"
            return "لا يوجد"
        return "لا يوجد"

    return "لا يوجد"


def safe_get(d: dict, *keys: str) -> Optional[str]:
    for key in keys:
        if key in d and d[key] not in (None, ""):
            return d[key]
    return None
