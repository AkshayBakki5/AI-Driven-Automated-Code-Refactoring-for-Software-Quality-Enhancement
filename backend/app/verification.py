import ast
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from time import perf_counter
from uuid import uuid4

from app.ai_stub import RefactorProvider, RefactorProviderError, get_refactor_provider
from app.analysis import (
    BaselineAnalysis,
    InvalidSourceError,
    RuffExecutionError,
    RuffUnavailableError,
    analyze_source,
)
from app.deterministic_refactor import UnsafeRefactorError, apply_tier1_refactor
from app.diff_utils import UnknownHunkError, build_diff_hunks, reconstruct_candidate
from app.ollama_provider import OllamaRefactorProvider, OllamaUnavailableError
from app.refactoring import (
    InvalidTriageScopeError,
    SnapshotNotFoundError,
    resolve_refactor_scope,
)
from app.schemas import (
    RefactorReverificationRequest,
    RefactorVerificationRequest,
    RefactorVerificationResponse,
    SmellFinding,
    SmellStepAudit,
    VerificationMetrics,
)
from app.snapshots import BaselineSnapshot, snapshot_store
from app.test_runner import PytestSummary, run_pytest
from app.verification_store import verification_store

RULE_ORDER = {f"R{number}": number for number in range(1, 9)}
DEFENSIVE_HARDENING_RULES = {"R1", "R2", "R5"}
DEFENSIVE_MI_TOLERANCE = 5.0


@dataclass(frozen=True)
class CandidateCheck:
    passed: bool
    reason: str
    pytest: PytestSummary | None
    before: BaselineAnalysis | None
    after: BaselineAnalysis | None


def _debt_minutes(findings: list[SmellFinding]) -> int:
    return sum(finding.debt_minutes for finding in findings)


def _verification_metrics(
    source: str,
    snapshot: BaselineSnapshot,
) -> VerificationMetrics:
    analysis = analyze_source(source, snapshot.module_name)
    return VerificationMetrics(
        max_cc=analysis.metrics.max_cc,
        mi=analysis.metrics.mi,
        sloc=analysis.metrics.sloc,
        smell_count=len(analysis.findings),
        sqale_debt_minutes=_debt_minutes(analysis.findings),
    )


def _line_mapping(before: str, after: str) -> dict[int, int]:
    old_lines = before.splitlines()
    new_lines = after.splitlines()
    mapping: dict[int, int] = {}
    matcher = SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        old_count = old_end - old_start
        new_count = new_end - new_start
        if tag == "equal":
            for offset in range(old_count):
                mapping[old_start + offset + 1] = new_start + offset + 1
        elif tag == "replace" and old_count and new_count:
            for offset in range(old_count):
                mapping[old_start + offset + 1] = (
                    new_start + min(offset, new_count - 1) + 1
                )
    return mapping


def _advance_line_map(
    original_to_current: dict[int, int],
    current_source: str,
    candidate_source: str,
) -> dict[int, int]:
    current_to_candidate = _line_mapping(current_source, candidate_source)
    return {
        original_line: current_to_candidate[current_line]
        for original_line, current_line in original_to_current.items()
        if current_line in current_to_candidate
    }


def excluded_symbols_preserved(
    original_source: str,
    candidate_source: str,
    excluded_symbols: list[str] | tuple[str, ...],
) -> bool:
    symbols = set(excluded_symbols)
    if not symbols:
        return True

    def fingerprints(source: str) -> dict[str, list[str]]:
        tree = ast.parse(source)
        parents: dict[ast.AST, ast.AST] = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                parents[child] = parent
        result = {symbol: [] for symbol in symbols}
        for node in ast.walk(tree):
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and node.name in symbols
            ):
                result[node.name].append(ast.dump(node, include_attributes=False))
            if isinstance(node, ast.arg) and node.arg in symbols:
                result[node.arg].append(ast.dump(node, include_attributes=False))
            if isinstance(node, ast.Name) and node.id in symbols:
                parent = parents.get(node)
                while parent is not None and not isinstance(parent, ast.stmt):
                    parent = parents.get(parent)
                if isinstance(parent, ast.stmt):
                    result[node.id].append(ast.dump(parent, include_attributes=False))
        return {name: sorted(values) for name, values in result.items()}

    try:
        return fingerprints(original_source) == fingerprints(candidate_source)
    except SyntaxError:
        return False


