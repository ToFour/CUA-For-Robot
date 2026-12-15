"""Bounded, latest-frame video for the H1 remote."""

import asyncio

import io
import json
import struct

from PIL import Image
from starlette.websockets import WebSocketDisconnect


def encode(view, zoom):
    """Length-prefixed metadata followed by JPEGs in metadata order."""
    payloads = []
    metadata = {}
    for key, src in view["images"].items():
        try:
            with Image.open(io.BytesIO(src["jpeg"])) as frame:
                size = (800, 600) if zoom == key else (320, 240)
                frame.draft("RGB", size)
                frame.thumbnail(size)
                out = io.BytesIO()
                frame.convert("RGB").save(
                    out, "JPEG", quality=65 if zoom == key else 42
                )
        except (OSError, ValueError, KeyError):
            continue
        payloads.append(out.getvalue())
        metadata[key] = {"captured_at": src["captured_at"], "length": len(payloads[-1])}
    header = json.dumps(dict(view, images=metadata), allow_nan=False).encode()
    return b"".join([struct.pack("!I", len(header)), header, *payloads])


async def preview(socket, read):
    await socket.accept()
    loop = asyncio.get_running_loop()
    # At most two frames in flight. Wait for browser receipt before producing more.
    sent = acknowledged = 0
    zoom = None
    try:
        while True:
            start = loop.time()
            view = await read()
            sent += 1
            packet = await asyncio.to_thread(encode, dict(view, seq=sent), zoom)
            await socket.send_bytes(packet)
            while True:
                remaining = start + 0.065 - loop.time()
                full = sent - acknowledged >= 2
                if not full and remaining <= 0:
                    break
                try:
                    async with asyncio.timeout(5 if full else remaining):
                        ack = await socket.receive_json()
                except TimeoutError:
                    if full:
                        await socket.close()
                        return
                    break
                if not isinstance(ack, dict) or ack.get("seq") != acknowledged + 1:
                    await socket.close(code=1008)
                    return
                acknowledged += 1
                zoom = ack.get("zoom")
    except (WebSocketDisconnect, OSError):
        return
