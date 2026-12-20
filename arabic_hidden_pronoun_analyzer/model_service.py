"""Local LoRA inference and adaptation to the existing word-oriented web API."""
from __future__ import annotations

import importlib.util
import json
import logging
import re
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SYSTEM_PROMPT = "أنت خبير في النحو العربي. مهمتك استخراج الأفعال وإعرابها وتحديد فاعلها بدقة بصيغة JSON."
USER_PROMPT = "حلل الجملة التالية، وأعرب الأفعال فيها، وحدد الفاعل لكل فعل.\nالجملة: {sentence}"
log = logging.getLogger(__name__)


class ModelOutputError(ValueError):
    """The model output cannot be represented faithfully in the web UI."""


def parse_output(output: str) -> list[dict]:
    decoder = json.JSONDecoder()
    for match in re.finditer(r'\{', output):
        try:
            value, _ = decoder.raw_decode(output[match.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and isinstance(value.get("الأفعال"), list):
            verbs = value["الأفعال"]
            for verb in verbs:
                if not isinstance(verb, dict) or any(not isinstance(verb.get(k), str) or not verb[k].strip() for k in ("الفعل", "الإعراب", "الفاعل", "نوع_الفاعل")):
                    raise ModelOutputError("حقول الفعل في استجابة النموذج غير مكتملة.")
            return verbs
    raise ModelOutputError("لم يُرجع النموذج JSON صالحاً للتحليل.")


def normalize(word: str) -> str:
    return re.sub(r'[\u064b-\u065f\u0670\u0640]', '', word).strip('،؛؟!.,:;«»"\'()[]-…')


def adapt_rows(text: str, verbs: list[dict]) -> list[dict]:
    # Preserve the browser's word indices; unmatched outputs remain visible as cards.
    words = [part for part in re.split(r"\s+", text) if re.search(r"[\u0621-\u064a]", part)]
    rows = [{"word": re.sub(r"[،؛؟!.,:;«»\"'()\[\]\-…]*$", "", word), "subject_status": "لا فعل"} for word in words]
    unmatched = []
    used = set()
    for item in verbs:
        verb = normalize(item["الفعل"])
        match = next((i for i, w in enumerate(words) if i not in used and normalize(w) == verb), None)
        if match is None:
            match = next((i for i, w in enumerate(words) if i not in used and normalize(w) in ("و" + verb, "ف" + verb)), None)
        kind, subject, irab = item["نوع_الفاعل"], item["الفاعل"], item["الإعراب"]
        if "نائب" in kind:
            status = "نائب فاعل"
        elif "ناسخ" in kind:
            status = "اسم فعل ناسخ"
        else:
            status = next((s for s in ("مستتر", "متصل", "منفصل", "ظاهر") if s in kind), kind)
        tense = next((label for needle, label in (("ماض", "ماضٍ"), ("مضارع", "مضارع"), ("أمر", "أمر")) if needle in irab), "غير محدد")
        row = {"word": rows[match]["word"] if match is not None else item["الفعل"],
               "subject_status": status, "subject_kind": kind, "subject_text": subject,
               "subject_role": "نائب فاعل" if status == "نائب فاعل" else "اسم الفعل الناسخ" if status == "اسم فعل ناسخ" else "فاعل",
               "verb_type": tense, "irab": irab, "matched": match is not None,
               "explicit_subject": subject if status in ("ظاهر", "منفصل") else "",
               "attached_subject": subject if status == "متصل" else ""}
        if match is None:
            unmatched.append(row)
        else:
            used.add(match)
            rows[match] = row
    return rows + unmatched


class ModelService:
    def __init__(self, adapter_dir: Path = ROOT):
        self.adapter_dir = Path(adapter_dir)
        self.model = None
        self.tokenizer = None
        self.error = None
        self._lock = threading.Lock()

    def load(self):
        with self._lock:
            if self.model is not None:
                return
            import torch
            from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
            from peft import PeftModel

            config = json.loads((self.adapter_dir / "adapter_config.json").read_text(encoding="utf-8"))
            base = config["base_model_name_or_path"]
            # Transformers 4.x expects a mapping, whereas this exported tokenizer
            # stores extra_special_tokens as a list. Tokens live in tokenizer.json.
            tokenizer_config = json.loads((self.adapter_dir / "tokenizer_config.json").read_text(encoding="utf-8"))
            tokenizer_kwargs = {"extra_special_tokens": {}} if isinstance(tokenizer_config.get("extra_special_tokens"), list) else {}
            tokenizer = AutoTokenizer.from_pretrained(str(self.adapter_dir), **tokenizer_kwargs)
            kwargs = {}
            quantized = False
            if torch.cuda.is_available():
                total = torch.cuda.get_device_properties(0).total_memory
                if total >= 10 * 1024**3:
                    kwargs.update(torch_dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16, device_map={"": 0})
                elif total >= 4 * 1024**3 and importlib.util.find_spec("bitsandbytes"):
                    quantized = True
                    kwargs.update(quantization_config=BitsAndBytesConfig(load_in_4bit=True), device_map={"": 0})
                else:
                    log.warning("GPU memory is insufficient or bitsandbytes is missing; using CPU.")
                    kwargs.update(torch_dtype=torch.float32, device_map={"": "cpu"})
            else:
                kwargs.update(torch_dtype=torch.float32, device_map={"": "cpu"})
            model = AutoModelForCausalLM.from_pretrained(base, **kwargs)
            model = PeftModel.from_pretrained(model, str(self.adapter_dir))
            if not quantized:
                model = model.merge_and_unload()
            model.eval()
            self.model, self.tokenizer, self.error = model, tokenizer, None
            log.info("Loaded adapter from %s over %s", self.adapter_dir, base)

    def analyze(self, text: str) -> list[dict]:
        import torch
        if self.model is None:
            raise RuntimeError("النموذج غير جاهز.")
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": USER_PROMPT.format(sentence=text)}]
        with self._lock, torch.inference_mode():
            inputs = self.tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True, return_tensors="pt", return_dict=True)
            inputs = {k: v.to(self.model.device) for k, v in inputs.items()}
            output = self.model.generate(**inputs, do_sample=False, max_new_tokens=350, pad_token_id=self.tokenizer.pad_token_id)
            decoded = self.tokenizer.decode(output[0][inputs["input_ids"].shape[-1]:], skip_special_tokens=True)
        return adapt_rows(text, parse_output(decoded))
