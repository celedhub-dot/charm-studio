"""Smaller answers. Render counts every byte this server sends (5 GB a month are free, then it stops the app: 15 and 31 Dec 2026),
and an open Chats screen asks for the same list every few seconds. So text answers go out compressed, and an answer that is the
same as the one the browser already has goes out empty ("304, use yours"): the browser then gives the screen its own copy."""
import asyncio
import gzip
import hashlib

from starlette.datastructures import Headers, MutableHeaders

TEXT = ("application/json", "text/")
SMALL = 500  # letters: packing less than this saves nothing
BIG = 200_000  # packing more than this is done beside the other work


class LessData:
    """Between the app and the CORS layer, which adds its headers to the empty answers too."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        asked, held = Headers(scope=scope), None

        async def sending(message):
            nonlocal held
            if message["type"] == "http.response.start":
                headers = Headers(raw=message["headers"])
                if message["status"] == 200 and headers.get("content-type", "").startswith(TEXT) and "content-encoding" not in headers:
                    held = message  # what it says depends on the content, which comes next
                    return
            elif held:
                start, held = held, None
                if not message.get("more_body"):  # a file sent in pieces goes out as it is
                    message = await smaller(scope["method"], asked, start, message)
                await send(start)
            await send(message)
        await self.app(scope, receive, sending)


async def smaller(method, asked, start, message):
    """Changes the start of the answer and returns its new content."""
    body, headers = message.get("body", b""), MutableHeaders(raw=start["headers"])
    if method == "GET" and "cache-control" not in headers:
        mark = hashlib.blake2b(body, digest_size=12).hexdigest()
        headers["etag"] = f'W/"{mark}"'
        headers["cache-control"] = "private, no-cache"  # only this browser may keep it, and it asks every time whether it still holds
        if mark in asked.get("if-none-match", ""):
            start["status"] = 304
            del headers["content-length"], headers["content-type"]
            body = b""
    if len(body) >= SMALL:
        headers.add_vary_header("Accept-Encoding")
        if "gzip" in asked.get("accept-encoding", ""):
            body = await asyncio.to_thread(gzip.compress, body, 5) if len(body) > BIG else gzip.compress(body, 5)
            headers["content-encoding"] = "gzip"
            headers["content-length"] = str(len(body))
    start["headers"] = headers.raw
    return {**message, "body": body}
