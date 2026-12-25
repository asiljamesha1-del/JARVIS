"""Electron-managed FastAPI process with a private inherited-pipe control channel."""

import argparse
import asyncio
import json
import logging
import re
import socket
import sys
import threading
from typing import Any
from uuid import UUID

import uvicorn

from app.core.security import (
    DEFAULT_CAPABILITY_TTL_SECONDS,
    InMemoryWorkspaceCapabilities,
    WorkspaceOperation,
)
from app.main import create_app


MAX_CONTROL_FRAME_BYTES = 8_192
PROTOCOL_VERSION = 1


def _parse_frame(raw: bytes) -> dict[str, Any] | None:
    if len(raw) > MAX_CONTROL_FRAME_BYTES or not raw.endswith(b"\n"):
        return None
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _read_initial_bootstrap() -> str | None:
    frame = _parse_frame(sys.stdin.buffer.readline(MAX_CONTROL_FRAME_BYTES + 1))
    if (
        frame is None
        or frame.get("type") != "bootstrap"
        or frame.get("protocol") != PROTOCOL_VERSION
        or not isinstance(frame.get("nonce"), str)
        or re.fullmatch(r"[0-9a-f]{64}", frame["nonce"]) is None
    ):
        return None
    return frame["nonce"]


def _write_frame(frame: dict[str, Any], lock: threading.Lock) -> None:
    encoded = json.dumps(frame, separators=(",", ":")).encode("utf-8") + b"\n"
    with lock:
        sys.stdout.buffer.write(encoded)
        sys.stdout.buffer.flush()


def _start_control_reader(
    loop: asyncio.AbstractEventLoop,
    messages: asyncio.Queue[dict[str, Any] | None],
) -> threading.Thread:
    def read_messages() -> None:
        while True:
            raw = sys.stdin.buffer.readline(MAX_CONTROL_FRAME_BYTES + 1)
            if not raw:
                loop.call_soon_threadsafe(messages.put_nowait, None)
                return
            frame = _parse_frame(raw)
            if frame is None:
                loop.call_soon_threadsafe(messages.put_nowait, {})
            else:
                loop.call_soon_threadsafe(messages.put_nowait, frame)

    reader = threading.Thread(
        target=read_messages,
        name="jarvis-desktop-control-reader",
        daemon=True,
    )
    reader.start()
    return reader


def _apply_control_message(
    frame: dict[str, Any],
    capabilities: InMemoryWorkspaceCapabilities,
    server: uvicorn.Server,
) -> dict[str, Any]:
    message_id = frame.get("id")
    if not isinstance(message_id, str) or re.fullmatch(
        r"[0-9a-f]{32}", message_id
    ) is None:
        return {"type": "rejected"}

    kind = frame.get("type")
    if kind == "grant":
        digest = frame.get("digest")
        workspace_id = frame.get("workspace_id")
        raw_operations = frame.get("operations")
        ttl_seconds = frame.get("ttl_seconds", DEFAULT_CAPABILITY_TTL_SECONDS)
        if (
            not isinstance(digest, str)
            or re.fullmatch(r"[0-9a-f]{64}", digest) is None
            or not isinstance(workspace_id, str)
            or not isinstance(raw_operations, list)
            or any(not isinstance(item, str) for item in raw_operations)
        ):
            return {"type": "rejected", "id": message_id}
        try:
            parsed_operations = frozenset(
                WorkspaceOperation(item) for item in raw_operations
            )
            capabilities.register_digest(
                digest,
                UUID(workspace_id),
                parsed_operations,
                ttl_seconds,
            )
        except (ValueError, TypeError):
            return {"type": "rejected", "id": message_id}
        return {"type": "grant_ack", "id": message_id}

    if kind == "revoke":
        digest = frame.get("digest")
        if not isinstance(digest, str):
            return {"type": "rejected", "id": message_id}
        capabilities.revoke_digest(digest)
        return {"type": "revoke_ack", "id": message_id}

    if kind == "shutdown":
        capabilities.revoke_all()
        server.should_exit = True
        return {"type": "shutdown_ack", "id": message_id}

    return {"type": "rejected", "id": message_id}


async def _serve(port: int, nonce: str) -> int:
    capabilities = InMemoryWorkspaceCapabilities()
    application = create_app(
        workspace_capabilities=capabilities,
        enable_workspace_authorization=True,
    )
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", port))
    listener.listen(128)

    server = uvicorn.Server(
        uvicorn.Config(
            application,
            host="127.0.0.1",
            port=port,
            log_config=None,
            access_log=False,
            use_colors=False,
        )
    )
    control_lock = threading.Lock()
    messages: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
    reader = _start_control_reader(asyncio.get_running_loop(), messages)
    server_task = asyncio.create_task(server.serve(sockets=[listener]))
    try:
        for _ in range(300):
            if server.started:
                _write_frame(
                    {
                        "type": "ready",
                        "protocol": PROTOCOL_VERSION,
                        "nonce": nonce,
                        "port": port,
                    },
                    control_lock,
                )
                break
            if server_task.done():
                await server_task
                return 1
            await asyncio.sleep(0.05)
        else:
            server.should_exit = True
            return 1

        while not server_task.done():
            frame = await messages.get()
            if frame is None:
                capabilities.revoke_all()
                server.should_exit = True
                break
            response = _apply_control_message(frame, capabilities, server)
            if isinstance(response.get("id"), str):
                _write_frame(response, control_lock)

        await server_task
        return 0
    finally:
        capabilities.revoke_all()
        listener.close()
        if not reader.is_alive():
            reader.join(timeout=0.1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--port", type=int, required=True)
    arguments = parser.parse_args(argv)
    if arguments.port < 1024 or arguments.port > 65535:
        return 2

    nonce = _read_initial_bootstrap()
    if nonce is None:
        return 2

    logging.basicConfig(stream=sys.stderr, level=logging.ERROR)
    try:
        return asyncio.run(_serve(arguments.port, nonce))
    except Exception:
        _write_frame(
            {
                "type": "failed",
                "protocol": PROTOCOL_VERSION,
                "nonce": nonce,
                "code": "startup_failed",
            },
            threading.Lock(),
        )
        logging.error("Electron-managed backend startup failed.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
