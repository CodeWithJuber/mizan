"""Sina'ah (صناعة, craft): finished files a person can download (docs/files.md).

The model never writes a file's code. It fills a typed spec (``spec.py``); MIZAN
checks it (``scripture.py``: no Quran or hadith text written by the model, those
passages are inserted from MIZAN's sources by reference), renders it on the
server with a library (``slides.py``, ``sheets.py`` with formulas from the
allow-list in ``formulas.py``), or asks an image provider for a picture
(``images.py``), and keeps the bytes per owner
(``store.py``), indexed as an artifact of kind ``file`` (``api/artifacts.py``).
"""

from __future__ import annotations

# The tools that make a file; their results name the artifact they saved, which
# the chat stream shows as a file card (api/main.py ``published_artifacts``).
FILE_TOOLS = ("make_slides", "make_spreadsheet", "make_image")

# Every form a file may be downloaded in, with its media type.
FORMS = {
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "html": "text/html; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "jpg": "image/jpeg",
    "png": "image/png",
}
