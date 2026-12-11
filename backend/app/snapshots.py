from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from threading import Lock
from uuid import uuid4

from app.schemas import BaselineMetrics, SmellFinding


@dataclass(frozen=True)
class BaselineSnapshot:
    snapshot_id: str
    module_name: str
    source_code: str
    source_sha256: str
    test_module_name: str | None
    test_source_code: str | None
    test_sha256: str | None
    metrics: BaselineMetrics
    findings: tuple[SmellFinding, ...]
    created_at: datetime


class SnapshotStore:
    def __init__(self) -> None:
        self._snapshots: dict[str, BaselineSnapshot] = {}
        self._lock = Lock()

    def create(
        self,
        module_name: str,
        source_code: str,
        test_module_name: str | None,
        test_source_code: str | None,
        metrics: BaselineMetrics,
        findings: list[SmellFinding],
    ) -> BaselineSnapshot:
        snapshot_id = str(uuid4())
        snapshot = BaselineSnapshot(
            snapshot_id=snapshot_id,
            module_name=module_name,
            source_code=source_code,
            source_sha256=sha256(source_code.encode("utf-8")).hexdigest(),
            test_module_name=test_module_name,
            test_source_code=test_source_code,
            test_sha256=(
                sha256(test_source_code.encode("utf-8")).hexdigest()
                if test_source_code is not None
                else None
            ),
            metrics=metrics,
            findings=tuple(findings),
            created_at=datetime.now(UTC),
        )
        with self._lock:
            self._snapshots[snapshot_id] = snapshot
        return snapshot

    def get(self, snapshot_id: str) -> BaselineSnapshot | None:
        with self._lock:
            return self._snapshots.get(snapshot_id)


snapshot_store = SnapshotStore()
