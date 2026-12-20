from __future__ import annotations

import bootstrap  # first run: installs everything automatically

bootstrap.ensure()

import logging
from dataclasses import asdict
from typing import Any, Dict, List, Optional

from flask import Flask, jsonify, render_template, request
from flask_swagger_ui import get_swaggerui_blueprint


logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s"
)

logger = logging.getLogger(__name__)





from nlp_ensemble import HiddenPronounAnalyzer

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024   # حماية عند فتح البرنامج للعموم: لا ملفات أكبر من 5MB
MAX_TEXT_CHARS = 20000


def code_version() -> str:
    """بصمة ملفات البرنامج: يستعملها المشغّل ليعرف إن كان الخادم الشغّال قديماً."""
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    names = ["app.py", "engine.py", "irab.py", "lexicon.py", os.path.join("data", "arabic_lexicon.json")]
    return str(max(int(os.path.getmtime(os.path.join(here, n))) for n in names if os.path.exists(os.path.join(here, n))))


CODE_VERSION = code_version()

logger.info("Starting Hidden Pronoun Analyzer API (context-aware engine)")
analyzer = HiddenPronounAnalyzer()


SWAGGER_URL = "/docs"
API_URL = "/swagger.json"
swaggerui_blueprint = get_swaggerui_blueprint(
    SWAGGER_URL, API_URL, config={"app_name": "Hidden Pronoun Analyzer API"}
)
app.register_blueprint(swaggerui_blueprint, url_prefix=SWAGGER_URL)

@app.route("/")
def index() -> str:
    logger.debug("Rendering index page")
    return render_template("index.html")


@app.post("/api/analyze")
def api_analyze():
    payload = request.get_json(silent=True) or {}
    text = payload.get("text")
    if not isinstance(text, str) or not text.strip():
        return jsonify({"error": "يرجى إرسال نص صالح للتحليل."}), 400
    if len(text) > MAX_TEXT_CHARS:
        return jsonify({"error": f"النص طويل جداً؛ الحد الأقصى {MAX_TEXT_CHARS:,} حرف في المرة الواحدة."}), 413
    if not analyzer.available():
        return jsonify({"error": "مكتبة CAMeL Tools غير متوفرة. شغّل setup_windows.bat أولاً."}), 500
    logger.info(f"Analyzing {len(text)} characters")
    rows = [asdict(r) for r in analyzer.analyze(text)]
    return jsonify(rows)


@app.post("/api/extract")
def api_extract():
    """Return the plain text of an uploaded .docx (Word) file — standard library only, works offline."""
    import re
    import zipfile
    from xml.etree import ElementTree as ET

    f = request.files.get("file")
    if f is None:
        return jsonify({"error": "لم يُرسل ملف."}), 400
    try:
        with zipfile.ZipFile(f.stream) as z:
            xml = z.read("word/document.xml")
    except Exception:
        return jsonify({"error": "الملف ليس ملف Word (docx) صالحاً."}), 400
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs = []
    for p in ET.fromstring(xml).iter(f"{ns}p"):
        text = "".join(t.text or "" for t in p.iter(f"{ns}t"))
        if text.strip():
            paragraphs.append(text)
    text = re.sub(r"[ \t]+", " ", "\n".join(paragraphs)).strip()
    return jsonify({"text": text})


@app.route("/swagger.json")
def swagger_spec():
    logger.debug("Serving Swagger specification")
    return jsonify(
        {
            "swagger": "2.0",
            "info": {
                "title": "Hidden Pronoun Analyzer API",
                "version": "2.0",
                "description": "تحليل النص العربي: اكتشاف الأفعال ونوعها، وتمييز الفاعل (اسم ظاهر / ضمير متصل / ضمير مستتر وجوباً أو جوازاً) مع الإعراب.",
            },
            "basePath": "/",
            "paths": {
                "/api/analyze": {
                    "post": {
                        "summary": "Analyze Arabic text",
                        "consumes": ["application/json"],
                        "produces": ["application/json"],
                        "parameters": [
                            {
                                "in": "body",
                                "name": "body",
                                "required": True,
                                "schema": {
                                    "type": "object",
                                    "properties": {"text": {"type": "string", "example": "قل هو الله أحد"}},
                                    "required": ["text"],
                                },
                            }
                        ],
                        "responses": {
                            "200": {"description": "A list with one result object per word"},
                            "400": {"description": "Empty or invalid text"},
                        },
                    }
                }
            },
        }
    )


@app.get("/api/health")
def api_health():
    """Used by the desktop launcher to know the server is up."""
    return jsonify({"ok": True, "app": "hidden-pronoun-analyzer", "code": CODE_VERSION})


if __name__ == "__main__":
    import os

    logger.info("Open http://127.0.0.1:5000 in your browser (API docs: /docs)")
    if not os.environ.get("AHPA_NO_BROWSER"):
        try:  # open the page in the browser automatically
            import threading
            import webbrowser

            threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:5000")).start()
        except Exception:
            pass
    # use_reloader=False: load the NLP models once only (faster start)
    app.run(host="127.0.0.1", port=5000, debug=not os.environ.get("AHPA_NO_BROWSER"), use_reloader=False)
