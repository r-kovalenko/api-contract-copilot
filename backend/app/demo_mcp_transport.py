"""Bounded raw stdio bridge to the SDK. Only trusted local Python demos are launched."""

import asyncio
import os
import signal
from contextlib import asynccontextmanager, suppress

import anyio
import mcp_types
from mcp.shared.message import SessionMessage

MAX_FRAME_BYTES = 1024 * 1024 + 65536
MAX_SESSION_BYTES = 2 * 1024 * 1024
MAX_MESSAGES = 32


@asynccontextmanager
async def bounded_stdio(endpoint, state):
    environment = {
        key: os.environ[key]
        for key in ("SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP")
        if key in os.environ
    }
    environment["PYTHONNOUSERSITE"] = "1"
    process = await asyncio.create_subprocess_exec(
        str(endpoint.python),
        "-s",
        "-m",
        "app.mcp_server",
        cwd=endpoint.checkout,
        env=environment,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        limit=MAX_FRAME_BYTES,
        start_new_session=os.name != "nt",
    )
    state["pid"] = process.pid
    inbound, reads = anyio.create_memory_object_stream(0)
    writes, outbound = anyio.create_memory_object_stream(0)

    async def read():
        total = count = 0
        async with inbound:
            try:
                while True:
                    try:
                        raw = await process.stdout.readline()
                    except ValueError:
                        state["failure"] = "response_too_large"
                        return
                    if not raw:
                        return
                    count += 1
                    total += len(raw)
                    if (
                        len(raw) > MAX_FRAME_BYTES
                        or total > MAX_SESSION_BYTES
                        or count > MAX_MESSAGES
                    ):
                        state["failure"] = "response_too_large"
                        return
                    try:
                        raw.decode("utf-8", errors="strict")
                        message = mcp_types.jsonrpc_message_adapter.validate_json(
                            raw, by_name=False
                        )
                    except (ValueError, RecursionError):
                        state["failure"] = "invalid_response"
                        return
                    await inbound.send(SessionMessage(message))
            except (OSError, anyio.BrokenResourceError, anyio.ClosedResourceError):
                return

    async def write():
        async with outbound:
            try:
                async for message in outbound:
                    raw = (
                        message.message.model_dump_json(by_alias=True, exclude_unset=True) + "\n"
                    ).encode()
                    if len(raw) > 16384:
                        state["failure"] = "invalid_request"
                        await inbound.aclose()
                        return
                    process.stdin.write(raw)
                    await process.stdin.drain()
            except (OSError, anyio.BrokenResourceError, anyio.ClosedResourceError):
                await inbound.aclose()

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(read)
        tasks.start_soon(write)
        try:
            yield reads, writes
        finally:
            with anyio.CancelScope(shield=True):
                process.stdin.close()
                try:
                    await asyncio.wait_for(process.wait(), 1)
                except TimeoutError:
                    if os.name == "nt":
                        # The fixed demo servers do not launch children. Kill the owned server.
                        with suppress(ProcessLookupError):
                            process.kill()
                    else:
                        with suppress(ProcessLookupError):
                            os.killpg(process.pid, signal.SIGKILL)
                    with suppress(TimeoutError):
                        await asyncio.wait_for(process.wait(), 1)
                finally:
                    # Reap POSIX descendants even if the group leader exited first.
                    if os.name != "nt":
                        with suppress(ProcessLookupError):
                            os.killpg(process.pid, signal.SIGKILL)
                    state["closed"] = process.returncode is not None
                    reads.close()
                    writes.close()
                    tasks.cancel_scope.cancel()