def _gate_b_passes(
    before_source: str,
    after_source: str,
    module_name: str,
    target_rules: str | list[str] | tuple[str, ...],
) -> tuple[bool, str, BaselineAnalysis, BaselineAnalysis]:
    before = analyze_source(before_source, module_name)
    after = analyze_source(after_source, module_name)
    rules = {target_rules} if isinstance(target_rules, str) else set(target_rules)
    before_counts = Counter(finding.rule_id for finding in before.findings)
    after_counts = Counter(finding.rule_id for finding in after.findings)
    increases = {
        rule: after_counts[rule] - count
        for rule, count in before_counts.items()
        if after_counts[rule] > count
    }
    new_rules = {
        rule: count
        for rule, count in after_counts.items()
        if rule not in before_counts and count > 0
    }
    if increases or new_rules:
        return False, "Gate B failed: one or more smell counts increased.", before, after
    allowed_cc_increase = 1 if rules == {"R5"} else 0
    if after.metrics.max_cc > before.metrics.max_cc + allowed_cc_increase:
        return False, "Gate B failed: Max Cyclomatic Complexity increased.", before, after
    selected_smell_removed = any(
        after_counts[rule] < before_counts[rule] for rule in rules
    )
    if not selected_smell_removed:
        smell_status = (
            "the selected smell remains"
            if len(rules) == 1
            else "no selected smell was eliminated"
        )
        return (
            False,
            f"Gate B failed: {smell_status} and no SQALE debt was reduced.",
            before,
            after,
        )
    if _debt_minutes(after.findings) >= _debt_minutes(before.findings):
        return False, "Gate B failed: SQALE debt did not strictly decrease.", before, after
    if rules & DEFENSIVE_HARDENING_RULES:
        if after.metrics.mi < before.metrics.mi - DEFENSIVE_MI_TOLERANCE:
            return (
                False,
                "Gate B failed: defensive-hardening MI decreased beyond the 5-point tolerance.",
                before,
                after,
            )
    elif after.metrics.mi < before.metrics.mi:
        return False, "Gate B failed: Maintainability Index decreased.", before, after

    radon_improved = (
        after.metrics.max_cc < before.metrics.max_cc
        or after.metrics.mi > before.metrics.mi
    )
    if not selected_smell_removed and not radon_improved:
        return (
            False,
            "Gate B failed: no selected smell was eliminated and no Radon metric strictly improved.",
            before,
            after,
        )
    return True, "Gate B passed with zero regressions and a strict improvement.", before, after


def _check_candidate(
    baseline_source: str,
    working_source: str,
    candidate_source: str,
    snapshot: BaselineSnapshot,
    target_rules: str | list[str] | tuple[str, ...],
    excluded_symbols: list[str],
) -> CandidateCheck:
    try:
        ast.parse(candidate_source, filename=snapshot.module_name)
    except SyntaxError as error:
        return CandidateCheck(
            False,
            f"Gate A failed: invalid Python syntax at line {error.lineno}.",
            None,
            None,
            None,
        )

    if not excluded_symbols_preserved(
        baseline_source,
        candidate_source,
        excluded_symbols,
    ):
        return CandidateCheck(
            False,
            "Gate A failed: one or more Excluded Symbols changed.",
            None,
            None,
            None,
        )

    pytest_result = None
    if _has_test_suite(snapshot):
        pytest_result = run_pytest(
            snapshot.module_name,
            candidate_source,
            snapshot.test_module_name,
            snapshot.test_source_code,
        )
        if (
            pytest_result.timed_out
            or pytest_result.exit_code != 0
            or pytest_result.test_pass_rate != 1.0
            or pytest_result.collected == 0
        ):
            if pytest_result.timed_out:
                reason = "Gate A failed: Pytest exceeded its 10-second timeout."
            else:
                reason = (
                    "Gate A failed: the complete Test Module did not pass "
                    f"({pytest_result.passed}/{pytest_result.collected} tests passed)."
                )
            return CandidateCheck(False, reason, pytest_result, None, None)

    try:
        passed, reason, before, after = _gate_b_passes(
            working_source,
            candidate_source,
            snapshot.module_name,
            target_rules,
        )
    except (InvalidSourceError, RuffExecutionError, RuffUnavailableError) as error:
        return CandidateCheck(
            False,
            f"Gate B analysis failed: {error}",
            pytest_result,
            None,
            None,
        )
    return CandidateCheck(passed, reason, pytest_result, before, after)


