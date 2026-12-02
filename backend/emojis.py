"""Colour emojis for printed labels.

The pictures in twemoji.zip are Twemoji 15.0 (https://github.com/jdecked/twemoji), copyright Twitter, Inc. and other
contributors, licensed CC-BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Package: @twemoji/svg 15.0.0.
They're vector drawings, so they stay sharp at any size and add very little to the PDF."""
import re
import zipfile
from pathlib import Path
from typing import Optional

import pymupdf

_FILE = Path(__file__).with_name("twemoji.zip")
_ZIP: Optional[zipfile.ZipFile] = zipfile.ZipFile(_FILE) if _FILE.exists() else None
_NAMES = {n[:-4] for n in _ZIP.namelist() if n.endswith(".svg")} - {"a9", "ae", "2122"} if _ZIP else set()  # (c) (R) TM stay text
_LONGEST = max((n.count("-") + 1 for n in _NAMES), default=0)
_MAYBE = re.compile("[#*0-9‼-㊙\U0001F000-\U0001FAFF]")


def archive() -> Optional[pymupdf.Archive]:
    return pymupdf.Archive(_ZIP) if _ZIP else None


def _picture(chars: str) -> str:
    """The picture's name for exactly these characters, or ''. The 'show in colour' mark (FE0F) is optional."""
    for text in (chars, chars.replace("️", "")):
        name = "-".join(f"{ord(c):x}" for c in text)
        if name in _NAMES:
            return name
    return ""


def to_html(text: str, size: float) -> str:
    """Replace each emoji (also families, skin tones, flags, keycaps) in HTML text by its picture, `size` pt high."""
    out, i = [], 0
    while i < len(text):
        if _MAYBE.match(text[i]):
            for n in range(min(_LONGEST + 1, len(text) - i), 0, -1):
                name = _picture(text[i:i + n])
                if name:
                    out.append(f'<img src="{name}.svg" style="width:{size:.1f}pt;height:{size:.1f}pt;vertical-align:-{size * 0.12:.1f}pt"/>')
                    i += n
                    break
            else:
                out.append(text[i])
                i += 1
            continue
        out.append(text[i])
        i += 1
    return "".join(out)
