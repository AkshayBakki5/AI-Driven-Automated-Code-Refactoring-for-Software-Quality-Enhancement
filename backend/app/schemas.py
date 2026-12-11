from hashlib import sha256
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_validator,
    model_validator,
)

RuleTier = Literal[
    "tier1_deterministic",
    "tier2_scoped_ai",
    "advisory_only",
]

RULE_POLICIES: dict[str, tuple[RuleTier, int, bool]] = {
    "R1": ("tier1_deterministic", 5, True),
    "R2": ("tier1_deterministic", 15, True),
    "R3": ("tier1_deterministic", 5, True),
    "R4": ("tier1_deterministic", 5, True),
    "R5": ("tier1_deterministic", 15, True),
    "R6": ("tier1_deterministic", 5, True),
    "R7": ("tier1_deterministic", 10, True),
    "R8": ("tier2_scoped_ai", 10, True),
    "A1": ("advisory_only", 15, False),
    "A2": ("advisory_only", 15, False),
}


class HealthResponse(BaseModel):
    status: Literal["ok"]


class SampleSummary(BaseModel):
    sample_id: str
    module_name: str
    test_module_name: str
    description: str


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sample_id: str | None = None
    module_name: str | None = None
    source_code: str | None = None
    test_module_name: str | None = None
    test_source_code: str | None = None

    @field_validator("module_name", "test_module_name")
    @classmethod
    def require_python_filename(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if (
            not value.lower().endswith(".py")
            or "/" in value
            or "\\" in value
            or value in {".py", ".", ".."}
        ):
            raise ValueError("Module names must be plain .py filenames.")
        return value

    @model_validator(mode="after")
    def validate_input_choice(self) -> "ScanRequest":
        if self.sample_id is not None:
            if any(
                value is not None
                for value in (
                    self.module_name,
                    self.source_code,
                    self.test_module_name,
                    self.test_source_code,
                )
            ):
                raise ValueError(
                    "Provide either a sample_id or source module fields, not both."
                )
            return self

        if self.module_name is None or self.source_code is None:
            raise ValueError(
                "Provide a sample_id or both module_name and source_code."
            )
        if (self.test_module_name is None) != (self.test_source_code is None):
            raise ValueError(
                "test_module_name and test_source_code must be provided together."
            )
        return self


class SmellFinding(BaseModel):
    model_config = ConfigDict(frozen=True)

    rule_id: str
    line: int = Field(ge=1)
    column: int | None = Field(default=None, ge=1)
    symbol: str | None = None
    severity: Literal["low", "medium", "high"]
    reason: str
    source: Literal["ruff", "ast"]
    high_risk: bool = False
    tier: RuleTier
    debt_minutes: int = Field(ge=0)
    auto_fixable: bool

    @model_validator(mode="before")
    @classmethod
    def apply_rule_policy(cls, values: object) -> object:
        if not isinstance(values, dict):
            return values
        rule_id = values.get("rule_id")
        policy = RULE_POLICIES.get(rule_id) if isinstance(rule_id, str) else None
        if policy is None:
            raise ValueError(f"Unknown canonical rule ID: {rule_id!r}.")
        result = dict(values)
        result.setdefault("tier", policy[0])
        result.setdefault("debt_minutes", policy[1])
        result.setdefault("auto_fixable", policy[2])
        return result

    @computed_field
    @property
    def finding_id(self) -> str:
        identity = "\0".join(
            (
                self.rule_id,
                str(self.line),
                str(self.column or ""),
                self.symbol or "",
                self.reason,
            )
        )
        return sha256(identity.encode("utf-8")).hexdigest()[:24]


class BaselineMetrics(BaseModel):
    model_config = ConfigDict(frozen=True)

    max_cc: int = Field(ge=0)
    mi: float = Field(ge=0, le=100)
    sloc: int = Field(ge=0)


class ScanResponse(BaseModel):
    snapshot_id: str
    module_name: str
    test_module_name: str | None
    has_test_module: bool
    metrics: BaselineMetrics
    findings: list[SmellFinding]
    total_smells: int = Field(ge=0)


StubRunMode = Literal[
    "stub_good",
    "stub_bad_regression",
    "stub_bad_excluded",
    "stub_bad_metrics",
]

VerificationRunMode = Literal[
    "stub_good",
    "stub_bad_regression",
    "stub_bad_excluded",
    "stub_bad_metrics",
    "tier1_only",
    "ollama_verified",
    "raw_ollama",
]


class RefactorCandidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_id: str
    selected_smell_ids: list[str]
    skipped_smell_ids: list[str]
    excluded_symbols: list[str]
    run_mode: StubRunMode

    @model_validator(mode="after")
    def validate_triage_scope(self) -> "RefactorCandidateRequest":
        if len(set(self.selected_smell_ids)) != len(self.selected_smell_ids):
            raise ValueError("selected_smell_ids must not contain duplicates.")
        if len(set(self.skipped_smell_ids)) != len(self.skipped_smell_ids):
            raise ValueError("skipped_smell_ids must not contain duplicates.")
        if set(self.selected_smell_ids) & set(self.skipped_smell_ids):
            raise ValueError("A smell cannot be both selected and skipped.")
        if len(set(self.excluded_symbols)) != len(self.excluded_symbols):
            raise ValueError("excluded_symbols must not contain duplicates.")
        if any(not symbol.isidentifier() for symbol in self.excluded_symbols):
            raise ValueError("Excluded symbols must be valid Python identifiers.")
        return self


class RefactorScopePayload(BaseModel):
    selected_smells: list[SmellFinding]
    skipped_smells: list[SmellFinding]
    excluded_symbols: list[str]
    run_mode: StubRunMode | VerificationRunMode


class RefactorCandidateResponse(BaseModel):
    snapshot_id: str
    module_name: str
    status: Literal["unverified"]
    candidate_source: str
    scope_payload: RefactorScopePayload


class RefactorVerificationRequest(RefactorCandidateRequest):
    run_mode: VerificationRunMode
    ollama_model: str | None = Field(default=None, min_length=1, max_length=128)


class VerificationMetrics(BaseModel):
    max_cc: int = Field(ge=0)
    mi: float = Field(ge=0, le=100)
    sloc: int = Field(ge=0)
    smell_count: int = Field(ge=0)
    sqale_debt_minutes: int = Field(ge=0)


class PytestSummary(BaseModel):
    passed: int = Field(ge=0)
    failed: int = Field(ge=0)
    errors: int = Field(ge=0)
    skipped: int = Field(ge=0)
    collected: int = Field(ge=0)
    test_pass_rate: float = Field(ge=0, le=1)
    stdout: str
    stderr: str
    duration_ms: int = Field(ge=0)
    timed_out: bool
    exit_code: int | None


class SmellStepAudit(BaseModel):
    finding_id: str
    rule_id: str
    tier: RuleTier
    status: Literal["committed", "skipped_rolled_back"]
    reason: str
    debt_minutes_saved: int = Field(ge=0)
    engine_attribution: Literal[
        "tier1_deterministic",
        "tier2_scoped_ai",
        "advisory_only",
    ]


class RefactorVerificationResponse(BaseModel):
    verification_id: str
    snapshot_id: str
    module_name: str
    selected_smell_ids: list[str]
    selected_smells_fixed: list[str]
    run_mode: VerificationRunMode
    model_used: str | None
    verdict: Literal["Accepted", "Partial Accepted", "Rolled Back"]
    candidate_source: str
    diff_hunks: list["DiffHunk"]
    audit_log: list[SmellStepAudit]
    metrics_before: VerificationMetrics
    metrics_after: VerificationMetrics
    pytest: PytestSummary | None
    excluded_symbols_preserved: bool
    engine_attribution: Literal[
        "tier1_deterministic",
        "tier2_scoped_ai",
        "mixed",
        "raw_ollama",
        "none",
        "advisory_only",
    ]
    rollback_reason: str | None
    duration_ms: int = Field(ge=0)


class OllamaStatusResponse(BaseModel):
    running: bool
    base_url: str
    models: list[str]
    recommended_model: str | None
    error: str | None


class DiffLine(BaseModel):
    kind: Literal["context", "remove", "add"]
    old_line: int | None
    new_line: int | None
    text: str


class DiffHunk(BaseModel):
    hunk_id: str
    old_start: int = Field(ge=0)
    old_count: int = Field(ge=0)
    new_start: int = Field(ge=0)
    new_count: int = Field(ge=0)
    lines: list[DiffLine]


class RefactorReverificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_id: str
    accepted_hunk_ids: list[str]
    excluded_symbols: list[str]
    candidate_source: str
    selected_smell_ids: list[str] = Field(default_factory=list)
    run_mode: VerificationRunMode = "tier1_only"
    ollama_model: str | None = Field(default=None, min_length=1, max_length=128)

    @model_validator(mode="after")
    def validate_scope(self) -> "RefactorReverificationRequest":
        if len(set(self.accepted_hunk_ids)) != len(self.accepted_hunk_ids):
            raise ValueError("accepted_hunk_ids must not contain duplicates.")
        if len(set(self.selected_smell_ids)) != len(self.selected_smell_ids):
            raise ValueError("selected_smell_ids must not contain duplicates.")
        if len(set(self.excluded_symbols)) != len(self.excluded_symbols):
            raise ValueError("excluded_symbols must not contain duplicates.")
        if any(not symbol.isidentifier() for symbol in self.excluded_symbols):
            raise ValueError("Excluded symbols must be valid Python identifiers.")
        return self


class RefactorExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verification_id: str


class RefactorExportResponse(BaseModel):
    verification_id: str
    module_name: str
    source_filename: str
    source_exportable: bool
    source_code: str
    evidence: dict[str, object]
    evidence_json: str
    evidence_csv: str
