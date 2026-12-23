"""Run an untrusted bot in a locked-down Docker container.

SandboxedBot is callable like any other bot: `bot(observation) -> action`. Behind that call
is a container that lives for one match and exchanges one JSON line per turn.

Two rules shape this file:
- Every wait has a deadline. That includes *writing*: a bot that never reads its input
  eventually fills the pipe, and a plain write() would then hang the arena forever.
- Every reply is hostile until proven otherwise: its size is capped, and junk is skipped.

See docs/SANDBOX.md for the threat model.
"""

from __future__ import annotations

import contextlib
import json
import os
import select
import subprocess
import time
import uuid
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from arena.runner.errors import BotDisqualifiedError, BotError, SandboxError

IMAGE = "python:3.12-slim"
HARNESS = Path(__file__).with_name("harness.py").read_text()
LABEL = "bot-arena"


@dataclass(frozen=True)
class Limits:
    turn_seconds: float = 0.2  # one move
    match_seconds: float = 20.0  # all moves of one match added up
    load_seconds: float = 3.0  # running the bot file's top-level code
    boot_seconds: float = 30.0  # starting the container (the arena's problem, not the bot's)
    container_seconds: int = 600  # hard kill, even if the arena itself crashed
    memory: str = "128m"
    cpus: float = 1.0
    processes: int = 64
    reply_bytes: int = 64 * 1024


def docker_command(name: str, limits: Limits) -> list[str]:
    return [
        *("docker", "run", "--rm", "--interactive", "--pull", "never"),
        *("--name", name, "--label", LABEL),
        *("--network", "none"),  # no internet, no other containers
        *("--read-only", "--ipc", "none"),  # nowhere to write, not even /dev/shm
        *("--user", "65534:65534"),  # "nobody", not root
        *("--cap-drop", "ALL", "--security-opt", "no-new-privileges"),  # and no way to become root
        # Block risky kernel requests. It's Docker's default, but some machines have it off.
        *("--security-opt", "seccomp=builtin"),
        *("--memory", limits.memory, "--memory-swap", limits.memory),  # equal values = no swap
        *("--cpus", str(limits.cpus)),
        *("--pids-limit", str(limits.processes)),  # stops fork bombs
        *("--log-driver", "none"),  # or Docker would save all bot output to the host's disk
        IMAGE,
        # `timeout` is process 1, which nothing inside a container can SIGKILL.
        *("timeout", "--signal", "KILL", str(limits.container_seconds)),
        *("python", "-I", "-c", HARNESS),
    ]


@cache
def ensure_image() -> None:
    """Check that Docker works and the image is present, downloading it the first time."""
    try:
        found = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True)
        if found.returncode != 0:
            subprocess.run(["docker", "pull", IMAGE], check=True, capture_output=True)
    except FileNotFoundError:
        raise SandboxError("the docker command was not found; is Docker installed?") from None
    except subprocess.CalledProcessError as error:
        detail = error.stderr.decode(errors="replace").strip()
        raise SandboxError(f"can't get {IMAGE}; is Docker running? {detail}") from None