def _candidate_pass_reason(check: CandidateCheck) -> str:
    if check.pytest is None:
        return f"Static safety checks passed; Pytest was not run. {check.reason}"
    return f"Gate A passed; {check.reason}"


def _failure_feedback(check: CandidateCheck) -> str:
    details = [check.reason]
    if check.pytest is not None:
        output = (check.pytest.stdout + "\n" + check.pytest.stderr).strip()
        if output:
            details.append("Pytest output:\n" + output[-3000:])
    return "\n\n".join(details)


def _engine_for(finding: SmellFinding) -> str:
    return finding.tier


def _audit(
    finding: SmellFinding,
    status: str,
    reason: str,
    debt_saved: int = 0,
) -> SmellStepAudit:
    return SmellStepAudit(
        finding_id=finding.finding_id,
        rule_id=finding.rule_id,
        tier=finding.tier,
        status=status,
        reason=reason,
        debt_minutes_saved=debt_saved,
        engine_attribution=_engine_for(finding),
    )


def _response_attribution(
    audit_log: list[SmellStepAudit],
    run_mode: str,
) -> str:
    if run_mode == "raw_ollama":
        return "raw_ollama"
    engines = {
        step.engine_attribution
        for step in audit_log
        if step.status == "committed"
    }
    if not engines:
        return "advisory_only" if audit_log and all(
            step.engine_attribution == "advisory_only" for step in audit_log
        ) else "none"
    if len(engines) > 1:
        return "mixed"
    return next(iter(engines))


def _make_response(
    *,
    snapshot: BaselineSnapshot,
    selected_smell_ids: list[str],
    run_mode: str,
    model_used: str | None,
    verdict: str,
    candidate_source: str,
    audit_log: list[SmellStepAudit],
    metrics_before: VerificationMetrics,
    metrics_after: VerificationMetrics,
    pytest_result: PytestSummary | None,
    excluded_symbols: list[str],
    rollback_reason: str | None,
    selected_smells_fixed: list[str],
    started: float,
) -> RefactorVerificationResponse:
    verification_id = str(uuid4())
    response = RefactorVerificationResponse(
        verification_id=verification_id,
        snapshot_id=snapshot.snapshot_id,
        module_name=snapshot.module_name,
        selected_smell_ids=selected_smell_ids,
        selected_smells_fixed=list(dict.fromkeys(selected_smells_fixed)),
        run_mode=run_mode,
        model_used=model_used,
        verdict=verdict,
        candidate_source=candidate_source,
        diff_hunks=build_diff_hunks(snapshot.source_code, candidate_source),
        audit_log=audit_log,
        metrics_before=metrics_before,
        metrics_after=metrics_after,
        pytest=pytest_result,
        excluded_symbols_preserved=excluded_symbols_preserved(
            snapshot.source_code,
            candidate_source,
            excluded_symbols,
        ),
        engine_attribution=_response_attribution(audit_log, run_mode),
        rollback_reason=rollback_reason,
        duration_ms=round((perf_counter() - started) * 1000),
    )
    verification_store.put(response)
    return response


def _baseline_metrics(snapshot: BaselineSnapshot) -> VerificationMetrics:
    return _verification_metrics(snapshot.source_code, snapshot)


def _has_test_suite(snapshot: BaselineSnapshot) -> bool:
    return (
        snapshot.test_module_name is not None
        and snapshot.test_source_code is not None
        and bool(snapshot.test_source_code.strip())
    )


