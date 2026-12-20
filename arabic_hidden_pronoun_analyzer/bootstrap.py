"""One-click start: makes `Run` work even on a fresh computer.

Imported first by app.py, main.py and evaluate.py. On the first run it:
  1. creates a private environment in .venv (with Python 3.12 or 3.11),
  2. installs the libraries the project needs (needs internet, once),
  3. copies the ready VS Code settings into .vscode,
then restarts the same file inside .venv. Later runs start immediately.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
VENV_PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
MARKER = VENV / ".installed"
FLAG = "AHPA_BOOTSTRAPPED"


def _say(msg: str) -> None:
    print(f"[setup] {msg}", flush=True)


def _install_vscode_settings() -> None:
    src, dst = ROOT / "vscode_setup", ROOT / ".vscode"
    if not src.is_dir():
        return
    try:
        dst.mkdir(exist_ok=True)
        for f in src.iterdir():
            if f.is_file() and not (dst / f.name).exists():
                shutil.copyfile(f, dst / f.name)
    except Exception:
        pass


def _deps_ok() -> bool:
    try:
        import flask  # noqa: F401
        import camel_tools  # noqa: F401
        return True
    except Exception:
        return False


def _works(cmd: list[str]) -> bool:
    try:
        out = subprocess.run(cmd + ["-c", "import sys;print(sys.version_info[:2])"],
                             capture_output=True, text=True, timeout=60)
        return out.returncode == 0 and out.stdout.strip() in ("(3, 12)", "(3, 11)", "(3, 13)", "(3, 14)")
    except Exception:
        return False


def _pick_python() -> list[str] | None:
    candidates: list[list[str]] = []
    if os.name == "nt":
        candidates += [["py", "-3.12"], ["py", "-3.11"], ["py", "-3.13"], ["py", "-3.14"]]
    else:
        candidates += [["python3.12"], ["python3.11"], ["python3.13"], ["python3.14"]]
    candidates.append([sys.executable])
    for c in candidates:
        if _works(c):
            return c
    return None


def _run(cmd: list[str]) -> None:
    _say(" ".join(cmd))
    subprocess.run(cmd, check=True, cwd=ROOT)


def _setup() -> None:
    if not VENV_PY.exists():
        py = _pick_python()
        if py is None:
            _say("Python (3.11 - 3.14) is not installed on this computer.")
            _say("Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then press Run again.")
            sys.exit(1)
        _say("First run: creating the project environment (.venv) ...")
        _run(py + ["-m", "venv", str(VENV)])
    _say("Installing libraries (first time only, needs internet, a few minutes) ...")
    _run([str(VENV_PY), "-m", "pip", "install", "--upgrade", "pip"])
    _run([str(VENV_PY), "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")])
    # --no-deps: camel-tools' optional camel-kenlm cannot install on Windows, and is not needed here
    _run([str(VENV_PY), "-m", "pip", "install", "--no-deps", "camel-tools==1.6.0"])
    MARKER.write_text("ok", encoding="utf-8")
    _say("Setup finished.")


def ensure() -> None:
    _install_vscode_settings()
    if os.environ.get(FLAG):
        return
    try:
        inside_venv = VENV_PY.exists() and Path(sys.executable).resolve() == VENV_PY.resolve()
    except Exception:
        inside_venv = False
    if inside_venv and MARKER.exists():
        return
    if not inside_venv and _deps_ok():
        return  # this Python already has everything
    if not MARKER.exists():
        try:
            _setup()
        except subprocess.CalledProcessError:
            _say("Installation failed. Check the internet connection and press Run again.")
            sys.exit(1)
    if inside_venv:
        return
    env = dict(os.environ, **{FLAG: "1", "PYTHONIOENCODING": "utf-8"})
    _say("Starting inside .venv ...")
    code = subprocess.call([str(VENV_PY), *sys.argv], env=env, cwd=os.getcwd())
    sys.exit(code)
