"""Own the Windows SERA FaceBridge for the lifetime of one Gaussian API."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
import re
import subprocess

from .gaussian_a2f import A2FClient, A2FError


class NativeA2F:
    provider = "SERA SDK · James v2.3.1 · 7"

    def __init__(self, package: Path | None = None):
        default = Path(os.getenv("LOCALAPPDATA", "")) / "SERA/native-sdk/package"
        self.package = package or Path(os.getenv("SERA_NATIVE_A2F_PACKAGE") or default)
        self.process: asyncio.subprocess.Process | None = None
        self.endpoint = ""
        self.probe_frames = 0
        self.error = ""

    async def start(self):
        exe = self.package / "SeraFaceBridge/SeraFaceBridge.exe"
        if not exe.is_file():
            self.error = "SeraFaceBridge.exe missing. Set SERA_NATIVE_A2F_PACKAGE to the native SDK package."
            return
        try:
            self.process = await asyncio.create_subprocess_exec(
                str(exe.resolve()), "7", "--parent", str(os.getpid()), cwd=exe.parent,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            line = await asyncio.wait_for(self.process.stdout.readline(), 40)
            match = re.fullmatch(rb"PORT ([0-9]{1,5})", line.strip())
            if not match or not 0 < int(match[1]) <= 65535:
                raise A2FError("Native SDK bridge did not publish a valid port")
            self.endpoint = f"127.0.0.1:{int(match[1])}"
            # FaceBridge has no grpc.health service. Exercise the same solver,
            # channel mapping, timecodes and terminal status used by real speech.
            async def silence():
                yield bytes(25600)

            client = A2FClient(self.endpoint, timeout_seconds=75)
            count = 0
            async for _ in client.stream(silence(), input_sample_rate=16000):
                count += 1
            if not count:
                raise A2FError("Native SDK warmup produced no animation")
            self.probe_frames = count
            self.error = ""
        except (OSError, TimeoutError, A2FError) as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            await self.close()

    def health(self):
        ready = self.process is not None and self.process.returncode is None and self.probe_frames > 0
        return {"provider": self.provider, "ready": ready, "transport": "grpc",
                "endpoint": self.endpoint, "probe_frames": self.probe_frames,
                "error": None if ready else self.error or "Native SDK bridge stopped. Restart the Gaussian API."}

    async def close(self):
        process, self.process = self.process, None
        self.probe_frames = 0
        self.endpoint = ""
        if process is not None and process.returncode is None:
            process.stdin.close()
            try:
                await asyncio.wait_for(process.wait(), 5)
            except TimeoutError:
                process.kill()
                await process.wait()
