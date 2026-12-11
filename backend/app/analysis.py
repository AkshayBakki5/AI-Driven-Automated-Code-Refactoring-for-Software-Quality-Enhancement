import ast
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from radon.complexity import cc_visit
from radon.metrics import mi_visit
from radon.raw import analyze as analyze_raw

from app.schemas import BaselineMetrics, SmellFinding
from app.smell_rules import detect_custom_smells

os.environ["RADONFILESENCODING"] = "UTF-8"
RUFF_TIMEOUT_SECONDS = 10
RUFF_RULES = "F401,F841,ARG001"


class InvalidSourceError(ValueError):
    pass


class RuffUnavailableError(RuntimeError):
    pass


class RuffExecutionError(RuntimeError):
    pass


@dataclass(frozen=True)
class BaselineAnalysis:
    metrics: BaselineMetrics
    findings: list[SmellFinding]


def _ruff_executable() -> str:
    executable = shutil.which("ruff")
    if executable is not None:
        return executable

    local_executable = Path(sys.executable).with_name(
        "ruff.exe" if os.name == "nt" else "ruff"
    )
    if local_executable.is_file():
        return str(local_executable)

    raise RuffUnavailableError(
        "Ruff was not found. Install the backend requirements in the active environment."
    )


def _ruff_findings(
    source_code: str,
    module_name: str,
    tree: ast.Module,
) -> list[SmellFinding]:
    command = [
        _ruff_executable(),
        "check",
        "--output-format",
        "json",
        "--select",
        RUFF_RULES,
        "--stdin-filename",
        module_name,
        "-",
    ]
    try:
        result = subprocess.run(
            command,
            input=source_code,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=RUFF_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise RuffExecutionError(
            f"Ruff exceeded the {RUFF_TIMEOUT_SECONDS}-second scan timeout."
        ) from error
    except OSError as error:
        raise RuffExecutionError(f"Ruff could not be started: {error}") from error

    if result.returncode not in (0, 1):
        message = result.stderr.strip() or "Ruff returned an unexpected exit status."
        raise RuffExecutionError(message)

    try:
        diagnostics: Any = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuffExecutionError("Ruff returned invalid JSON diagnostics.") from error
    if not isinstance(diagnostics, list):
        raise RuffExecutionError("Ruff returned an unexpected diagnostics shape.")

    findings: list[SmellFinding] = []
    for diagnostic in diagnostics:
        if not isinstance(diagnostic, dict):
            raise RuffExecutionError("Ruff returned a malformed diagnostic.")

        code = diagnostic.get("code")
        message = diagnostic.get("message")
        location = diagnostic.get("location")
        if (
            not isinstance(code, str)
            or not isinstance(message, str)
            or not isinstance(location, dict)
            or not isinstance(location.get("row"), int)
        ):
            raise RuffExecutionError("Ruff returned an incomplete diagnostic.")

        symbol_match = re.search(r"[`']([^`']+)[`']", message)
        symbol = symbol_match.group(1) if symbol_match else None
        line = location["row"]
        rule_id = {"F401": "R3", "F841": "R4", "ARG001": "R4"}.get(code)
        if rule_id is None:
            continue
        findings.append(
            SmellFinding(
                rule_id=rule_id,
                line=line,
                column=location.get("column")
                if isinstance(location.get("column"), int)
                else None,
                symbol=symbol,
                severity="medium",
                reason=" ".join(message.split()),
                source="ruff",
                high_risk=False,
            )
        )
    return findings


def _deduplicate_findings(
    findings: list[SmellFinding],
) -> list[SmellFinding]:
    unique = {finding.finding_id: finding for finding in findings}
    return sorted(
        unique.values(),
        key=lambda finding: (
            finding.line,
            finding.rule_id,
            finding.symbol or "",
            finding.source,
        ),
    )


def analyze_source(source_code: str, module_name: str) -> BaselineAnalysis:
    normalized_source = source_code.removeprefix("\ufeff")
    try:
        tree = ast.parse(normalized_source, filename=module_name)
    except SyntaxError as error:
        line = error.lineno or 1
        detail = error.msg or "Invalid Python syntax."
        raise InvalidSourceError(f"Invalid Python syntax at line {line}: {detail}") from error

    blocks = cc_visit(normalized_source)
    max_cc = max(
        (
            max(
                getattr(block, "complexity", 0),
                getattr(block, "real_complexity", 0),
            )
            for block in blocks
        ),
        default=0,
    )
    metrics = BaselineMetrics(
        max_cc=max_cc,
        mi=mi_visit(normalized_source, multi=True),
        sloc=analyze_raw(normalized_source).sloc,
    )
    findings = _deduplicate_findings(
        _ruff_findings(normalized_source, module_name, tree)
        + detect_custom_smells(tree)
    )
    return BaselineAnalysis(metrics=metrics, findings=findings)
