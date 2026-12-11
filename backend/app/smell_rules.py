import ast
from collections import Counter

from app.schemas import SmellFinding

FINANCIAL_TERMS = (
    "amount",
    "balance",
    "cost",
    "currency",
    "discount",
    "fee",
    "price",
    "refund",
    "shipping",
    "subtotal",
    "tax",
    "total",
)
CONTROL_NODES = (ast.If, ast.For, ast.AsyncFor, ast.While)
SENSITIVE_NAMES = {"card_number", "cvv", "email"}
LOG_METHODS = {
    "debug",
    "info",
    "warning",
    "error",
    "exception",
    "critical",
    "log",
}


def _is_financial_name(name: str) -> bool:
    normalized = name.lower()
    return any(term in normalized for term in FINANCIAL_TERMS)


def _names_in(node: ast.AST) -> list[str]:
    return [child.id for child in ast.walk(node) if isinstance(child, ast.Name)]


def _constant_value(node: ast.AST) -> object:
    if isinstance(node, ast.Constant):
        return node.value
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError):
        return object()


def _return_constant(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Return)
        and node.value is not None
        and isinstance(node.value, ast.Constant)
    )


def _dispatch_ladder(node: ast.If) -> bool:
    keys: list[object] = []
    expected_name: str | None = None
    current: ast.If | None = node
    while current is not None:
        test = current.test
        if (
            not isinstance(test, ast.Compare)
            or len(test.ops) != 1
            or not isinstance(test.ops[0], ast.Eq)
            or len(test.comparators) != 1
        ):
            return False
        left, right = test.left, test.comparators[0]
        if isinstance(left, ast.Name) and isinstance(right, ast.Constant):
            name, key = left.id, right.value
        elif isinstance(right, ast.Name) and isinstance(left, ast.Constant):
            name, key = right.id, left.value
        else:
            return False
        if expected_name is not None and name != expected_name:
            return False
        expected_name = name
        keys.append(key)
        if len(current.body) != 1 or not _return_constant(current.body[0]):
            return False
        if len(current.orelse) == 1 and isinstance(current.orelse[0], ast.If):
            current = current.orelse[0]
            continue
        return (
            len(current.orelse) == 1
            and _return_constant(current.orelse[0])
            and len(set(keys)) == len(keys)
        )
    return False


def _safe_key(value: object) -> bool:
    return value is None or type(value) in (str, bytes, int, float, bool)


