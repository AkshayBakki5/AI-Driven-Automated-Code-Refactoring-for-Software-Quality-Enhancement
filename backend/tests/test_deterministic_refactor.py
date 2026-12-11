import ast
from collections import Counter

import pytest

from app.analysis import analyze_source
from app.deterministic_refactor import apply_tier1_refactor
from app.smell_rules import detect_custom_smells


def _finding(source: str, rule_id: str, symbol: str | None = None):
    findings = analyze_source(source, "snippet.py").findings
    return next(
        finding
        for finding in findings
        if finding.rule_id == rule_id
        and (symbol is None or finding.symbol == symbol)
    )


def test_r1_extracts_selected_number_after_module_docstring() -> None:
    source = '"""Module."""\n\ndef total(amount):\n    return amount * 42\n'
    finding = _finding(source, "R1")

    result = apply_tier1_refactor(source, finding, [])

    assert result.changed is True
    assert result.source.startswith('"""Module."""\n\nREFACTOR_42 = 42\n')
    assert "return amount * REFACTOR_42" in result.source
    ast.parse(result.source)


@pytest.mark.parametrize(
    "source",
    [
        "def f(value):\n    return value + 0 + 1 - 1\n",
        "def f(value):\n    return round(value, 2)\n",
        "def f(value):\n    return value / 100\n",
        "def f(value):\n    return value % 100\n",
    ],
)
def test_r1_does_not_report_excluded_numeric_forms(source: str) -> None:
    assert not any(
        finding.rule_id == "R1"
        for finding in detect_custom_smells(ast.parse(source))
    )


def test_r2_logs_and_catches_exception_without_changing_fallback() -> None:
    source = """\
def value():
    result = 5
    try:
        raise ValueError("invalid")
    except:
        pass
    return result
"""
    finding = _finding(source, "R2")

    result = apply_tier1_refactor(source, finding, [])

    assert result.changed is True
    assert "import logging as _workbench_logging" in result.source
    assert "except Exception as _workbench_exc:" in result.source
    assert "_workbench_logging.warning" in result.source
    assert "return result" in result.source
    ast.parse(result.source)


def test_r3_removes_unused_import_and_unreachable_statement() -> None:
    source = """\
import math

def value():
    return 3
    print("unreachable")
"""
    findings = analyze_source(source, "snippet.py").findings
    unused_import = next(
        finding
        for finding in findings
        if finding.rule_id == "R3" and finding.symbol == "math"
    )
    after_import = apply_tier1_refactor(source, unused_import, [])
    dead_code_finding = next(
        finding
        for finding in analyze_source(after_import.source, "snippet.py").findings
        if finding.rule_id == "R3" and "unreachable" in finding.reason
    )
    after_dead_code = apply_tier1_refactor(
        after_import.source,
        dead_code_finding,
        [],
    )

    assert after_import.changed is True
    assert "import math" not in after_import.source
    assert after_dead_code.changed is True
    assert "print(" not in after_dead_code.source
    ast.parse(after_dead_code.source)


def test_r4_removes_unused_local_but_preserves_excluded_binding() -> None:
    source = "def value():\n    unused = 5\n    return 1\n"
    finding = _finding(source, "R4", "unused")

    result = apply_tier1_refactor(source, finding, [])
    protected = apply_tier1_refactor(source, finding, ["unused"])

    assert result.changed is True
    assert "unused" not in result.source
    assert protected.changed is False
    assert protected.source == source


def test_r4_removes_only_unreferenced_private_helpers() -> None:
    source = "def _unused():\n    return 5\n\ndef used():\n    return _unused()\n"
    findings = analyze_source(source, "snippet.py").findings
    unused = next(
        finding
        for finding in findings
        if finding.rule_id == "R4" and finding.symbol == "_unused"
    ) if any(
        finding.rule_id == "R4" and finding.symbol == "_unused"
        for finding in findings
    ) else None
    assert unused is None

    source = "def _unused():\n    return 5\n"
    finding = _finding(source, "R4", "_unused")
    result = apply_tier1_refactor(source, finding, [])

    assert result.changed is True
    assert "_unused" not in result.source


def test_r4_preserves_side_effects_when_removing_unused_local_name() -> None:
    source = "def value():\n    unused = print('kept')\n    return 1\n"
    finding = _finding(source, "R4", "unused")

    result = apply_tier1_refactor(source, finding, [])

    assert result.changed is True
    assert "unused =" not in result.source
    assert "print('kept')" in result.source


def test_r5_rewrites_mutable_default_and_initializes_each_call() -> None:
    source = "def append_value(value, cart=[]):\n    cart.append(value)\n    return cart\n"
    finding = _finding(source, "R5")

    result = apply_tier1_refactor(source, finding, [])

    assert result.changed is True
    assert "cart=None" in result.source
    assert "if cart is None:" in result.source
    assert "cart = []" in result.source
    ast.parse(result.source)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("def has_values(xs):\n    return len(xs) > 0\n", "return bool(xs)"),
        (
            "def inside(x, low, high):\n    return low < x and x < high\n",
            "return low < x < high",
        ),
        (
            'def allowed(x):\n    return x in ["a", "b"]\n',
            'return x in {"a", "b"}',
        ),
    ],
)
def test_r6_rewrites_selected_python_idiom(source: str, expected: str) -> None:
    finding = _finding(source, "R6")

    result = apply_tier1_refactor(source, finding, [])

    assert result.changed is True
    assert expected in result.source


def test_r7_converts_pure_constant_dispatch_to_mapping_lookup() -> None:
    source = """\
def label(key):
    if key == "small":
        return "S"
    elif key == "large":
        return "L"
    else:
        return "unknown"
"""
    finding = _finding(source, "R7")

    result = apply_tier1_refactor(source, finding, [])

    assert result.changed is True
    assert 'return {"small": "S", "large": "L"}.get(key, "unknown")' in result.source
    ast.parse(result.source)


def test_r7_dispatch_transform_does_not_create_new_magic_number_smells() -> None:
    source = """\
def shipping_fee(zone):
    if zone == "local":
        return 4.99
    elif zone == "regional":
        return 8.99
    else:
        return 17.50
"""
    before = analyze_source(source, "snippet.py")
    finding = next(item for item in before.findings if item.rule_id == "R7")

    result = apply_tier1_refactor(source, finding, [])
    after = analyze_source(result.source, "snippet.py")
    before_counts = Counter(item.rule_id for item in before.findings)
    after_counts = Counter(item.rule_id for item in after.findings)

    assert result.changed is True
    assert after_counts["R7"] == 0
    assert after_counts["R1"] == before_counts["R1"]
    assert not any(after_counts[rule] > count for rule, count in before_counts.items())


def test_transformers_leave_unselected_symbols_and_lines_untouched() -> None:
    source = "def f():\n    return 42\n\ndef g():\n    return 42\n"
    findings = analyze_source(source, "snippet.py").findings
    selected = next(finding for finding in findings if finding.rule_id == "R1")

    result = apply_tier1_refactor(source, selected, [])

    assert result.changed is True
    assert result.source.count("REFACTOR_42") == 2
    assert "return 42" in result.source
