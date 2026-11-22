"""ClamAV scan over the clamd INSTREAM protocol (VAL-01)."""
from __future__ import annotations

import asyncio
import struct

from .. import config


class ScannerUnavailable(Exception):
    pass


async def scan(data: bytes) -> str | None:
    """Return None if clean, otherwise the signature name. Raises ScannerUnavailable if clamd cannot answer."""
    host, port = config.env("CLAMAV_HOST", "clamav"), int(config.env("CLAMAV_PORT", "3310"))
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), 5)
        writer.write(b"zINSTREAM\0")
        for i in range(0, len(data), 65536):
            chunk = data[i:i + 65536]
            writer.write(struct.pack(">I", len(chunk)) + chunk)
        writer.write(struct.pack(">I", 0))
        await writer.drain()
        reply = (await asyncio.wait_for(reader.read(1024), 60)).rstrip(b"\0\n").decode(errors="replace")
        writer.close()
    except (OSError, asyncio.TimeoutError) as error:
        raise ScannerUnavailable(str(error)) from error
    if reply.endswith("OK"):
        return None
    if "FOUND" in reply:
        return reply.split(":", 1)[-1].replace("FOUND", "").strip() or "malware"
    raise ScannerUnavailable(reply)
