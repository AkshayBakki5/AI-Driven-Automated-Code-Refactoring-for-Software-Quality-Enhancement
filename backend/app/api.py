from fastapi import APIRouter, HTTPException

from app.ai_stub import RefactorProviderError
from app.analysis import (
    InvalidSourceError,
    RuffExecutionError,
    RuffUnavailableError,
    analyze_source,
)
from app.exports import export_verification
from app.ollama_provider import (
    OllamaUnavailableError,
    check_ollama_status,
)
from app.refactoring import (
    InvalidTriageScopeError,
    SnapshotNotFoundError,
    generate_refactor_candidate,
)
from app.sample_loader import SampleNotFoundError, list_samples, load_sample
from app.schemas import (
    OllamaStatusResponse,
    RefactorCandidateRequest,
    RefactorCandidateResponse,
    RefactorExportRequest,
    RefactorExportResponse,
    RefactorReverificationRequest,
    RefactorVerificationRequest,
    RefactorVerificationResponse,
    SampleSummary,
    ScanRequest,
    ScanResponse,
)
from app.snapshots import snapshot_store
from app.verification import reverify_hunks, verify_refactor
from app.verification_store import UnknownVerificationError

router = APIRouter(prefix="/api")


@router.get(
    "/ollama/status",
    response_model=OllamaStatusResponse,
    tags=["refactoring"],
)
def get_ollama_status() -> OllamaStatusResponse:
    return check_ollama_status()


@router.get("/samples", response_model=list[SampleSummary], tags=["analysis"])
def get_samples() -> list[SampleSummary]:
    return list_samples()


@router.post("/scan", response_model=ScanResponse, tags=["analysis"])
def scan_baseline(request: ScanRequest) -> ScanResponse:
    if request.sample_id is not None:
        try:
            sample = load_sample(request.sample_id)
        except SampleNotFoundError as error:
            raise HTTPException(status_code=404, detail=str(error)) from error
        module_name = sample.module_name
        source_code = sample.source_code
        test_module_name = sample.test_module_name
        test_source_code = sample.test_source_code
    else:
        module_name = request.module_name
        source_code = request.source_code
        test_module_name = request.test_module_name
        test_source_code = request.test_source_code
        if module_name is None or source_code is None:
            raise HTTPException(
                status_code=422,
                detail="A source module name and source code are required.",
            )

    try:
        analysis = analyze_source(source_code, module_name)
    except InvalidSourceError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except RuffUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except RuffExecutionError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error

    snapshot = snapshot_store.create(
        module_name=module_name,
        source_code=source_code.removeprefix("\ufeff"),
        test_module_name=test_module_name,
        test_source_code=(
            test_source_code.removeprefix("\ufeff")
            if test_source_code is not None
            else None
        ),
        metrics=analysis.metrics,
        findings=analysis.findings,
    )
    return ScanResponse(
        snapshot_id=snapshot.snapshot_id,
        module_name=module_name,
        test_module_name=test_module_name,
        has_test_module=bool(test_source_code and test_source_code.strip()),
        metrics=analysis.metrics,
        findings=analysis.findings,
        total_smells=len(analysis.findings),
    )


@router.post(
    "/refactor/candidate",
    response_model=RefactorCandidateResponse,
    tags=["refactoring"],
)
def create_refactor_candidate(
    request: RefactorCandidateRequest,
) -> RefactorCandidateResponse:
    try:
        return generate_refactor_candidate(request)
    except SnapshotNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except InvalidTriageScopeError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except RefactorProviderError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post(
    "/refactor/verify",
    response_model=RefactorVerificationResponse,
    tags=["refactoring"],
)
def verify_refactor_candidate(
    request: RefactorVerificationRequest,
) -> RefactorVerificationResponse:
    try:
        return verify_refactor(request)
    except SnapshotNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except InvalidTriageScopeError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except OllamaUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except (InvalidSourceError, RuffExecutionError, RuffUnavailableError) as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post(
    "/refactor/reverify",
    response_model=RefactorVerificationResponse,
    tags=["refactoring"],
)
def reverify_refactor_candidate(
    request: RefactorReverificationRequest,
) -> RefactorVerificationResponse:
    try:
        return reverify_hunks(request)
    except SnapshotNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except InvalidTriageScopeError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except (InvalidSourceError, RuffExecutionError, RuffUnavailableError) as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@router.post(
    "/export",
    response_model=RefactorExportResponse,
    tags=["evidence"],
)
def export_refactor_verification(
    request: RefactorExportRequest,
) -> RefactorExportResponse:
    try:
        return export_verification(request.verification_id)
    except UnknownVerificationError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
