from dataclasses import dataclass
from pathlib import Path

from app.schemas import SampleSummary

SAMPLES_DIRECTORY = Path(__file__).resolve().parents[1] / "samples"


@dataclass(frozen=True)
class SampleModules:
    sample_id: str
    module_name: str
    source_code: str
    test_module_name: str
    test_source_code: str


class SampleNotFoundError(LookupError):
    pass


def _discover_sample_paths() -> dict[str, tuple[Path, Path]]:
    sample_paths: dict[str, tuple[Path, Path]] = {}
    if not SAMPLES_DIRECTORY.is_dir():
        return sample_paths

    for source_path in sorted(SAMPLES_DIRECTORY.glob("*.py")):
        if source_path.name.startswith("test_"):
            continue

        test_path = source_path.with_name(f"test_{source_path.name}")
        if test_path.is_file():
            sample_paths[source_path.stem] = (source_path, test_path)

    return sample_paths


def list_samples() -> list[SampleSummary]:
    return [
        SampleSummary(
            sample_id=sample_id,
            module_name=source_path.name,
            test_module_name=test_path.name,
            description=f"E-commerce sample module with paired tests: {test_path.name}.",
        )
        for sample_id, (source_path, test_path) in _discover_sample_paths().items()
    ]


def load_sample(sample_id: str) -> SampleModules:
    paths = _discover_sample_paths().get(sample_id)
    if paths is None:
        raise SampleNotFoundError(f"Unknown sample_id: {sample_id}")

    source_path, test_path = paths
    return SampleModules(
        sample_id=sample_id,
        module_name=source_path.name,
        source_code=source_path.read_text(encoding="utf-8-sig"),
        test_module_name=test_path.name,
        test_source_code=test_path.read_text(encoding="utf-8-sig"),
    )
