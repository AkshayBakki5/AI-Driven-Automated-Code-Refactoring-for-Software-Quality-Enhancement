import ast
import io
import re
import tokenize
from collections.abc import Sequence
from typing import Protocol

from app.schemas import SmellFinding

DISCOUNT_BLOCK_PATTERN = re.compile(
    r"(?m)^    discount = 0\.0\n"
    r"    try:\n"
    r"        if coupon_code:\n"
    r"            if coupon_code\.startswith\(\"SAVE\"\):\n"
    r"                if subtotal >= (?P<save_threshold>[^\n]+):\n"
    r"                    if state != \"AK\":\n"
    r"                        discount = subtotal \* int\(coupon_code\[(?P<prefix_offset>[^\]]+):\]\) / (?P<save_scale>[^\n]+)\n"
    r"            elif coupon_code == \"VIP\":\n"
    r"                if subtotal >= (?P<vip_threshold>[^\n]+):\n"
    r"                    discount = subtotal \* (?P<vip_percent>[^\n]+) / (?P<vip_scale>[^\n]+)\n"
    r"    (?P<exception_handler>except (?:Exception|BaseException)(?: as [A-Za-z_]\w*)?:\n"
    r"(?:        [^\n]*\n)+)"
)

FLATTENED_DISCOUNT_BLOCK = """\
    discount = _calculate_discount(subtotal, state, coupon_code)
"""

NESTED_TAX_BLOCK = """\
    tax = 0.0
    if state in ("CA", "NY"):
        if taxable > 0:
            if state == "CA":
                tax = taxable * 0.0825
            else:
                tax = taxable * 0.08875
    elif state == "TX":
        if taxable > 0:
            tax = taxable * 0.0625
"""
FLATTENED_TAX_BLOCK = """\
    tax = 0.0
    if state in ("CA", "NY") and taxable > 0:
        if state == "CA":
            tax = taxable * 0.0825
        else:
            tax = taxable * 0.08875
    elif state == "TX" and taxable > 0:
        tax = taxable * 0.0625
"""
NESTED_SHIPPING_BLOCK = """\
    shipping = 0.0
    if subtotal < 75:
        if state == "AK":
            shipping = 15.0
        else:
            shipping = 7.99
"""
FLATTENED_SHIPPING_BLOCK = """\
    shipping = 0.0
    if subtotal < 75:
        shipping = 15.0 if state == "AK" else 7.99
"""


class RefactorProvider(Protocol):
    def generate(
        self,
        baseline_source: str,
        selected_smells: Sequence[SmellFinding],
        skipped_smells: Sequence[SmellFinding],
        excluded_symbols: Sequence[str],
        run_mode: str,
        *,
        model: str | None = None,
        failure_feedback: str | None = None,
    ) -> str: ...


class RefactorProviderError(RuntimeError):
    pass


