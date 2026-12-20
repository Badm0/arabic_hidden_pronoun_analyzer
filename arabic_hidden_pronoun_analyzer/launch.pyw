# -*- coding: utf-8 -*-
"""تشغيل «محلل الفاعل» بضغطة واحدة: يشغّل الخادم (أو يعيد تشغيله إن كان قديماً) ثم يفتح المتصفح."""
import os, sys, json, time, subprocess, webbrowser, urllib.request

URL = "http://127.0.0.1:5000/"
HERE = os.path.dirname(os.path.abspath(__file__))
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def health():
    try:
        with urllib.request.urlopen(URL + "api/health", timeout=1.5) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def code_version():
    names = ["app.py", "engine.py", "irab.py", "lexicon.py", os.path.join("data", "arabic_lexicon.json")]
    return str(max(int(os.path.getmtime(os.path.join(HERE, n))) for n in names if os.path.exists(os.path.join(HERE, n))))


def stop_old_server():
    """يوقف خادم «محلل الفاعل» القديم الذي يحجز المنفذ 5000 (ولا يمسّ غيره)."""
    if os.name != "nt":
        return
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                             creationflags=NO_WINDOW).stdout
    except Exception:
        return
    pids = {line.split()[-1] for line in out.splitlines()
            if "LISTENING" in line and line.split()[1].endswith(":5000")}
    for pid in pids:
        subprocess.run(["taskkill", "/PID", pid, "/F"], capture_output=True, creationflags=NO_WINDOW)
    for _ in range(20):
        if health() is None:
            break
        time.sleep(0.25)


def python_exe():
    for p in (os.path.join(HERE, ".venv", "Scripts", "pythonw.exe"),
              os.path.join(HERE, ".venv", "Scripts", "python.exe"),
              os.path.join(HERE, ".venv", "bin", "python")):
        if os.path.exists(p):
            return p
    return sys.executable


h = health()
if h is not None and h.get("app") == "hidden-pronoun-analyzer" and h.get("code") != code_version():
    stop_old_server()          # الخادم الشغّال يحمل نسخة أقدم من الملفات
    h = None

if h is None:
    env = dict(os.environ, AHPA_NO_BROWSER="1", AHPA_BOOTSTRAPPED="1", PYTHONIOENCODING="utf-8")
    flags = (0x00000008 | 0x00000200 | NO_WINDOW) if os.name == "nt" else 0
    log = open(os.path.join(HERE, "server.log"), "a", encoding="utf-8")
    subprocess.Popen([python_exe(), os.path.join(HERE, "app.py")], cwd=HERE, env=env,
                     stdout=log, stderr=log, stdin=subprocess.DEVNULL, creationflags=flags)
    for _ in range(240):          # حتى دقيقتين لتحميل النماذج أول مرة
        if health() is not None:
            break
        time.sleep(0.5)

webbrowser.open(URL)