class SandboxedBot:
    """A bot whose code only ever runs inside a container.

    The container starts on launch() (or the first call) and is destroyed by close().
    After close() the bot can be used again and gets a brand-new container, so nothing
    carries over from one match to the next.
    """

    def __init__(self, source: str, limits: Limits | None = None) -> None:
        self.source = source
        self.limits = limits or Limits()
        self._process: subprocess.Popen[bytes] | None = None

    @classmethod
    def from_file(cls, path: str | Path, limits: Limits | None = None) -> SandboxedBot:
        return cls(Path(path).read_text(), limits)

    # --- lifecycle ------------------------------------------------------------------------

    def launch(self) -> None:
        """Start the container without waiting for it, so two bots can boot in parallel."""
        if self._process is not None:
            return
        ensure_image()
        self._name = f"{LABEL}-{uuid.uuid4().hex[:12]}"
        self._process = subprocess.Popen(
            docker_command(self._name, self.limits),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
        assert self._process.stdin and self._process.stdout
        self._to_bot = self._process.stdin.fileno()
        self._from_bot = self._process.stdout.fileno()
        os.set_blocking(self._to_bot, False)
        self._outgoing = bytearray()
        self._incoming = bytearray()
        self._loaded = False
        self._turn = 0
        self._seconds_left = self.limits.match_seconds

    def close(self) -> None:
        """Destroy the container. Safe to call twice."""
        process, self._process = self._process, None
        if process is None:
            return
        # Hang up first, then remove the container. The other way round can deadlock: if the
        # bot flooded its output, Docker waits for us to read it while we wait for Docker.
        process.kill()
        process.wait()
        try:
            # --force: the bot may be in an infinite loop, so don't wait for it to exit.
            subprocess.run(
                ["docker", "rm", "--force", self._name],
                capture_output=True,
                timeout=self.limits.boot_seconds,
            )
        except subprocess.TimeoutExpired:
            raise SandboxError(f"Docker couldn't remove container {self._name}") from None
        for pipe in (process.stdin, process.stdout, process.stderr):
            if pipe:
                with contextlib.suppress(OSError):
                    pipe.close()

    def __enter__(self) -> SandboxedBot:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # --- playing --------------------------------------------------------------------------

    def __call__(self, observation: dict[str, Any]) -> Any:
        """Ask for one move. Raises BotError (missed turn) or BotDisqualifiedError (forfeit)."""
        self.launch()
        if not self._loaded:
            self._load()
        if self._seconds_left <= 0:
            raise BotDisqualifiedError(
                f"used up its {self.limits.match_seconds:g}s of thinking time for the match"
            )

        self._turn += 1
        self._send({"n": self._turn, "obs": observation})
        started = time.monotonic()
        try:
            while True:
                deadline = started + self.limits.turn_seconds
                reply = self._receive(deadline)
                # A late answer to an earlier turn is stale: skip it and keep waiting.
                if reply.get("n") == self._turn:
                    break
        except TimeoutError:
            raise BotError(f"no move within {self.limits.turn_seconds:g}s") from None
        finally:
            self._seconds_left -= time.monotonic() - started
        if "error" in reply:
            raise BotError(_printable(reply["error"]))
        return reply.get("action")

    def _load(self) -> None:
        """Wait for the container to boot, then send it the bot's code."""
        try:
            booted = self._receive(time.monotonic() + self.limits.boot_seconds)
        except (TimeoutError, BotDisqualifiedError):
            booted = {}
        if not booted.get("booted"):  # no bot code has run yet, so this can't be its fault
            raise SandboxError(f"the container didn't start: {self._docker_errors()}")

        self._send({"source": self.source})
        try:
            reply = self._receive(time.monotonic() + self.limits.load_seconds)
        except TimeoutError:
            raise BotDisqualifiedError(
                f"didn't finish loading within {self.limits.load_seconds:g}s"
            ) from None
        if not reply.get("loaded"):
            raise BotDisqualifiedError(f"failed to load: {_printable(reply.get('error'))}")
        self._loaded = True

    def _docker_errors(self) -> str:
        self._process.kill()
        return self._process.stderr.read(2000).decode(errors="replace").strip() or "no details"

    # --- talking to the container -----------------------------------------------------------

    def _send(self, message: dict[str, Any]) -> None:
        """Queue a message. _receive() does the writing, so that it obeys the deadline too."""
        self._outgoing += json.dumps(message, separators=(",", ":")).encode() + b"\n"

    def _receive(self, deadline: float) -> dict[str, Any]:
        """Return the next JSON object the bot sends, skipping lines that aren't one."""
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            end = self._incoming.find(b"\n")
            if end >= 0:
                line = bytes(self._incoming[:end])
                del self._incoming[: end + 1]
                message = _parse(line)
                if message is not None:
                    return message
                continue
            if len(self._incoming) > self.limits.reply_bytes:
                raise BotDisqualifiedError(f"sent more than {self.limits.reply_bytes} bytes")

            writing = [self._to_bot] if self._outgoing else []
            readable, writable, _ = select.select([self._from_bot], writing, [], remaining)
            if readable:
                chunk = os.read(self._from_bot, 65536)
                if not chunk:
                    # If Docker itself stopped, every container dies, and no bot is to blame.
                    if not _docker_is_running():
                        raise SandboxError("Docker stopped in the middle of the match")
                    raise BotDisqualifiedError("its process died (out of memory, or it exited)")
                self._incoming += chunk
            if writable:
                # If the process just died, the next read reports it.
                with contextlib.suppress(BrokenPipeError, BlockingIOError):
                    sent = os.write(self._to_bot, self._outgoing[:65536])
                    del self._outgoing[:sent]


def _docker_is_running() -> bool:
    try:
        command = ["docker", "version", "--format", "{{.Server.Version}}"]
        return subprocess.run(command, capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _parse(line: bytes) -> dict[str, Any] | None:
    try:
        message = json.loads(line)
    except (ValueError, RecursionError):  # RecursionError: thousands of nested brackets
        return None
    return message if isinstance(message, dict) else None


def _printable(text: Any) -> str:
    """Bot-written text, made safe to print: no terminal escape codes, no walls of text."""
    return "".join(c if c.isprintable() else " " for c in str(text)[:300])
