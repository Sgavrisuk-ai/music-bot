"""Статичні перевірки коду: обхідних шляхів до аудіо немає."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {"tests", ".venv", "venv", "__pycache__", ".git", "migrations"}

SEND_MEDIA = re.compile(
    r"\.(send_audio|send_document|send_voice|send_video|send_video_note|send_animation|"
    r"send_media_group|answer_audio|answer_document|answer_voice|answer_video|"
    r"reply_audio|reply_document|reply_voice|reply_video)\s*\("
)
INPUT_FILES = re.compile(r"\b(FSInputFile|URLInputFile|BufferedInputFile|InputMedia\w*)\b")
DOWNLOADERS = re.compile(r"\b(yt_dlp|youtube_dl|spotdl|pytube|youtube-dl|deemix)\b", re.I)


def _py_files():
    for path in ROOT.rglob("*.py"):
        rel = path.relative_to(ROOT)
        if SKIP_DIRS & set(rel.parts):
            continue
        yield rel, path.read_text(encoding="utf-8")


def test_only_delivery_module_sends_media():
    offenders = []
    for rel, text in _py_files():
        if rel.as_posix() == "services/delivery.py":
            continue
        if SEND_MEDIA.search(text) or INPUT_FILES.search(text):
            offenders.append(rel.as_posix())
    assert offenders == [], f"Надсилання медіа поза services/delivery.py: {offenders}"


def test_delivery_module_requires_authorized_audio():
    text = (ROOT / "services" / "delivery.py").read_text(encoding="utf-8")
    assert "AuthorizedAudio" in text
    assert text.count("send_audio") == 1


def test_authorized_audio_issued_only_in_licensing():
    offenders = []
    for rel, text in _py_files():
        if rel.as_posix() == "services/licensing.py":
            continue
        if "AuthorizedAudio(" in text or "_ISSUE_TOKEN" in text or "_issue(" in text:
            offenders.append(rel.as_posix())
    assert offenders == []


def test_no_downloader_libraries_anywhere():
    offenders = [rel.as_posix() for rel, text in _py_files() if DOWNLOADERS.search(text)]
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert offenders == [] and not DOWNLOADERS.search(req)
