"""Draws the label PDFs to print: the customisation box under each label, and the engraving list in front.

A day's labels take a lot of work, so server.py runs this file as a separate program (make_filled_pdf): while it draws,
the server keeps answering the app, WhatsApp and Render's health check. On Render's free plan a busy server that doesn't
answer for 5 seconds is restarted, which showed up as "Network Error" in Label Studio.
Keep the imports light: they're loaded again for every PDF."""
import io
import json
import os
import pickle
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pymupdf as fitz

import emojis
import engraving

_EMOJI_RUN = r"(?:[©®‼-㊙\U0001F000-\U0010FFFF‍︎️⃣]+)"

GREEN = (0x2D / 255, 0x4A / 255, 0x22 / 255)
RED = (0xC0 / 255, 0x39 / 255, 0x2B / 255)
INK = (0.1, 0.1, 0.1)
WHITE = (1, 1, 1)


ELLIPSIS = "..."  # base-14 Helvetica cannot render U+2026


def truncate(text: str, limit: int = 30) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + ELLIPSIS


def page_content_boxes(page: fitz.Page) -> List[fitz.Rect]:
    """Where the page has something that must stay readable: text, images, barcodes/QR codes (filled shapes).
    Plain stroked lines (borders, table rules) don't count, so the sticker may sit inside an empty table cell."""
    boxes: List[fitz.Rect] = []
    for b in page.get_text("blocks"):
        if str(b[4]).strip():
            boxes.append(fitz.Rect(b[:4]))
    for info in page.get_image_info():
        boxes.append(fitz.Rect(info["bbox"]))
    try:
        thin: List[fitz.Rect] = []
        for d in page.get_drawings():
            if d.get("fill") is None or d.get("fill") == (1.0, 1.0, 1.0):
                continue
            r = fitz.Rect(d["rect"])
            if r.width >= page.rect.width * 0.9 and r.height >= page.rect.height * 0.9:
                continue  # full-page background
            if min(r.width, r.height) < 2.0:
                thin.append(r)  # a table rule, or one bar of a vector barcode: decided below
            else:
                boxes.append(r)
        boxes.extend(_barcode_groups(thin))
    except Exception:  # noqa: BLE001 - unusual PDFs: fall back to text and images only
        pass
    return [b + (-2, -2, 2, 2) for b in boxes if not b.is_empty]


