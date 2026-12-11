from app.ai_stub import RefactorProvider, get_refactor_provider
from app.schemas import (
    RefactorCandidateRequest,
    RefactorCandidateResponse,
    RefactorScopePayload,
)
from app.snapshots import BaselineSnapshot, snapshot_store


class SnapshotNotFoundError(LookupError):
    pass


class InvalidTriageScopeError(ValueError):
    pass


def resolve_refactor_scope(
    snapshot_id: str,
    selected_smell_ids: list[str],
    skipped_smell_ids: list[str],
    excluded_symbols: list[str],
    run_mode: str,
) -> tuple[BaselineSnapshot, RefactorScopePayload]:
    snapshot = snapshot_store.get(snapshot_id)
    if snapshot is None:
        raise SnapshotNotFoundError(f"Unknown snapshot_id: {snapshot_id}")

    findings_by_id = {finding.finding_id: finding for finding in snapshot.findings}
    requested_ids = selected_smell_ids + skipped_smell_ids
    unknown_ids = [
        finding_id for finding_id in requested_ids if finding_id not in findings_by_id
    ]
    if unknown_ids:
        raise InvalidTriageScopeError(
            f"Finding IDs do not belong to snapshot {snapshot_id}: "
            + ", ".join(unknown_ids)
        )

    return snapshot, RefactorScopePayload(
        selected_smells=[
            findings_by_id[finding_id] for finding_id in selected_smell_ids
        ],
        skipped_smells=[
            findings_by_id[finding_id] for finding_id in skipped_smell_ids
        ],
        excluded_symbols=excluded_symbols,
        run_mode=run_mode,
    )


def generate_refactor_candidate(
    request: RefactorCandidateRequest,
    provider: RefactorProvider | None = None,
) -> RefactorCandidateResponse:
    snapshot, scope_payload = resolve_refactor_scope(
        request.snapshot_id,
        request.selected_smell_ids,
        request.skipped_smell_ids,
        request.excluded_symbols,
        request.run_mode,
    )

    active_provider = provider or get_refactor_provider()
    candidate_source = active_provider.generate(
        snapshot.source_code,
        scope_payload.selected_smells,
        scope_payload.skipped_smells,
        request.excluded_symbols,
        request.run_mode,
    )
    return RefactorCandidateResponse(
        snapshot_id=snapshot.snapshot_id,
        module_name=snapshot.module_name,
        status="unverified",
        candidate_source=candidate_source,
        scope_payload=scope_payload,
    )
