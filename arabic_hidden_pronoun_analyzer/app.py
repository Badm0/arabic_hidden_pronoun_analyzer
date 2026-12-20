"""Web API for the local Arabic grammar model."""
import logging
import os
import re
import zipfile
from xml.etree import ElementTree

from flask import Flask, jsonify, render_template, request
from model_service import ModelOutputError, ModelService

logging.basicConfig(level=logging.INFO)
app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
MAX_TEXT_CHARS = 20000
analyzer = ModelService()


def load_model():
    try:
        analyzer.load()
    except Exception:
        analyzer.error = "تعذّر تحميل النموذج. راجع سجل الخادم والاعتماديات وملفات النموذج الأساسي."
        app.logger.exception("Model loading failed")


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/analyze")
def api_analyze():
    payload = request.get_json(silent=True)
    text = payload.get("text") if isinstance(payload, dict) else None
    if not isinstance(text, str) or not text.strip():
        return jsonify(error="يرجى إرسال نص صالح للتحليل."), 400
    if len(text) > MAX_TEXT_CHARS:
        return jsonify(error=f"النص طويل جداً؛ الحد الأقصى {MAX_TEXT_CHARS:,} حرف في المرة الواحدة."), 413
    if analyzer.model is None:
        return jsonify(error=analyzer.error or "النموذج غير جاهز."), 503
    try:
        return jsonify(analyzer.analyze(text))
    except ModelOutputError as exc:
        app.logger.warning("Invalid model output: %s", exc)
        return jsonify(error=str(exc)), 502
    except Exception:
        app.logger.exception("Inference failed")
        return jsonify(error="تعذّر تحليل النص بواسطة النموذج."), 500


@app.post("/api/extract")
def api_extract():
    f = request.files.get("file")
    if f is None:
        return jsonify(error="لم يُرسل ملف."), 400
    try:
        with zipfile.ZipFile(f.stream) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > app.config["MAX_CONTENT_LENGTH"]:
                return jsonify(error="محتوى الملف كبير جداً."), 413
            root = ElementTree.fromstring(archive.read(info))
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paragraphs = ["".join(t.text or "" for t in p.iter(f"{ns}t")) for p in root.iter(f"{ns}p")]
        return jsonify(text=re.sub(r"[ \t]+", " ", "\n".join(p for p in paragraphs if p.strip())).strip())
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, OSError, RuntimeError):
        return jsonify(error="الملف ليس ملف Word (docx) صالحاً."), 400


@app.get("/api/health")
def api_health():
    return jsonify(ok=analyzer.model is not None, app="hidden-pronoun-analyzer"), 200 if analyzer.model is not None else 503


if __name__ == "__main__":
    load_model()
    app.run(host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "5000")), use_reloader=False)