def _verify_raw_ollama(
    request: RefactorVerificationRequest,
    snapshot: BaselineSnapshot,
    selected: list[SmellFinding],
    skipped: list[SmellFinding],
    excluded_symbols: list[str],
    provider: RefactorProvider,
    baseline_metrics: VerificationMetrics,
    started: float,
) -> RefactorVerificationResponse:
    actionable = [
        finding
        for finding in selected
        if finding.auto_fixable and finding.tier != "advisory_only"
    ]
    audit_log: list[SmellStepAudit] = [
        _audit(
            finding,
            "skipped_rolled_back",
            "Advisory-only findings are warnings and are never auto-mutated.",
        )
        for finding in selected
        if finding.tier == "advisory_only"
    ]
    if not actionable:
        return _make_response(
            snapshot=snapshot,
            selected_smell_ids=request.selected_smell_ids,
            run_mode=request.run_mode,
            model_used=None,
            verdict="Rolled Back",
            candidate_source=snapshot.source_code,
            audit_log=audit_log,
            metrics_before=baseline_metrics,
            metrics_after=baseline_metrics,
            pytest_result=None,
            excluded_symbols=excluded_symbols,
            rollback_reason="No actionable smell findings were selected.",
            selected_smells_fixed=[],
            started=started,
        )

    try:
        candidate = provider.generate(
            snapshot.source_code,
            actionable,
            skipped
            + [
                finding
                for finding in selected
                if finding.tier == "advisory_only"
            ],
            excluded_symbols,
            request.run_mode,
            model=request.ollama_model,
        )
    except OllamaUnavailableError:
        raise
    except RefactorProviderError as error:
        reason = f"Raw Ollama generation failed: {error}"
        audit_log.extend(
            _audit(finding, "skipped_rolled_back", reason)
            for finding in actionable
        )
        return _make_response(
            snapshot=snapshot,
            selected_smell_ids=request.selected_smell_ids,
            run_mode=request.run_mode,
            model_used=getattr(provider, "last_model", None),
            verdict="Rolled Back",
            candidate_source=snapshot.source_code,
            audit_log=audit_log,
            metrics_before=baseline_metrics,
            metrics_after=baseline_metrics,
            pytest_result=None,
            excluded_symbols=excluded_symbols,
            rollback_reason=reason,
            selected_smells_fixed=[],
            started=started,
        )

    check = _check_candidate(
        snapshot.source_code,
        snapshot.source_code,
        candidate,
        snapshot,
        [finding.rule_id for finding in actionable],
        excluded_symbols,
    )
    if not check.passed:
        audit_log.extend(
            _audit(finding, "skipped_rolled_back", check.reason)
            for finding in actionable
        )
        return _make_response(
            snapshot=snapshot,
            selected_smell_ids=request.selected_smell_ids,
            run_mode=request.run_mode,
            model_used=getattr(provider, "last_model", None),
            verdict="Rolled Back",
            candidate_source=snapshot.source_code,
            audit_log=audit_log,
            metrics_before=baseline_metrics,
            metrics_after=baseline_metrics,
            pytest_result=check.pytest,
            excluded_symbols=excluded_symbols,
            rollback_reason=check.reason,
            selected_smells_fixed=[],
            started=started,
        )

    assert check.before is not None and check.after is not None
    before_counts = Counter(finding.rule_id for finding in check.before.findings)
    after_counts = Counter(finding.rule_id for finding in check.after.findings)
    reductions = {
        rule: max(before_counts[rule] - after_counts[rule], 0)
        for rule in {finding.rule_id for finding in actionable}
    }
    fixed_rules = sorted(
        (rule for rule, count in reductions.items() if count > 0),
        key=lambda rule: RULE_ORDER.get(rule, 99),
    )
    for finding in actionable:
        if reductions[finding.rule_id] > 0:
            reductions[finding.rule_id] -= 1
            audit_log.append(
                _audit(
                    finding,
                    "committed",
                    _candidate_pass_reason(check),
                    finding.debt_minutes,
                )
            )
        else:
            audit_log.append(
                _audit(
                    finding,
                    "skipped_rolled_back",
                    "The selected finding remains in the single-shot candidate.",
                )
            )
    has_committed = any(entry.status == "committed" for entry in audit_log)
    has_skipped = any(
        entry.status == "skipped_rolled_back" for entry in audit_log
    )
    verdict = "Partial Accepted" if has_committed and has_skipped else "Accepted"
    after_metrics = VerificationMetrics(
        max_cc=check.after.metrics.max_cc,
        mi=check.after.metrics.mi,
        sloc=check.after.metrics.sloc,
        smell_count=len(check.after.findings),
        sqale_debt_minutes=_debt_minutes(check.after.findings),
    )
    return _make_response(
        snapshot=snapshot,
        selected_smell_ids=request.selected_smell_ids,
        run_mode=request.run_mode,
        model_used=getattr(provider, "last_model", None),
        verdict=verdict,
        candidate_source=candidate,
        audit_log=audit_log,
        metrics_before=baseline_metrics,
        metrics_after=after_metrics,
        pytest_result=check.pytest,
        excluded_symbols=excluded_symbols,
        rollback_reason=(
            "Some selected findings were not eliminated in the accepted single-shot candidate."
            if verdict == "Partial Accepted"
            else None
        ),
        selected_smells_fixed=fixed_rules,
        started=started,
    )