def _barcode_groups(thin: List[fitz.Rect], gap: float = 3.0, min_bars: int = 6) -> List[fitz.Rect]:
    """Thin filled shapes that sit side by side in a crowd are a barcode (kept); lone ones are table rules (ignored)."""
    if len(thin) < min_bars:
        return []
    parent = list(range(len(thin)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    grown = [r + (-gap, -gap, gap, gap) for r in thin]
    cells: Dict[tuple, List[int]] = {}
    for i, r in enumerate(grown):  # bucket by 20pt cells so we only compare neighbours
        for cx in range(int(r.x0 // 20), int(r.x1 // 20) + 1):
            for cy in range(int(r.y0 // 20), int(r.y1 // 20) + 1):
                for j in cells.get((cx, cy), []):
                    if grown[j].intersects(r):
                        parent[find(i)] = find(j)
                cells.setdefault((cx, cy), []).append(i)
    groups: Dict[int, List[int]] = {}
    for i in range(len(thin)):
        groups.setdefault(find(i), []).append(i)
    out = []
    for members in groups.values():
        if len(members) >= min_bars:
            box = fitz.Rect(thin[members[0]])
            for m in members[1:]:
                box |= thin[m]
            # a long frame made of a few touching rules isn't a barcode: barcodes are many short bars
            if len(members) >= min_bars and box.width < 400 and box.height < 400:
                out.append(box)
    return out


def sticker_box(page: fitz.Page, position: str, width: float, height: float, margin: float) -> Optional[fitz.Rect]:
    """The free spot of this size nearest to the chosen corner, or None if the page has no room."""
    r = page.rect
    boxes = page_content_boxes(page)
    want_x = r.x1 - margin - width if "right" in position else r.x0 + margin
    want_y = r.y1 - margin - height if "bottom" in position else r.y0 + margin
    step = 4.0
    xs = [r.x0 + margin + i * step for i in range(int((r.width - 2 * margin - width) // step) + 1)]
    ys = [r.y0 + margin + i * step for i in range(int((r.height - 2 * margin - height) // step) + 1)]
    for x, y in sorted(((x, y) for x in xs for y in ys), key=lambda c: (abs(c[0] - want_x) + abs(c[1] - want_y))):
        cand = fitz.Rect(x, y, x + width, y + height)
        if not any(cand.intersects(b) for b in boxes):
            return cand
    return None


class Big(str):
    """A box line printed large and bold: the text to engrave."""


def box_html(text: str, size: float) -> str:
    """Box text as HTML, with colour emojis. Long words may break anywhere, so nothing runs out of the box."""
    out = re.sub(r"([!-~]{18})(?=[!-~])", "\\1\u200b", text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    out = emojis.to_html(out, size)
    # symbols without a picture: bold they'd print as a smudge (a joiner on its own belongs to Hindi: leave it)
    return re.sub(_EMOJI_RUN, lambda m: f'<span style="font-weight:normal">{m[0]}</span>' if m[0].strip("\u200d\ufe0e\ufe0f") else m[0], out)


class Boxes:
    """Draws customisation boxes, then places them. Text wraps and the box grows with it; nothing is cut off.
    Emojis and Indian scripts print too. All the text goes into one scratch PDF, so each font is added once:
    adding them again for every box made a day's labels take minutes on a small server."""

    def __init__(self) -> None:
        self.placed: List[tuple] = []
        self._archive: Any = None

    def _measure(self, stamp: tuple, width: float, fs: float) -> tuple:
        """(what to draw, width, height)"""
        header, lines, color = stamp
        pad, header_h = max(3.0, fs * 0.6), fs + 6
        body = "".join(
            f'<p style="font-size:{size}pt;{"font-weight:bold;" if isinstance(ln, Big) else ""}">{box_html(ln, size)}</p>'
            for ln in lines if ln.strip() for size in [fs * 1.8 if isinstance(ln, Big) else fs])
        area = fitz.Rect(pad, header_h + pad * 0.6, width - pad, 2990)
        if "<img" in body and self._archive is None:
            self._archive = emojis.archive()
        # the same steps as Page.insert_htmlbox(), without drawing yet
        story = fitz.Story(html=body, user_css="body {margin:1px;}* {font-family: sans-serif;} p {margin: 0 0 1.5pt 0; color: #1a1a1a;}",
                           archive=self._archive if "<img" in body else None)
        fit = story.fit_scale(fitz.Rect(0, 0, area.width, area.height), scale_min=1, flags=fitz.mupdf.FZ_PLACE_STORY_FLAG_NO_OVERFLOW)
        used = fitz.Rect(fit.filled).y1 / fit.parameter if fit.big_enough else area.height
        height = header_h + pad * 1.4 + used
        return (story, fitz.Rect(fit.rect), area, header, header_h, color, fs), width, height

    def make(self, stamp: tuple, width: float, fs: float, max_height: float) -> tuple:
        """(drawing, width, height) of the box; the text gets smaller only when the box would be higher than max_height."""
        for size in (fs, fs * 0.85, fs * 0.7, fs * 0.6):
            box = self._measure(stamp, width, size)
            if box[2] <= max_height:
                break
        return box

    def place(self, page: fitz.Page, x0: float, y0: float, box: tuple, max_height: float = 1e6) -> None:
        drawing, w, h = box
        scale = min(1.0, max_height / h)
        # drawn at the end, after the fonts are cut down to the letters used
        self.placed.append((page.number, fitz.Rect(x0, y0, x0 + w * scale, y0 + h * scale), drawing, w, h))

    def finish(self, out: fitz.Document):
        """Generator: put every box on its page, pausing after each."""
        if not self.placed:
            return
        buf = io.BytesIO()
        writer = fitz.DocumentWriter(buf)
        for _, _, (story, rect, *_rest), _, _ in self.placed:
            yield
            device = writer.begin_page(rect)
            story.reset()
            story.place(rect)
            story.draw(device)
            writer.end_page()
        writer.close()
        texts = fitz.open(stream=buf.getvalue(), filetype="pdf")
        yield
        texts.subset_fonts()
        boxes = fitz.open()
        for i, (_, _, (_, _, area, header, header_h, color, fs), w, h) in enumerate(self.placed):
            yield
            page = boxes.new_page(width=w, height=3000)
            page.show_pdf_page(area, texts, i)
            page.draw_rect(fitz.Rect(0.4, 0.4, w - 0.4, h - 0.4), color=color, width=0.8)
            page.draw_rect(fitz.Rect(0.4, 0.4, w - 0.4, header_h), color=color, fill=color, width=0.8)
            left, _, right = header.partition("\t")
            page.insert_text((max(3.0, fs * 0.6), header_h - 3.5), left, fontname="hebo", fontsize=fs, color=WHITE)
            if right:
                x = w - max(3.0, fs * 0.6) - fitz.get_text_length(right, "hebo", fs)
                page.insert_text((x, header_h - 3.5), right, fontname="hebo", fontsize=fs, color=WHITE)
        for i, (at, rect, _, w, h) in enumerate(self.placed):
            yield
            out[at].show_pdf_page(rect, boxes, i, clip=fitz.Rect(0, 0, w, h))
        boxes.close()
        texts.close()


def place_sticker(boxes: Boxes, page: fitz.Page, position: str, stamp: tuple, font_size: float) -> None:
    """Unknown layouts: a box in empty space near the chosen corner, so it never covers the address, barcodes or
    QR codes. It shrinks to fit small (e.g. 4x6 inch) labels."""
    r = page.rect
    scale = min(1.0, r.width / 420.0)  # A4 = full size; a 4x6 label (~288 wide) gets a smaller box
    margin = 14.0 * max(scale, 0.45)
    for width in (min(260.0, r.width * 0.5), min(180.0, r.width * 0.4)):
        for fs in (font_size * max(scale, 0.7), max(5.0, font_size * 0.7), 5.0):
            box = boxes.make(stamp, width, fs, r.height)
            free = sticker_box(page, position, width, box[2], margin)
            if free:
                return boxes.place(page, free.x0, free.y0, box)
    # no empty space anywhere: use the chosen corner at the smallest size (rare; check these labels by hand)
    x0 = r.x1 - margin - box[1] if "right" in position else r.x0 + margin
    y0 = max(r.y0 + margin, r.y1 - margin - box[2]) if "bottom" in position else r.y0 + margin
    boxes.place(page, x0, y0, box, r.y1 - margin - y0)


# ---------------------------------------------------------------------------
# Label layout: customisation box right below each label
# ---------------------------------------------------------------------------
BOX_GAP = 8.0  # space between the label and the customisation box
A4_W, A4_H = 595.0, 842.0


def _rule_below(page: fitz.Page, y: float, within: float = 14.0) -> float:
    """y of the border line just under y (the label's bottom edge), or y itself."""
    best = None
    try:
        for d in page.get_drawings():
            r = fitz.Rect(d["rect"])
            if r.height < 2.0 and r.width > 100 and y - 1 <= r.y0 <= y + within:
                best = r.y1 if best is None else min(best, r.y1)
    except Exception:  # noqa: BLE001
        pass
    return best if best is not None else y + 3


def label_bottom(page: fitz.Page) -> Optional[float]:
    """Where the shipping label ends on an A4 label+invoice page (Flipkart, Meesho), or None if unknown."""
    blocks = [b for b in page.get_text("blocks") if str(b[4]).strip()]
    flip = [b for b in blocks if re.search(r"printed at|not for resale", b[4], re.IGNORECASE)]
    if flip:
        return _rule_below(page, max(b[3] for b in flip))
    pd = [b for b in blocks if "product details" in b[4].lower()]
    if pd:
        top = min(b[1] for b in pd)
        row = [b for b in blocks if top - 1 <= b[1] <= top + 45]  # "Product Details" title, column names and the values row
        return _rule_below(page, max(b[3] for b in row))
    return None


def _label_left(page: fitz.Page, bottom: float) -> float:
    xs = [b[0] for b in page.get_text("blocks") if str(b[4]).strip() and b[3] <= bottom]
    return max(page.rect.x0 + 10, min(xs) - 4) if xs else page.rect.x0 + 14


def _a4_page_with_box(out: fitz.Document, src: fitz.Document, pno: int, stamp: Optional[tuple], fs: float, boxes: Boxes) -> bool:
    """New page: the label, the box right below it (with a gap), then the rest of the page moved down.
    Returns False if the label's end can't be found (the caller then uses the old corner sticker)."""
    page = src[pno]
    lb = label_bottom(page)
    if lb is None:
        return False
    W, H = page.rect.width, page.rect.height
    new = out.new_page(width=W, height=H)
    new.show_pdf_page(fitz.Rect(0, 0, W, lb), src, pno, clip=fitz.Rect(0, 0, W, lb))
    below = [b for b in page_content_boxes(page) if b.y0 >= lb - 1]
    rest = min(H, max(b.y1 for b in below) + 2) - lb if below else 0.0
    shift = 0.0
    if stamp:
        x0 = _label_left(page, lb)
        # a long box may shrink the invoice below it to 70%, no further
        room = max(60.0, H - 6 - lb - 2 * BOX_GAP - rest * 0.7)
        box = boxes.make(stamp, W - 2 * x0, fs, room)
        boxes.place(new, x0, lb + BOX_GAP, box, room)
        shift = BOX_GAP + min(box[2], room) + BOX_GAP
    if below:
        top = lb + shift
        clip = fitz.Rect(0, lb, W, lb + rest)
        new.show_pdf_page(fitz.Rect(0, top, W, top + min(rest, H - 6 - top)), src, pno, clip=clip)  # shrinks only when it wouldn't fit
    return True


def _small_label_fit(w: float, h: float, box_h: float, margin: float = 3.0) -> float:
    """Scale that fits one small label plus its box in a quarter of an A4 sheet."""
    cell_w, cell_h = A4_W / 2, A4_H / 2
    return min(1.0, (cell_w - 2 * margin) / w, (cell_h - 2 * margin - BOX_GAP - box_h) / h)


def build_label_pdf(src: fitz.Document, stamps: List[Optional[tuple]], position: str, font_size: float) -> bytes:
    """The PDF to print, made in one go. See label_pdf_steps."""
    out = label_pdf(src, stamps, position, font_size)
    data = out.tobytes(garbage=3, deflate=True)
    out.close()
    return data


def label_pdf(src: fitz.Document, stamps: List[Optional[tuple]], position: str, font_size: float) -> fitz.Document:
    steps = label_pdf_steps(src, stamps, position, font_size)
    while True:
        try:
            next(steps)
            fitz.TOOLS.store_shrink(100)  # keep nothing of the pages already done: the server has little memory
        except StopIteration as done:
            return done.value


def label_pdf_steps(src: fitz.Document, stamps: List[Optional[tuple]], position: str, font_size: float):
    """Generator: pauses after each page and returns the PDF to print. A4 label pages get the box right below the label; small labels (e.g. Flipkart 4x6) are laid
    out 4 per A4 sheet with the box under each; other pages fall back to the corner sticker. stamps[i] is
    (header, lines, colour) for page i, or None for no box."""
    out, boxes = fitz.open(), Boxes()
    small_fs = min(font_size, 7.5)
    min_box = 42.0  # labels without a box get the same size as labels with a short one
    queue: List[tuple] = []  # small labels waiting to be put 4 per sheet: (page number, scale, box)

    def flush() -> None:
        while queue:
            group, queue[:] = queue[:4], queue[4:]
            sheet = out.new_page(width=A4_W, height=A4_H)
            for k, (pno, scale, box) in enumerate(group):
                pg = src[pno]
                w, h = pg.rect.width * scale, pg.rect.height * scale
                cx, cy = (k % 2) * A4_W / 2, (k // 2) * A4_H / 2
                x0, y0 = cx + (A4_W / 2 - w) / 2, cy + 3
                sheet.show_pdf_page(fitz.Rect(x0, y0, x0 + w, y0 + h), src, pno)
                if box:
                    boxes.place(sheet, cx + (A4_W / 2 - box[1]) / 2, y0 + h + BOX_GAP, box)
            # light cut guides between the four labels
            grey = (0.75, 0.75, 0.75)
            sheet.draw_line((A4_W / 2, 6), (A4_W / 2, A4_H - 6), color=grey, width=0.4, dashes="[3 3] 0")
            if len(group) > 2:
                sheet.draw_line((6, A4_H / 2), (A4_W - 6, A4_H / 2), color=grey, width=0.4, dashes="[3 3] 0")

    for pno in range(src.page_count):
        yield
        page = src[pno]
        w, h = page.rect.width, page.rect.height
        stamp = stamps[pno]
        if w < 400 and h < 650:  # a small shipping label
            room = A4_H / 2 - 6 - BOX_GAP - h * 0.9  # the box's height when the label is at 90%
            box = boxes.make(stamp, min(w, A4_W / 2 - 6), small_fs, room) if stamp and room >= min_box else None
            if box and box[2] > room:  # long details: use the whole quarter's width
                box = boxes.make(stamp, A4_W / 2 - 10, small_fs, room)
            scale = _small_label_fit(w, h, max(min_box, box[2] if box else 0))
            if scale >= 0.9 and bool(box) == bool(stamp):
                queue.append((pno, scale, box))
                continue
            flush()
            # too big for 4 per sheet: keep it on its own page, box right below where the label's content ends
            # (the page is made taller only when there's no blank space left under the label)
            content = page_content_boxes(page)
            content_bottom = max((b.y1 for b in content), default=h)
            extra = 0.0
            if stamp:
                left = max(6.0, min((b.x0 for b in content), default=6.0))
                right = min(w - 6, max((b.x1 for b in content), default=w - 6))
                left = min(left, max(6.0, w - 6 - max(180.0, right - left)))
                box = boxes.make(stamp, max(120.0, min(w - 6 - left, max(180.0, right - left))), small_fs, 400.0)
                fits = content_bottom + BOX_GAP + box[2] <= h - 4
                extra = 0.0 if fits else BOX_GAP + box[2] + 8
            new = out.new_page(width=w, height=h + extra)
            new.show_pdf_page(fitz.Rect(0, 0, w, h), src, pno)
            if stamp:
                boxes.place(new, left, (h if extra else content_bottom) + BOX_GAP, box)
            continue
        flush()
        if _a4_page_with_box(out, src, pno, stamp, font_size, boxes):
            continue
        out.insert_pdf(src, from_page=pno, to_page=pno)
        if stamp:
            place_sticker(boxes, out[-1], position, stamp, font_size)
    flush()
    yield from boxes.finish(out)
    return out


# ---------------------------------------------------------------------------
# The whole filled PDF, made by a separate program
# ---------------------------------------------------------------------------
ENGRAVING_EMBED = "custom-label-engraving.json"


def filled_pdf(data: bytes, stamps: List[Optional[tuple]], position: str, font_size: float,
               engrave: List[tuple], txt_blocks: List[tuple], pdf_name: str) -> bytes:
    """Labels with their boxes, the engraving list in front (engrave: its entries, may be empty), and the engraving names
    as an attached file, so the filled PDF can give the .txt again later."""
    src = fitz.open(stream=data, filetype="pdf")
    out = label_pdf(src, stamps, position, font_size)
    src.close()
    listing = engraving.build_list_pdf(engrave, pdf_name) if engrave else None
    if listing:
        merged = fitz.open(stream=listing, filetype="pdf")
        merged.insert_pdf(out)
        out.close()
        out = merged
    out.embfile_add(ENGRAVING_EMBED, json.dumps([[s, lines] for s, lines in txt_blocks], ensure_ascii=False).encode())
    result = out.tobytes(garbage=3, deflate=True)
    out.close()
    return result


class PdfFailed(Exception):
    """The separate program didn't finish (for example: not enough memory)."""


def make_filled_pdf(*args: Any, timeout: float = 15 * 60) -> bytes:
    """filled_pdf() in a separate program. Blocks until it's done: call it with asyncio.to_thread."""
    try:
        done = subprocess.run([sys.executable, "-c", "import label_pdf; label_pdf.program()"], input=pickle.dumps(args),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=Path(__file__).parent, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise PdfFailed("took too long") from e
    if done.returncode or not done.stdout.startswith(b"%PDF"):
        raise PdfFailed(f"exit code {done.returncode}: {done.stderr.decode(errors='replace')[-2000:]}")
    return done.stdout


def program() -> None:
    if hasattr(os, "nice"):
        os.nice(10)  # the server goes first when the processor is shared
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)  # anything a library prints goes to the error output, not into the PDF
    out.write(filled_pdf(*pickle.load(sys.stdin.buffer)))
    out.close()
