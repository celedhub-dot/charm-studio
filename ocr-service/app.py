"""Screenshot OCR: image in, text out. Only the Custom Label backend may call it (shared key)."""
import hmac
import io
import os
import threading

import pytesseract
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from PIL import Image, ImageOps

KEY = os.environ.get("OCR_KEY", "")
MAX_BYTES = 6 * 1024 * 1024
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health():
    return {"ok": True}


ONE_AT_A_TIME = threading.Lock()  # the free instance has little memory and CPU: one picture at a time


def read(data: bytes) -> str:
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img).convert("L")
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "not an image")
    if img.width < 1000:  # phone screenshots sent compressed: enlarge so small digits read cleanly
        scale = 1000 / img.width
        img = img.resize((1000, int(img.height * scale)))
    elif img.width > 1300:  # bigger than needed for phone text: smaller reads faster
        scale = 1300 / img.width
        img = img.resize((1300, int(img.height * scale)))
    with ONE_AT_A_TIME:
        return pytesseract.image_to_string(img, config="--psm 6", timeout=40)


@app.post("/ocr")
async def ocr(request: Request, x_ocr_key: str = Header("")):
    if not KEY or not hmac.compare_digest(x_ocr_key, KEY):
        raise HTTPException(403, "forbidden")
    data = await request.body()
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(413, "image missing or too big")
    # Rule: reading runs off the server's loop, so /health keeps answering (Render restarts a service that doesn't)
    try:
        text = await run_in_threadpool(read, data)
    except RuntimeError:  # Tesseract's own time limit
        raise HTTPException(504, "took too long")
    return {"text": text[:20000]}