def verify_refactor(
    request: RefactorVerificationRequest,
    provider: RefactorProvider | None = None,
) -> RefactorVerificationResponse:
    started = perf_counter()
    snapshot, scope = resolve_refactor_scope(
        request.snapshot_id,
        request.selected_smell_ids,
        request.skipped_smell_ids,
        request.excluded_symbols,
        request.run_mode,
    )
    baseline_metrics = _baseline_metrics(snapshot)
    selected = sorted(
        scope.selected_smells,
        key=lambda finding: (
            1 if finding.tier == "tier2_scoped_ai" else
            2 if finding.tier == "advisory_only" else 0,
            RULE_ORDER.get(finding.rule_id, 99),
            -finding.line,
            -(finding.column or 0),
        ),
    )
    active_provider = provider or (
        OllamaRefactorProvider()
        if request.run_mode in {"ollama_verified", "raw_ollama"}
        else get_refactor_provider()
    )
    if request.run_mode == "raw_ollama":
        return _verify_raw_ollama(
            request,
            snapshot,
            selected,
            scope.skipped_smells,
            scope.excluded_symbols,
            active_provider,
            baseline_metrics,
            started,
        )

    if not selected:
        return _make_response(
            snapshot=snapshot,
            selected_smell_ids=request.selected_smell_ids,
            run_mode=request.run_mode,
            model_used=None,
            verdict="Rolled Back",
            candidate_source=snapshot.source_code,
            audit_log=[],
            metrics_before=baseline_metrics,
            metrics_after=baseline_metrics,
            pytest_result=None,
            excluded_symbols=scope.excluded_symbols,
            rollback_reason="No smell findings were selected.",
            selected_smells_fixed=[],
            started=started,
        )

    baseline = snapshot.source_code
    working = baseline
    audit_log: list[SmellStepAudit] = []
    selected_smells_fixed: list[str] = []
    line_map = {line: line for line in range(1, len(baseline.splitlines()) + 1)}
    last_pytest: PytestSummary | None = None

    for finding in selected:
        if finding.tier == "advisory_only":
            audit_log.append(
                _audit(
                    finding,
                    "skipped_rolled_back",
                    "Advisory-only findings are warnings and are never auto-mutated.",
                )
            )
            continue
        if (
            request.run_mode == "tier1_only"
            and finding.tier == "tier2_scoped_ai"
        ):
            audit_log.append(
                _audit(
                    finding,
                    "skipped_rolled_back",
                    "Tier 1-only mode intentionally skips Tier 2 AI refactoring.",
                )
            )
            continue

        if finding.tier == "tier1_deterministic":
            current_line = line_map.get(finding.line, finding.line)
            try:
                edit = apply_tier1_refactor(
                    working,
                    finding,
                    scope.excluded_symbols,
                    current_line=current_line,
                )
            except (SyntaxError, UnsafeRefactorError) as error:
                audit_log.append(
                    _audit(
                        finding,
                        "skipped_rolled_back",
                        f"Tier 1 could not safely apply the edit: {error}",
                    )
                )
                continue
            candidate = edit.source
            if not edit.changed:
                audit_log.append(
                    _audit(finding, "skipped_rolled_back", edit.reason)
                )
                continue
        else:
            try:
                candidate = active_provider.generate(
                    working,
                    [finding],
                    [],
                    scope.excluded_symbols,
                    request.run_mode,
                    model=request.ollama_model,
                )
            except OllamaUnavailableError:
                raise
            except RefactorProviderError as error:
                audit_log.append(
                    _audit(
                        finding,
                        "skipped_rolled_back",
                        f"Tier 2 provider failed: {error}",
                    )
                )
                continue

        check = _check_candidate(
            baseline,
            working,
            candidate,
            snapshot,
            finding.rule_id,
            scope.excluded_symbols,
        )
        if check.pytest is not None:
            last_pytest = check.pytest

        if (
            not check.passed
            and request.run_mode == "ollama_verified"
            and finding.tier == "tier2_scoped_ai"
        ):
            try:
                candidate = active_provider.generate(
                    working,
                    [finding],
                    [],
                    scope.excluded_symbols,
                    request.run_mode,
                    model=request.ollama_model,
                    failure_feedback=_failure_feedback(check),
                )
            except OllamaUnavailableError:
                raise
            except RefactorProviderError as error:
                check = CandidateCheck(
                    False,
                    f"Tier 2 repair attempt failed: {error}",
                    check.pytest,
                    None,
                    None,
                )
            else:
                check = _check_candidate(
                    baseline,
                    working,
                    candidate,
                    snapshot,
                    finding.rule_id,
                    scope.excluded_symbols,
                )
                if check.pytest is not None:
                    last_pytest = check.pytest

        if not check.passed:
            audit_log.append(
                _audit(finding, "skipped_rolled_back", check.reason)
            )
            continue

        assert check.before is not None and check.after is not None
        before_count = sum(
            item.rule_id == finding.rule_id for item in check.before.findings
        )
        after_count = sum(
            item.rule_id == finding.rule_id for item in check.after.findings
        )
        debt_saved = finding.debt_minutes if after_count < before_count else 0
        if debt_saved:
            selected_smells_fixed.append(finding.rule_id)
        previous = working
        working = candidate
        line_map = _advance_line_map(line_map, previous, working)
        audit_log.append(
            _audit(
                finding,
                "committed",
                _candidate_pass_reason(check),
                debt_saved=debt_saved,
            )
        )

    committed = [entry for entry in audit_log if entry.status == "committed"]
    skipped = [entry for entry in audit_log if entry.status != "committed"]
    if not committed:
        return _make_response(
            snapshot=snapshot,
            selected_smell_ids=request.selected_smell_ids,
            run_mode=request.run_mode,
            model_used=getattr(active_provider, "last_model", None),
            verdict="Rolled Back",
            candidate_source=baseline,
            audit_log=audit_log,
            metrics_before=baseline_metrics,
            metrics_after=baseline_metrics,
            pytest_result=last_pytest,
            excluded_symbols=scope.excluded_symbols,
            rollback_reason=(
                skipped[0].reason
                if skipped
                else "No selected smell passed verification."
            ),
            selected_smells_fixed=[],
            started=started,
        )

    after_metrics = _verification_metrics(working, snapshot)
    verdict = "Partial Accepted" if skipped else "Accepted"
    return _make_response(
        snapshot=snapshot,
        selected_smell_ids=request.selected_smell_ids,
        run_mode=request.run_mode,
        model_used=getattr(active_provider, "last_model", None),
        verdict=verdict,
        candidate_source=working,
        audit_log=audit_log,
        metrics_before=baseline_metrics,
        metrics_after=after_metrics,
        pytest_result=last_pytest,
        excluded_symbols=scope.excluded_symbols,
        rollback_reason=(
            "One or more selected transformations were rolled back; passing edits were retained."
            if verdict == "Partial Accepted"
            else None
        ),
        selected_smells_fixed=selected_smells_fixed,
        started=started,
    )