class StubRefactorProvider:
    def generate(
        self,
        baseline_source: str,
        selected_smells: Sequence[SmellFinding],
        skipped_smells: Sequence[SmellFinding],
        excluded_symbols: Sequence[str],
        run_mode: str,
        *,
        model: str | None = None,
        failure_feedback: str | None = None,
    ) -> str:
        if run_mode == "stub_bad_regression":
            return self._break_checkout_total(baseline_source)
        if run_mode == "stub_bad_excluded":
            return self._rename_excluded_symbol(
                baseline_source,
                excluded_symbols,
            )
        if run_mode == "stub_bad_metrics":
            return baseline_source
        return self._refactor_selected(
            baseline_source,
            selected_smells,
            skipped_smells,
            excluded_symbols,
        )

    def _refactor_selected(
        self,
        baseline_source: str,
        selected_smells: Sequence[SmellFinding],
        skipped_smells: Sequence[SmellFinding],
        excluded_symbols: Sequence[str],
    ) -> str:
        line_ending = "\r\n" if "\r\n" in baseline_source else "\n"
        baseline_source = baseline_source.replace("\r\n", "\n")
        skipped_ids = {finding.finding_id for finding in skipped_smells}
        selected = [
            finding
            for finding in selected_smells
            if finding.finding_id not in skipped_ids
            and finding.symbol not in excluded_symbols
            and finding.auto_fixable
        ]
        candidate = self._name_selected_magic_numbers(
            baseline_source,
            selected,
        )
        protected_checkout_scope = {
            "calculate_checkout",
            "discount",
            "subtotal",
            "state",
            "coupon_code",
        }
        may_refactor_nesting = not (
            set(excluded_symbols) & protected_checkout_scope
        )
        if may_refactor_nesting and any(
            finding.rule_id == "R8" for finding in selected
        ):
            block_match = DISCOUNT_BLOCK_PATTERN.search(candidate)
            if block_match is None:
                raise RefactorProviderError(
                    "The stub's deep-nesting refactor supports the built-in checkout sample."
                )
            helper = self._discount_helper(block_match)
            candidate = DISCOUNT_BLOCK_PATTERN.sub(
                FLATTENED_DISCOUNT_BLOCK,
                candidate,
                count=1,
            )
            insertion = candidate.find("def calculate_checkout(")
            if insertion < 0:
                raise RefactorProviderError(
                    "The checkout function was not found in the baseline source."
                )
            candidate = (
                candidate[:insertion]
                + helper
                + candidate[insertion:]
            )
            candidate = candidate.replace(NESTED_TAX_BLOCK, FLATTENED_TAX_BLOCK, 1)
            candidate = candidate.replace(
                NESTED_SHIPPING_BLOCK,
                FLATTENED_SHIPPING_BLOCK,
                1,
            )

        if any(finding.rule_id == "R2" for finding in selected):
            candidate = re.sub(
                r"(?m)^(\s*)except Exception:\r?\n\1    pass(?=\r?$)",
                r"\1except Exception:\n\1    discount = 0.0",
                candidate,
                count=1,
            )

        selected_arguments = {
            finding.symbol
            for finding in selected
            if finding.rule_id == "ARG001" and finding.symbol is not None
        }
        for symbol in selected_arguments - set(excluded_symbols):
            candidate = self._remove_unused_argument(candidate, symbol)

        self._ensure_excluded_symbols_unchanged(
            baseline_source,
            candidate,
            excluded_symbols,
        )
        return candidate.replace("\n", line_ending) if line_ending == "\r\n" else candidate

    @staticmethod
    def _discount_helper(match: re.Match[str]) -> str:
        groups = match.groupdict()
        return (
            "def _calculate_discount(subtotal, state, coupon_code):\n"
            "    try:\n"
            "        if (\n"
            "            coupon_code\n"
            '            and coupon_code.startswith("SAVE")\n'
            f"            and subtotal >= {groups['save_threshold']}\n"
            '            and state != "AK"\n'
            "        ):\n"
            "            return subtotal * int(coupon_code["
            f"{groups['prefix_offset']}:]) / {groups['save_scale']}\n"
            '        if coupon_code == "VIP" and subtotal >= '
            f"{groups['vip_threshold']}:\n"
            "            return subtotal * "
            f"{groups['vip_percent']} / {groups['vip_scale']}\n"
            f"    {groups['exception_handler']}"
            "    return 0.0\n\n\n"
        )

    @staticmethod
    def _remove_unused_argument(source: str, symbol: str) -> str:
        lines = source.splitlines(keepends=True)
        for index, line in enumerate(lines):
            if (
                line.strip().startswith(f"{symbol}=")
                and line.strip().endswith(",")
            ):
                del lines[index]
                return "".join(lines)
        raise RefactorProviderError(
            f"The unused argument {symbol!r} could not be located safely."
        )

    @staticmethod
    def _name_selected_magic_numbers(
        source: str,
        selected_smells: Sequence[SmellFinding],
    ) -> str:
        selected = [
            finding
            for finding in selected_smells
            if finding.rule_id == "R1"
        ]
        if not selected:
            return source

        replacements: list[tuple[int, int, int, str, str]] = []
        for finding in selected:
            match = re.match(
                r"Numeric literal (.+?) is embedded in logic;",
                finding.reason,
            )
            if match is None:
                continue
            try:
                value = ast.literal_eval(match.group(1))
            except (SyntaxError, ValueError):
                continue

            for token in tokenize.generate_tokens(io.StringIO(source).readline):
                if (
                    token.type == tokenize.NUMBER
                    and token.start[0] == finding.line
                    and ast.literal_eval(token.string) == value
                ):
                    constant_name = "CHECKOUT_" + re.sub(
                        r"\W+",
                        "_",
                        str(value).replace("-", "NEGATIVE_").replace(".", "_"),
                    ).upper()
                    replacements.append(
                        (
                            token.start[0],
                            token.start[1],
                            token.end[1],
                            token.string,
                            constant_name,
                        )
                    )
                    break

        if not replacements:
            return source

        lines = source.splitlines(keepends=True)
        declarations: dict[str, str] = {}
        for line_number, start, end, literal, constant_name in sorted(
            replacements,
            reverse=True,
        ):
            line = lines[line_number - 1]
            lines[line_number - 1] = line[:start] + constant_name + line[end:]
            declarations[constant_name] = f"{constant_name} = {literal}\n"

        tree = ast.parse(source)
        insertion_line = (
            tree.body[0].end_lineno
            if tree.body
            and isinstance(tree.body[0], ast.Expr)
            and isinstance(tree.body[0].value, ast.Constant)
            and isinstance(tree.body[0].value.value, str)
            else 0
        )
        lines[insertion_line:insertion_line] = ["\n", *declarations.values()]
        return "".join(lines)

    @staticmethod
    def _ensure_excluded_symbols_unchanged(
        baseline_source: str,
        candidate_source: str,
        excluded_symbols: Sequence[str],
    ) -> None:
        for symbol in excluded_symbols:
            pattern = re.compile(rf"(?<!\w){re.escape(symbol)}(?!\w)")
            if pattern.findall(baseline_source) != pattern.findall(candidate_source):
                raise RefactorProviderError(
                    f"The stub attempted to alter excluded symbol {symbol!r}."
                )

    @staticmethod
    def _break_checkout_total(source: str) -> str:
        original = "    total = taxable + tax + shipping"
        if original not in source:
            raise RefactorProviderError(
                "The regression mode supports the built-in checkout sample."
            )
        return source.replace(original, "    total = taxable", 1)

    @staticmethod
    def _rename_excluded_symbol(
        source: str,
        excluded_symbols: Sequence[str],
    ) -> str:
        symbol = next(
            (
                candidate
                for candidate in excluded_symbols
                if re.search(rf"(?<!\w){re.escape(candidate)}(?!\w)", source)
            ),
            None,
        )
        if symbol is None:
            raise RefactorProviderError(
                "The excluded-symbol mode requires an excluded symbol present in the source."
            )
        return re.sub(
            rf"(?<!\w){re.escape(symbol)}(?!\w)",
            f"{symbol}_renamed",
            source,
            count=1,
        )


def get_refactor_provider() -> RefactorProvider:
    return StubRefactorProvider()
