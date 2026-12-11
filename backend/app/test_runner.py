import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from app.schemas import PytestSummary

DEFAULT_TIMEOUT_SECONDS = 10
SUMMARY_PATTERN = re.compile(
    r"(?P<count>\d+)\s+(?P<kind>passed|failed|errors?|skipped)\b"
)


def _write_utf8(path: Path, source: str) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        stream.write(source)


def _decode_output(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def _counts(output: str) -> tuple[int, int, int, int]:
    for line in reversed(output.splitlines()):
        matches = list(SUMMARY_PATTERN.finditer(line))
        if matches:
            values = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}
            for match in matches:
                kind = match.group("kind")
                if kind in {"error", "errors"}:
                    kind = "errors"
                values[kind] += int(match.group("count"))
            return (
                values["passed"],
                values["failed"],
                values["errors"],
                values["skipped"],
            )
    if "ERROR collecting" in output or "No tests ran" in output:
        return 0, 0, 1, 0
    return 0, 0, 0, 0


def run_pytest(
    module_name: str,
    candidate_source: str,
    test_module_name: str | None,
    test_source: str | None,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
) -> PytestSummary:
    if test_module_name is None or test_source is None:
        raise ValueError("A Test Module is required to run Pytest.")
    if timeout_seconds < 1:
        raise ValueError("The Pytest timeout must be a positive number of seconds.")

    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="code-quality-workbench-") as directory:
        test_directory = Path(directory)
        _write_utf8(test_directory / module_name, candidate_source)
        _write_utf8(test_directory / test_module_name, test_source)
        environment = os.environ.copy()
        environment.pop("PYTHONPATH", None)
        environment["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["RADONFILESENCODING"] = "UTF-8"
        command = [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            test_module_name,
        ]
        timed_out = False
        exit_code: int | None
        stdout = ""
        stderr = ""
        try:
            result = subprocess.run(
                command,
                cwd=test_directory,
                env=environment,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                check=False,
            )
            stdout = result.stdout
            stderr = result.stderr
            exit_code = result.returncode
        except subprocess.TimeoutExpired as error:
            timed_out = True
            stdout = _decode_output(error.stdout)
            stderr = _decode_output(error.stderr)
            exit_code = None

    passed, failed, errors, skipped = _counts(stdout + "\n" + stderr)
    if timed_out and passed + failed + errors == 0:
        errors = 1
    collected = passed + failed + errors + skipped
    pass_rate = passed / collected if collected else 0.0
    duration_ms = round((time.perf_counter() - started) * 1000)
    return PytestSummary(
        passed=passed,
        failed=failed,
        errors=errors,
        skipped=skipped,
        collected=collected,
        test_pass_rate=pass_rate,
        stdout=stdout,
        stderr=stderr,
        duration_ms=duration_ms,
        timed_out=timed_out,
        exit_code=exit_code,
    )
