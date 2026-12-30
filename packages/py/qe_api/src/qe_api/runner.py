"""Killable processes with bounded transport, deadline and concurrent worker slots."""

import json
import subprocess
import sys
import tempfile
import threading
import time

PREFIX = b"@progress "


class WorkerError(Exception):
    def __init__(self, code, message, status=500):
        self.code, self.message, self.status = code, message, status


class _Errors(threading.Thread):
    """Drain the worker's stderr: count its bytes and pass on progress lines.

    A pipe and a thread work the same on Windows and Linux, and the byte count
    keeps the limit without storing the text.
    """

    def __init__(self, stream, callback):
        super().__init__(daemon=True)
        self.stream, self.callback, self.size = stream, callback, 0
        self.start()

    def run(self):
        for line in iter(lambda: self.stream.readline(65536), b""):
            self.size += len(line)
            if self.callback and line.startswith(PREFIX):
                try:
                    self.callback(json.loads(line[len(PREFIX):]))
                except ValueError:
                    continue


class Runner:
    def __init__(
        self,
        timeout_s=120,  # an hourly year of PV takes roughly 15 s, more on a slow machine
        max_workers=2,
        command=None,
        max_input_bytes=10_000_000,
        max_output_bytes=64_000_000,
        max_stderr_bytes=1_000_000,
    ):
        # Resource policy, not engineering constants. Override for local capacity/tests.
        if (
            timeout_s <= 0
            or max_workers < 1
            or min(max_input_bytes, max_output_bytes, max_stderr_bytes) < 1
        ):
            raise ValueError("Positive timeout, worker count and byte limits required")
        self.timeout_s = timeout_s
        self.slots = threading.BoundedSemaphore(max_workers)
        self.command = command or [sys.executable, "-m", "qe_api.worker"]
        self.max_input_bytes, self.max_output_bytes = max_input_bytes, max_output_bytes
        self.max_stderr_bytes = max_stderr_bytes

    def _slot(self, cancel, wait):
        while not self.slots.acquire(timeout=0.05 if wait else 0):
            if cancel is not None and cancel.is_set():
                raise WorkerError("STUDY_CANCELLED", "Cancelled before it started", 409)
            if not wait:
                raise WorkerError(
                    "STUDY_BUSY", "All study workers are busy; retry later", 429
                )

    def run(self, payload, *, cancel=None, wait=False, on_start=None, on_progress=None, timeout_s=None):
        """cancel: threading.Event that kills the process. wait: queue for a slot.

        timeout_s: another limit for a job that is many studies in one.
        on_progress receives each JSON line the worker prefixes with @progress on stderr.
        """
        self._slot(cancel, wait)
        try:
            encoded = json.dumps(payload, allow_nan=False).encode("utf-8")
            if len(encoded) > self.max_input_bytes:
                raise WorkerError(
                    "INPUT_LIMIT", "Study transport exceeds configured byte limit", 413
                )
            # Temporary transport avoids deadlocked pipes and unbounded communicate buffers.
            # It never writes project data. Output is monitored and killed at the byte limit.
            with (
                tempfile.TemporaryFile() as source,
                tempfile.TemporaryFile() as output,
            ):
                source.write(encoded)
                source.seek(0)
                deadline = time.monotonic() + (timeout_s or self.timeout_s)
                if on_start:
                    on_start()
                with subprocess.Popen(
                    self.command, stdin=source, stdout=output, stderr=subprocess.PIPE
                ) as process:
                    errors = _Errors(process.stderr, on_progress)
                    while True:
                        output.seek(0, 2)
                        if (
                            output.tell() > self.max_output_bytes
                            or errors.size > self.max_stderr_bytes
                        ):
                            process.kill()
                            process.wait()
                            raise WorkerError(
                                "RESULT_LIMIT",
                                "Study worker exceeded transport byte limit",
                                413,
                            )
                        if cancel is not None and cancel.is_set():
                            process.kill()
                            process.wait()
                            raise WorkerError(
                                "STUDY_CANCELLED", "Cancelled by the user", 409
                            )
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            process.kill()
                            process.wait()
                            raise WorkerError(
                                "STUDY_TIMEOUT",
                                "Study exceeded the configured execution limit",
                                504,
                            )
                        try:
                            process.wait(timeout=min(remaining, 0.02))
                            break
                        except subprocess.TimeoutExpired:
                            pass
                    errors.join(timeout=5)
                    output.seek(0, 2)
                    if (
                        output.tell() > self.max_output_bytes
                        or errors.size > self.max_stderr_bytes
                    ):
                        raise WorkerError(
                            "RESULT_LIMIT",
                            "Study worker exceeded transport byte limit",
                            413,
                        )
                    if process.returncode != 0:
                        raise WorkerError(
                            "WORKER_FAILURE", "Study worker exited unsuccessfully"
                        )
                    output.seek(0)
                    try:
                        value = json.loads(output.read(self.max_output_bytes + 1))
                        if not isinstance(value, dict) or not (
                            "result" in value or value.get("error")
                        ):
                            raise ValueError("Invalid worker envelope")
                        return value
                    except (ValueError, UnicodeError) as exc:
                        raise WorkerError(
                            "WORKER_FAILURE", "Study worker returned invalid JSON"
                        ) from exc
        except OSError as exc:
            raise WorkerError("WORKER_FAILURE", "Could not start study worker") from exc
        finally:
            self.slots.release()
