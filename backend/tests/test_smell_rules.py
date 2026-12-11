import ast

from app.analysis import analyze_source
from app.smell_rules import detect_custom_smells


def test_custom_rules_report_canonical_risk_findings_and_metadata() -> None:
    source = """\
def checkout(amount):
    total = amount * 0.0825
    if amount > 2:
        if amount > 3:
            if amount > 4:
                total += 1
    try:
        int("not a number")
    except Exception:
        pass
    return total
"""
    findings = detect_custom_smells(ast.parse(source))

    assert any(
        finding.rule_id == "A1"
        and finding.line == 2
        and finding.symbol == "total"
        and finding.tier == "advisory_only"
        and finding.auto_fixable is False
        for finding in findings
    )
    assert any(
        finding.rule_id == "R8"
        and finding.line == 5
        and finding.symbol == "checkout"
        and finding.tier == "tier2_scoped_ai"
        for finding in findings
    )
    assert any(
        finding.rule_id == "R2"
        and finding.line == 9
        and finding.symbol == "checkout"
        and finding.debt_minutes == 15
        for finding in findings
    )


def test_r1_excludes_sentinels_rounding_and_percentage_denominators() -> None:
    source = """\
def discount(subtotal):
    if subtotal >= 100:
        return round(subtotal * 15 / 100, 2) - 1
    return subtotal + 0
"""
    findings = detect_custom_smells(ast.parse(source))
    literals = [
        finding.reason
        for finding in findings
        if finding.rule_id == "R1"
    ]

    assert any("literal 100" in reason for reason in literals)
    assert any("literal 15" in reason for reason in literals)
    assert not any("Numeric literal 2 " in reason for reason in literals)
    assert not any("Numeric literal -1 " in reason for reason in literals)
    assert not any("Numeric literal 0 " in reason for reason in literals)
    assert not any("Numeric literal 1 " in reason for reason in literals)
    assert not any(
        finding.line == 3 and "literal 100" in finding.reason
        for finding in findings
    )


def test_named_numeric_constants_are_not_reported_as_magic_or_currency_smells() -> None:
    source = """\
TAX_RATE = 0.0825
MAXIMUM_ORDER = 100
"""
    findings = detect_custom_smells(ast.parse(source))

    assert not any(finding.rule_id in {"R1", "A1"} for finding in findings)


def test_detector_reports_r3_r4_r5_r6_r7_and_a2() -> None:
    source = """\
import math

def calculate(values, cart=[]):
    unused = 7
    if len(values) > 0:
        return values[0]
    return 0

def dispatch(key):
    if key == "small":
        return 1
    elif key == "large":
        return 2
    else:
        return 0

def log_sensitive(email):
    print(email)
    return eval("1")

def unreachable():
    return 3
    print("dead")
"""
    analysis = analyze_source(source, "sample.py")
    findings = analysis.findings

    assert any(finding.rule_id == "R3" and finding.symbol == "math" for finding in findings)
    assert any(finding.rule_id == "R3" and "unreachable" in finding.reason for finding in findings)
    assert any(finding.rule_id == "R4" and finding.symbol == "unused" for finding in findings)
    assert any(finding.rule_id == "R4" and finding.symbol == "_unused_helper" for finding in analyze_source(
        source + "\ndef _unused_helper():\n    return 3\n",
        "sample.py",
    ).findings)
    assert any(finding.rule_id == "R5" and "cart" in finding.reason for finding in findings)
    assert any(finding.rule_id == "R6" and "bool(value)" in finding.reason for finding in findings)
    assert any(finding.rule_id == "R7" and finding.symbol == "dispatch" for finding in findings)
    assert any(finding.rule_id == "A2" and "eval()" in finding.reason for finding in findings)