class ECommerceSmellVisitor(ast.NodeVisitor):
    def __init__(self, tree: ast.Module) -> None:
        self.tree = tree
        self.findings: list[SmellFinding] = []
        self.parents: dict[ast.AST, ast.AST] = {}
        self._scopes: list[str] = []
        self._control_depth = 0
        self._nested_scopes_reported: set[str] = set()
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                self.parents[child] = parent

    @property
    def current_symbol(self) -> str | None:
        return ".".join(self._scopes) if self._scopes else None

    def _add(
        self,
        rule_id: str,
        node: ast.AST,
        reason: str,
        severity: str = "medium",
        high_risk: bool = False,
        symbol: str | None = None,
    ) -> None:
        self.findings.append(
            SmellFinding(
                rule_id=rule_id,
                line=max(getattr(node, "lineno", 1), 1),
                column=getattr(node, "col_offset", 0) + 1,
                symbol=self.current_symbol if symbol is None else symbol,
                severity=severity,
                reason=reason,
                source="ast",
                high_risk=high_risk,
            )
        )

    def _is_named_constant(self, node: ast.Constant) -> bool:
        parent = self.parents.get(node)
        while parent is not None and not isinstance(parent, ast.stmt):
            parent = self.parents.get(parent)
        if isinstance(parent, ast.Assign):
            return bool(parent.targets) and all(
                isinstance(target, ast.Name) and target.id.isupper()
                for target in parent.targets
            )
        if isinstance(parent, ast.AnnAssign):
            return isinstance(parent.target, ast.Name) and parent.target.id.isupper()
        return False

    def _magic_context(self, node: ast.Constant) -> tuple[bool, ast.AST, object]:
        parent = self.parents.get(node)
        value = node.value
        location: ast.AST = node
        if isinstance(parent, ast.UnaryOp) and parent.operand is node:
            if isinstance(parent.op, ast.USub):
                value = -value
                location = parent
            elif isinstance(parent.op, ast.UAdd):
                location = parent
        if type(value) not in (int, float) or value in (0, 1, -1):
            return False, location, value
        if self._is_named_constant(node):
            return False, location, value
        parent = self.parents.get(node)
        while parent is not None:
            if isinstance(parent, ast.If) and _dispatch_ladder(parent):
                return False, location, value
            parent = self.parents.get(parent)
        direct_parent = self.parents.get(node)
        if (
            isinstance(direct_parent, ast.Call)
            and isinstance(direct_parent.func, ast.Name)
            and direct_parent.func.id == "round"
            and len(direct_parent.args) > 1
            and direct_parent.args[1] is node
        ):
            return False, location, value
        if (
            isinstance(direct_parent, ast.BinOp)
            and direct_parent.right is node
            and isinstance(direct_parent.op, (ast.Div, ast.Mod))
            and value == 100
        ):
            return False, location, value
        if self._is_dispatch_lookup_literal(location):
            return False, location, value
        return True, location, value

    def _is_dispatch_lookup_literal(self, node: ast.AST) -> bool:
        current: ast.AST | None = node
        while current is not None:
            parent = self.parents.get(current)
            if (
                isinstance(parent, ast.Call)
                and isinstance(parent.func, ast.Attribute)
                and parent.func.attr == "get"
                and isinstance(parent.func.value, ast.Dict)
                and len(parent.args) > 1
            ):
                mapping = parent.func.value
                mapping_literals = [*mapping.keys, *mapping.values]
                return node in mapping_literals or parent.args[1] is node
            current = parent
        return False

    def _visit_scope(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self._scopes.append(node.name)
        self.generic_visit(node)
        self._scopes.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_scope(node)
        self._check_mutable_defaults(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_scope(node)
        self._check_mutable_defaults(node)

    def _check_mutable_defaults(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
    ) -> None:
        arguments = node.args
        positional = [*arguments.posonlyargs, *arguments.args]
        defaults = [None] * (len(positional) - len(arguments.defaults))
        defaults.extend(arguments.defaults)
        defaulted = list(zip(positional, defaults))
        defaulted.extend(zip(arguments.kwonlyargs, arguments.kw_defaults))
        for argument, default in defaulted:
            if default is None:
                continue
            if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                self._add(
                    "R5",
                    default,
                    f"Mutable default argument {argument.arg!r} is shared between calls.",
                    symbol=node.name,
                )

    def visit_Constant(self, node: ast.Constant) -> None:
        is_magic, location, value = self._magic_context(node)
        if is_magic:
            self._add(
                "R1",
                location,
                f"Numeric literal {value!r} is embedded in logic; extract a named constant.",
            )
        if type(node.value) is float:
            self._check_float_currency(node)
        self.generic_visit(node)

    def _check_float_currency(self, node: ast.Constant) -> None:
        if self._is_named_constant(node):
            return
        current: ast.AST | None = node
        assignment: ast.Assign | ast.AnnAssign | ast.AugAssign | None = None
        while current is not None:
            if isinstance(current, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                assignment = current
                break
            if isinstance(current, ast.stmt):
                break
            current = self.parents.get(current)
        if assignment is None:
            return
        targets = (
            assignment.targets
            if isinstance(assignment, ast.Assign)
            else [assignment.target]
        )
        target_names = [
            name for target in targets for name in _names_in(target)
        ]
        value_node = assignment.value
        context_names = target_names + _names_in(value_node)
        financial_names = [name for name in context_names if _is_financial_name(name)]
        if not financial_names:
            return
        symbol = next(
            (name for name in target_names if _is_financial_name(name)),
            financial_names[0],
        )
        self._add(
            "A1",
            node,
            "Floating-point arithmetic is used for a monetary value; this is advisory only.",
            severity="high",
            high_risk=True,
            symbol=symbol,
        )

    def _visit_control_node(self, node: ast.AST) -> None:
        self._control_depth += 1
        if self._control_depth >= 3 and self.current_symbol is not None:
            symbol = self.current_symbol
            if symbol not in self._nested_scopes_reported:
                self._nested_scopes_reported.add(symbol)
                self._add(
                    "R8",
                    node,
                    f"Control flow is nested {self._control_depth} or more levels deep.",
                )
        self.generic_visit(node)
        self._control_depth -= 1

    def visit_If(self, node: ast.If) -> None:
        parent = self.parents.get(node)
        is_elif = isinstance(parent, ast.If) and node in parent.orelse
        if not is_elif and _dispatch_ladder(node):
            self._add(
                "R7",
                node,
                "A pure constant-return equality ladder can use a mapping lookup.",
            )
        self._check_idioms(node)
        self._visit_control_node(node)

    def visit_Compare(self, node: ast.Compare) -> None:
        self._check_idioms(node)
        self.generic_visit(node)

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        self._check_idioms(node)
        self.generic_visit(node)

    def visit_For(self, node: ast.For) -> None:
        self._visit_control_node(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self._visit_control_node(node)

    def visit_While(self, node: ast.While) -> None:
        self._visit_control_node(node)

    def _check_idioms(self, node: ast.AST) -> None:
        if isinstance(node, ast.Compare):
            if (
                isinstance(node.left, ast.Call)
                and isinstance(node.left.func, ast.Name)
                and node.left.func.id == "len"
                and len(node.left.args) == 1
                and len(node.ops) == 1
                and isinstance(node.ops[0], ast.Gt)
                and len(node.comparators) == 1
                and isinstance(node.comparators[0], ast.Constant)
                and node.comparators[0].value == 0
            ):
                self._add(
                    "R6",
                    node,
                    "Use bool(value) instead of comparing len(value) with zero.",
                )
            elif (
                len(node.ops) == 1
                and isinstance(node.ops[0], ast.In)
                and len(node.comparators) == 1
                and isinstance(node.comparators[0], ast.List)
                and node.comparators[0].elts
                and all(
                    isinstance(item, ast.Constant) and _safe_key(item.value)
                    for item in node.comparators[0].elts
                )
            ):
                self._add(
                    "R6",
                    node,
                    "Use a set literal for membership checks against constant values.",
                )
        elif (
            isinstance(node, ast.BoolOp)
            and isinstance(node.op, ast.And)
            and len(node.values) == 2
            and all(isinstance(value, ast.Compare) for value in node.values)
        ):
            left, right = node.values
            assert isinstance(left, ast.Compare) and isinstance(right, ast.Compare)
            if (
                len(left.ops) == len(right.ops) == 1
                and isinstance(left.ops[0], ast.Lt)
                and isinstance(right.ops[0], ast.Lt)
                and len(left.comparators) == len(right.comparators) == 1
                and isinstance(left.comparators[0], ast.Name)
                and isinstance(right.left, ast.Name)
                and left.comparators[0].id == right.left.id
            ):
                self._add(
                    "R6",
                    node,
                    "Use a chained comparison instead of repeating the middle operand.",
                )

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        if (
            (
                node.type is None
                or isinstance(node.type, ast.Name)
                and node.type.id == "Exception"
            )
            and node.body
            and all(isinstance(statement, ast.Pass) for statement in node.body)
        ):
            self._add(
                "R2",
                node,
                "The exception handler silently discards failures; add a warning log.",
                severity="high",
                high_risk=True,
            )
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        call_name = (
            func.id
            if isinstance(func, ast.Name)
            else func.attr
            if isinstance(func, ast.Attribute)
            else ""
        )
        if isinstance(func, ast.Name) and func.id == "eval":
            self._add(
                "A2",
                node,
                "eval() executes dynamically supplied code; advisory only.",
                severity="high",
                high_risk=True,
            )
        elif call_name in LOG_METHODS:
            sensitive = sorted(set(_names_in(node)) & SENSITIVE_NAMES)
            if sensitive:
                self._add(
                    "A2",
                    node,
                    "A log call may expose sensitive data: "
                    + ", ".join(sensitive)
                    + "; advisory only.",
                    severity="high",
                    high_risk=True,
                )
        self.generic_visit(node)


def _is_terminal(statement: ast.stmt) -> bool:
    return isinstance(statement, (ast.Return, ast.Raise, ast.Break, ast.Continue))


def _find_dead_code(tree: ast.Module) -> list[SmellFinding]:
    findings: list[SmellFinding] = []

    def inspect_suite(statements: list[ast.stmt], symbol: str | None) -> None:
        terminated = False
        for statement in statements:
            if terminated:
                findings.append(
                    SmellFinding(
                        rule_id="R3",
                        line=statement.lineno,
                        column=statement.col_offset + 1,
                        symbol=symbol,
                        severity="medium",
                        reason="This statement is unreachable after return, raise, break, or continue.",
                        source="ast",
                    )
                )
                break
            if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                inspect_suite(statement.body, statement.name)
                continue
            if _is_terminal(statement):
                terminated = True
            for child in ast.iter_child_nodes(statement):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    inspect_suite(child.body, child.name)
                elif isinstance(child, ast.If):
                    inspect_suite(child.body, symbol)
                    inspect_suite(child.orelse, symbol)
                elif isinstance(child, (ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith)):
                    inspect_suite(child.body, symbol)
                    if hasattr(child, "orelse"):
                        inspect_suite(child.orelse, symbol)
                elif isinstance(child, ast.Try):
                    inspect_suite(child.body, symbol)
                    inspect_suite(child.orelse, symbol)
                    inspect_suite(child.finalbody, symbol)
                    for handler in child.handlers:
                        inspect_suite(handler.body, symbol)

    inspect_suite(tree.body, None)
    return findings


def _find_unused_private_helpers(tree: ast.Module) -> list[SmellFinding]:
    references = Counter(
        node.id for node in ast.walk(tree) if isinstance(node, ast.Name)
    )
    exported = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__all__"
            for target in node.targets
        ):
            try:
                exported.update(ast.literal_eval(node.value))
            except (ValueError, TypeError):
                pass

    findings: list[SmellFinding] = []
    for node in tree.body:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("_")
            and not node.name.startswith("__")
            and node.name not in exported
            and references[node.name] == 0
            and not node.decorator_list
        ):
            findings.append(
                SmellFinding(
                    rule_id="R4",
                    line=node.lineno,
                    column=node.col_offset + 1,
                    symbol=node.name,
                    severity="low",
                    reason=f"Private helper {node.name!r} has no references in this module.",
                    source="ast",
                )
            )
    return findings


def detect_custom_smells(tree: ast.Module) -> list[SmellFinding]:
    visitor = ECommerceSmellVisitor(tree)
    visitor.visit(tree)
    findings = visitor.findings + _find_dead_code(tree) + _find_unused_private_helpers(tree)
    unique = {finding.finding_id: finding for finding in findings}
    return sorted(
        unique.values(),
        key=lambda finding: (
            finding.line,
            finding.column or 0,
            finding.rule_id,
            finding.symbol or "",
        ),
    )
