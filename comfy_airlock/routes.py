"""Bind comfy-airlock to ComfyUI's PromptServer routes.

Importing this module does not import aiohttp. ``register`` does, and only
when ComfyUI is loading the extension.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Awaitable, Callable
from typing import Any

from comfy_airlock.handlers import handle_list, handle_roots, handle_scan, handle_share, handle_verify
from comfy_airlock.roots import discover_roots

MAX_BODY_BYTES = 32 * 1024 * 1024


def register(routes: Any) -> None:
    """Attach the extension routes to a PromptServer route table."""

    from aiohttp import web

    def respond(payload: dict[str, object], status: int) -> Any:
        return web.json_response(
            payload,
            status=status,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    async def roots(_request: Any) -> Any:
        status, payload = handle_roots(discover_roots())
        return respond(payload, status)

    async def listing(request: Any) -> Any:
        status, payload = await _thread(
            handle_list,
            request.query.get("root", ""),
            request.query.get("path", ""),
            discover_roots(),
        )
        return respond(payload, status)

    async def scan(request: Any) -> Any:
        try:
            body = await _read_json(request)
        except _BodyError as exc:
            return respond({"error": str(exc)}, 400)
        status, payload = await _thread(handle_scan, body, discover_roots())
        return respond(payload, status)

    async def verify(request: Any) -> Any:
        try:
            body = await _read_json(request)
        except _BodyError as exc:
            return respond({"error": str(exc)}, 400)
        return await _stream_verify(request, body, web)

    async def share(request: Any) -> Any:
        try:
            body = await _read_json(request)
        except _BodyError as exc:
            return respond({"error": str(exc)}, 400)
        status, payload = await _thread(handle_share, body)
        return respond(payload, status)

    routes.get("/comfy-airlock/roots")(roots)
    routes.get("/comfy-airlock/list")(listing)
    routes.post("/comfy-airlock/scan")(scan)
    routes.post("/comfy-airlock/verify")(verify)
    routes.post("/comfy-airlock/share")(share)


class _BodyError(ValueError):
    pass


async def _read_json(request: Any) -> dict[str, Any]:
    raw = await request.read()
    if len(raw) > MAX_BODY_BYTES:
        raise _BodyError("request body is larger than 32 MB")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _BodyError("request body is not JSON") from exc
    if not isinstance(data, dict):
        raise _BodyError("request body must be a JSON object")
    return data


async def _thread(func: Callable[..., Any], *args: Any) -> Any:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: func(*args))


async def _stream_verify(request: Any, body: dict[str, Any], web: Any) -> Any:
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    def on_progress(event: dict[str, object]) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, {"event": "progress", **event})

    async def run() -> None:
        def work() -> tuple[int, dict[str, object]]:
            try:
                return handle_verify(
                    body,
                    discover_roots(),
                    os.environ,
                    on_progress=on_progress,
                )
            except Exception:
                return 500, {"error": "verify failed"}

        status, payload = await loop.run_in_executor(None, work)
        if status == 200:
            await queue.put({"event": "result", "result": payload})
        else:
            message = payload.get("error")
            if not isinstance(message, str) or not message:
                message = "verify failed"
            await queue.put({"event": "error", "error": message})
        await queue.put(None)

    response = web.StreamResponse(
        status=200,
        headers={
            "Content-Type": "application/x-ndjson; charset=utf-8",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
    await response.prepare(request)
    task: Awaitable[None] = asyncio.create_task(run())
    try:
        while True:
            item = await queue.get()
            if item is None:
                break
            encoded = json.dumps(item, ensure_ascii=False).encode("utf-8") + b"\n"
            await response.write(encoded)
        await response.write_eof()
    finally:
        await task
    return response