def reverify_hunks(
    request: RefactorReverificationRequest,
) -> RefactorVerificationResponse:
    started = perf_counter()
    snapshot = snapshot_store.get(request.snapshot_id)
    if snapshot is None:
        raise SnapshotNotFoundError(
            f"Unknown snapshot_id: {request.snapshot_id}"
        )
    findings_by_id = {finding.finding_id: finding for finding in snapshot.findings}
    unknown_ids = [
        finding_id
        for finding_id in request.selected_smell_ids
        if finding_id not in findings_by_id
    ]
    if unknown_ids:
        raise InvalidTriageScopeError(
            f"Finding IDs do not belong to snapshot {request.snapshot_id}: "
            + ", ".join(unknown_ids)
        )
    try:
        hunks = build_diff_hunks(snapshot.source_code, request.candidate_source)
        merged = reconstruct_candidate(
            snapshot.source_code,
            hunks,
            request.accepted_hunk_ids,
        )
    except UnknownHunkError as error:
        raise InvalidTriageScopeError(str(error)) from error

    selected = [
        findings_by_id[finding_id] for finding_id in request.selected_smell_ids
    ]
    selected_rules = [finding.rule_id for finding in selected if finding.auto_fixable]
    baseline_metrics = _baseline_metrics(snapshot)
    check = _check_candidate(
        snapshot.source_code,
        snapshot.source_code,
        merged,
        snapshot,
        selected_rules,
        request.excluded_symbols,
    )
    if not check.passed:
        audit = [
            _audit(finding, "skipped_rolled_back", check.reason)
            for finding in selected
        ]
        return _make_response(
            snapshot=snapshot,
            selected_smell_ids=request.selected_smell_ids,
            run_mode=request.run_mode,
            model_used=request.ollama_model,
            verdict="Rolled Back",
            candidate_source=snapshot.source_code,
            audit_log=audit,
            metrics_before=baseline_metrics,
            metrics_after=baseline_metrics,
            pytest_result=check.pytest,
            excluded_symbols=request.excluded_symbols,
            rollback_reason=check.reason,
            selected_smells_fixed=[],
            started=started,
        )

    assert check.before is not None and check.after is not None
    before_counts = Counter(finding.rule_id for finding in check.before.findings)
    after_counts = Counter(finding.rule_id for finding in check.after.findings)
    reductions = {
        rule: max(before_counts[rule] - after_counts[rule], 0)
        for rule in set(selected_rules)
    }
    fixed_rules = sorted(
        (rule for rule, count in reductions.items() if count > 0),
        key=lambda rule: RULE_ORDER.get(rule, 99),
    )
    audit: list[SmellStepAudit] = []
    for finding in selected:
        if finding.auto_fixable and reductions.get(finding.rule_id, 0) > 0:
            reductions[finding.rule_id] -= 1
            audit.append(
                _audit(
                    finding,
                    "committed",
                    (
                        "Static safety checks passed; Pytest was not run."
                        if check.pytest is None
                        else "This selected change passed Gate A and Gate B."
                    ),
                    finding.debt_minutes,
                )
            )
        elif not finding.auto_fixable:
            audit.append(
                _audit(
                    finding,
                    "skipped_rolled_back",
                    "Advisory-only findings are warnings and are never auto-mutated.",
                )
            )
        else:
            audit.append(
                _audit(
                    finding,
                    "skipped_rolled_back",
                    "The selected finding remains after applying the accepted hunks.",
                )
            )

    has_committed = any(entry.status == "committed" for entry in audit)
    has_skipped = any(
        entry.status == "skipped_rolled_back" for entry in audit
    )
    verdict = "Partial Accepted" if has_committed and has_skipped else "Accepted"
    after_metrics = VerificationMetrics(
        max_cc=check.after.metrics.max_cc,
        mi=check.after.metrics.mi,
        sloc=check.after.metrics.sloc,
        smell_count=len(check.after.findings),
        sqale_debt_minutes=_debt_minutes(check.after.findings),
    )
    return _make_response(
        snapshot=snapshot,
        selected_smell_ids=request.selected_smell_ids,
        run_mode=request.run_mode,
        model_used=request.ollama_model,
        verdict=verdict,
        candidate_source=merged,
        audit_log=audit,
        metrics_before=baseline_metrics,
        metrics_after=after_metrics,
        pytest_result=check.pytest,
        excluded_symbols=request.excluded_symbols,
        rollback_reason=(
            "Some selected smells remain after re-verification."
            if verdict == "Partial Accepted"
            else None
        ),
        selected_smells_fixed=fixed_rules,
        started=started,
    )
