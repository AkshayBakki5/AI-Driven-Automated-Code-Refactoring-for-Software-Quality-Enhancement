import ast
import re
from dataclasses import dataclass
from typing import cast

import libcst as cst
from libcst.metadata import MetadataWrapper, PositionProvider

from app.schemas import SmellFinding


class UnsafeRefactorError(ValueError):
    pass


@dataclass(frozen=True)
class RefactorEdit:
    source: str
    changed: bool
    reason: str


def _literal_from_reason(reason: str) -> object:
    match = re.search(r"Numeric literal (.+?) is embedded", reason)
    if match is None:
        raise UnsafeRefactorError("The R1 finding does not identify its literal.")
    try:
        return ast.literal_eval(match.group(1))
    except (SyntaxError, ValueError) as error:
        raise UnsafeRefactorError("The R1 literal could not be decoded safely.") from error


def _code(node: cst.CSTNode) -> str:
    return cst.Module(body=()).code_for_node(node)


def _ast_node_for_expression(node: cst.BaseExpression) -> ast.expr:
    parsed = ast.parse(_code(node), mode="eval")
    return cast(ast.expr, parsed.body)


def _is_elidable_expression(node: cst.BaseExpression) -> bool:
    expression = _ast_node_for_expression(node)

    def literal_only(part: ast.expr) -> bool:
        if isinstance(part, ast.Constant):
            return True
        if isinstance(part, (ast.Tuple, ast.List, ast.Set)):
            return all(literal_only(element) for element in part.elts)
        if isinstance(part, ast.Dict):
            return all(
                key is not None
                and literal_only(key)
                and literal_only(value)
                for key, value in zip(part.keys, part.values)
            )
        return False

    return literal_only(expression)


def _is_mutable_default(node: cst.BaseExpression) -> bool:
    expression = _ast_node_for_expression(node)
    return isinstance(expression, (ast.List, ast.Dict, ast.Set))


def _statement_for_node(source: str, node: ast.AST) -> ast.stmt | None:
    parents: dict[ast.AST, ast.AST] = {}
    tree = ast.parse(source)
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    current: ast.AST | None = node
    while current is not None and not isinstance(current, ast.stmt):
        current = parents.get(current)
    return current if isinstance(current, ast.stmt) else None


def _line_contains_excluded_name(
    source: str,
    line: int,
    excluded_symbols: set[str],
) -> bool:
    if not excluded_symbols:
        return False
    tree = ast.parse(source)
    for statement in ast.walk(tree):
        if (
            isinstance(statement, ast.stmt)
            and getattr(statement, "lineno", 0) == line
            and any(
                isinstance(node, ast.Name) and node.id in excluded_symbols
                for node in ast.walk(statement)
            )
        ):
            return True
    return False


def _insert_module_statement(
    module: cst.Module,
    statement: cst.BaseStatement,
) -> cst.Module:
    body = list(module.body)
    index = 0
    if body and isinstance(body[0], cst.SimpleStatementLine):
        first = body[0]
        if (
            len(first.body) == 1
            and isinstance(first.body[0], cst.Expr)
            and isinstance(first.body[0].value, cst.SimpleString)
        ):
            index = 1
    while index < len(body):
        item = body[index]
        if isinstance(item, cst.SimpleStatementLine):
            statements = item.body
            is_import = len(statements) == 1 and isinstance(
                statements[0], (cst.Import, cst.ImportFrom)
            )
            if is_import:
                index += 1
                continue
        break
    body.insert(index, statement)
    return module.with_changes(body=tuple(body))


def _constant_name(value: object, names: set[str]) -> str:
    text = str(value).replace("-", "NEG_").replace(".", "_")
    suffix = re.sub(r"\W+", "_", text).strip("_").upper() or "VALUE"
    base = f"REFACTOR_{suffix}"
    candidate = base
    counter = 2
    while candidate in names:
        candidate = f"{base}_{counter}"
        counter += 1
    return candidate


class _NumericReplacement(cst.CSTTransformer):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(
        self,
        line: int,
        column: int,
        replacement: cst.Name,
        negative_value: bool,
    ) -> None:
        self.line = line
        self.column = column - 1
        self.replacement = replacement
        self.negative_value = negative_value
        self.replaced = False

    def leave_Integer(
        self,
        original_node: cst.Integer,
        updated_node: cst.Integer,
    ) -> cst.BaseExpression:
        position = self.get_metadata(PositionProvider, original_node)
        if (
            not self.replaced
            and not self.negative_value
            and position.start.line == self.line
            and position.start.column == self.column
        ):
            self.replaced = True
            return self.replacement
        return updated_node

    def leave_Float(
        self,
        original_node: cst.Float,
        updated_node: cst.Float,
    ) -> cst.BaseExpression:
        position = self.get_metadata(PositionProvider, original_node)
        if (
            not self.replaced
            and not self.negative_value
            and position.start.line == self.line
            and position.start.column == self.column
        ):
            self.replaced = True
            return self.replacement
        return updated_node

    def leave_UnaryOperation(
        self,
        original_node: cst.UnaryOperation,
        updated_node: cst.UnaryOperation,
    ) -> cst.BaseExpression:
        position = self.get_metadata(PositionProvider, original_node)
        if (
            not self.replaced
            and self.negative_value
            and isinstance(original_node.operator, cst.Minus)
            and position.start.line == self.line
            and position.start.column == self.column
        ):
            self.replaced = True
            return self.replacement
        return updated_node


class _ExceptionTransformer(cst.CSTTransformer):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, line: int, logging_name: str, exception_name: str) -> None:
        self.line = line
        self.logging_name = logging_name
        self.exception_name = exception_name
        self.replaced = False

    def leave_ExceptHandler(
        self,
        original_node: cst.ExceptHandler,
        updated_node: cst.ExceptHandler,
    ) -> cst.ExceptHandler:
        position = self.get_metadata(PositionProvider, original_node)
        if self.replaced or position.start.line != self.line:
            return updated_node
        if original_node.type is not None and not (
            isinstance(original_node.type, cst.Name)
            and original_node.type.value == "Exception"
        ):
            return updated_node
        if not isinstance(original_node.body, cst.IndentedBlock):
            return updated_node
        statements = original_node.body.body
        if not statements or any(
            not isinstance(statement, cst.SimpleStatementLine)
            or len(statement.body) != 1
            or not isinstance(statement.body[0], cst.Pass)
            for statement in statements
        ):
            return updated_node
        alias = (
            original_node.name.name.value
            if original_node.name is not None
            else self.exception_name
        )
        log_statement = cst.parse_statement(
            f'{self.logging_name}.warning("Suppressed exception.", exc_info={alias})\n'
        )
        self.replaced = True
        return updated_node.with_changes(
            type=cst.Name("Exception"),
            whitespace_after_except=cst.SimpleWhitespace(" "),
            name=(
                original_node.name
                if original_node.name is not None
                else cst.AsName(name=cst.Name(self.exception_name))
            ),
            body=cst.IndentedBlock(body=(cast(cst.BaseStatement, log_statement),)),
        )


class _ImportAndDeadCodeTransformer(cst.CSTTransformer):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, finding: SmellFinding) -> None:
        self.finding = finding
        self.changed = False

    def _alias_name(self, alias: cst.ImportAlias) -> str:
        if alias.asname is not None:
            return alias.asname.name.value
        value = _code(alias.name)
        return value.split(".")[-1]

    def leave_SimpleStatementLine(
        self,
        original_node: cst.SimpleStatementLine,
        updated_node: cst.SimpleStatementLine,
    ) -> cst.BaseStatement | cst.RemovalSentinel:
        position = self.get_metadata(PositionProvider, original_node)
        if (
            self.finding.rule_id == "R3"
            and self.finding.reason.startswith("This statement is unreachable")
            and position.start.line == self.finding.line
            and not any(
                isinstance(statement, (cst.Import, cst.ImportFrom))
                for statement in original_node.body
            )
        ):
            self.changed = True
            return cst.RemoveFromParent()
        return updated_node

    def leave_Import(
        self,
        original_node: cst.Import,
        updated_node: cst.Import,
    ) -> cst.BaseSmallStatement | cst.RemovalSentinel:
        return self._remove_import_alias(original_node, updated_node)

    def leave_ImportFrom(
        self,
        original_node: cst.ImportFrom,
        updated_node: cst.ImportFrom,
    ) -> cst.BaseSmallStatement | cst.RemovalSentinel:
        if isinstance(original_node.names, cst.ImportStar):
            return updated_node
        if (
            isinstance(original_node.module, cst.Name)
            and original_node.module.value == "__future__"
        ):
            return updated_node
        return self._remove_import_alias(original_node, updated_node)

    def _remove_import_alias(
        self,
        original_node: cst.Import | cst.ImportFrom,
        updated_node: cst.Import | cst.ImportFrom,
    ) -> cst.BaseSmallStatement | cst.RemovalSentinel:
        position = self.get_metadata(PositionProvider, original_node)
        if (
            self.finding.rule_id != "R3"
            or position.start.line != self.finding.line
            or not isinstance(original_node.names, tuple)
        ):
            return updated_node
        matches = [
            alias
            for alias in original_node.names
            if self._alias_name(alias) == self.finding.symbol
        ]
        if not matches:
            return updated_node
        retained = tuple(
            alias
            for alias in updated_node.names
            if self._alias_name(alias) != self.finding.symbol
        )
        self.changed = True
        if not retained:
            return cst.RemoveFromParent()
        return updated_node.with_changes(names=retained)


class _UnusedVariableTransformer(cst.CSTTransformer):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, line: int, symbol: str) -> None:
        self.line = line
        self.symbol = symbol
        self.changed = False

    def leave_Assign(
        self,
        original_node: cst.Assign,
        updated_node: cst.Assign,
    ) -> cst.BaseSmallStatement | cst.RemovalSentinel:
        position = self.get_metadata(PositionProvider, original_node)
        targets = [target.target for target in original_node.targets]
        matching = [
            target
            for target in targets
            if isinstance(target, cst.Name) and target.value == self.symbol
        ]
        if position.start.line != self.line or not matching or len(targets) != 1:
            return updated_node
        self.changed = True
        if _is_elidable_expression(original_node.value):
            return cst.RemoveFromParent()
        return cst.Expr(value=updated_node.value)

    def leave_AnnAssign(
        self,
        original_node: cst.AnnAssign,
        updated_node: cst.AnnAssign,
    ) -> cst.BaseSmallStatement | cst.RemovalSentinel:
        position = self.get_metadata(PositionProvider, original_node)
        if (
            position.start.line != self.line
            or not isinstance(original_node.target, cst.Name)
            or original_node.target.value != self.symbol
        ):
            return updated_node
        self.changed = True
        if original_node.value is None or _is_elidable_expression(original_node.value):
            return cst.RemoveFromParent()
        return cst.Expr(value=updated_node.value)


def _log_alias(source: str) -> str:
    tree = ast.parse(source)
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    base = "_workbench_logging"
    alias = base
    suffix = 2
    while alias in names:
        alias = f"{base}_{suffix}"
        suffix += 1
    return alias


def _insert_logging_import(module: cst.Module, alias: str) -> cst.Module:
    import_line = cst.parse_statement(f"import logging as {alias}\n")
    return _insert_module_statement(module, cast(cst.BaseStatement, import_line))


def _excluded_intact(
    source: str,
    candidate: str,
    excluded_symbols: set[str],
) -> bool:
    if not excluded_symbols:
        return True

    def fingerprints(code: str) -> dict[str, list[str]]:
        tree = ast.parse(code)
        parents: dict[ast.AST, ast.AST] = {}
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                parents[child] = parent
        values = {name: [] for name in excluded_symbols}
        for node in ast.walk(tree):
            if (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and node.name in excluded_symbols
            ):
                values[node.name].append(ast.dump(node, include_attributes=False))
            if isinstance(node, ast.arg) and node.arg in excluded_symbols:
                values[node.arg].append(ast.dump(node, include_attributes=False))
            if isinstance(node, ast.Name) and node.id in excluded_symbols:
                parent = parents.get(node)
                while parent is not None and not isinstance(parent, ast.stmt):
                    parent = parents.get(parent)
                if isinstance(parent, ast.stmt):
                    values[node.id].append(ast.dump(parent, include_attributes=False))
        return {name: sorted(items) for name, items in values.items()}

    try:
        return fingerprints(source) == fingerprints(candidate)
    except SyntaxError:
        return False


def apply_tier1_refactor(
    source: str,
    finding: SmellFinding,
    excluded_symbols: list[str] | tuple[str, ...],
    current_line: int | None = None,
) -> RefactorEdit:
    if finding.tier != "tier1_deterministic":
        return RefactorEdit(source, False, "This finding is not a Tier 1 rule.")
    excluded = set(excluded_symbols)
    target_line = current_line or finding.line
    if finding.symbol in excluded:
        return RefactorEdit(source, False, "The finding's symbol is excluded.")
    if _line_contains_excluded_name(source, target_line, excluded):
        return RefactorEdit(
            source,
            False,
            "The target statement references an excluded symbol.",
        )

    module = cst.parse_module(source)
    if finding.rule_id == "R1":
        value = _literal_from_reason(finding.reason)
        names = {
            node.id for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Name)
        }
        name = _constant_name(value, names | excluded)
        transformer = _NumericReplacement(
            target_line,
            finding.column or 1,
            cst.Name(name),
            isinstance(value, (int, float)) and value < 0,
        )
        wrapper = MetadataWrapper(module)
        updated = wrapper.visit(transformer)
        if not transformer.replaced:
            return RefactorEdit(source, False, "The selected numeric token was not found.")
        constant = cst.SimpleStatementLine(
            leading_lines=(
                (cst.EmptyLine(),)
                if module.body
                and isinstance(module.body[0], cst.SimpleStatementLine)
                and len(module.body[0].body) == 1
                and isinstance(module.body[0].body[0], cst.Expr)
                and isinstance(module.body[0].body[0].value, cst.SimpleString)
                else ()
            ),
            body=(
                cst.Assign(
                    targets=(cst.AssignTarget(target=cst.Name(name)),),
                    value=cst.parse_expression(repr(value)),
                ),
            )
        )
        candidate = _insert_module_statement(updated, constant).code
    elif finding.rule_id == "R2":
        source_names = {
            node.id for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Name)
        }
        exception_name = "_workbench_exc"
        suffix = 2
        while exception_name in source_names | excluded:
            exception_name = f"_workbench_exc_{suffix}"
            suffix += 1
        logging_name = _log_alias(source)
        wrapper = MetadataWrapper(module)
        transformer = _ExceptionTransformer(
            target_line,
            logging_name,
            exception_name,
        )
        updated = wrapper.visit(transformer)
        if not transformer.replaced:
            return RefactorEdit(
                source,
                False,
                "The selected handler is not an empty or silent Exception handler.",
            )
        candidate = _insert_logging_import(updated, logging_name).code
    elif finding.rule_id == "R3":
        transformer = _ImportAndDeadCodeTransformer(finding.model_copy(update={"line": target_line}))
        updated = MetadataWrapper(module).visit(transformer)
        if not transformer.changed:
            return RefactorEdit(source, False, "The selected import or dead statement was not found.")
        candidate = updated.code
    elif finding.rule_id == "R4":
        if finding.symbol is None:
            return RefactorEdit(source, False, "The unused variable has no symbol name.")
        transformer = _UnusedVariableTransformer(target_line, finding.symbol)
        updated = MetadataWrapper(module).visit(transformer)
        if not transformer.changed:
            private_remover = _PrivateHelperTransformer(target_line, finding.symbol)
            updated = MetadataWrapper(module).visit(private_remover)
            if not private_remover.changed:
                argument_remover = _UnusedArgumentTransformer(
                    target_line,
                    finding.symbol,
                )
                updated = MetadataWrapper(module).visit(argument_remover)
            else:
                argument_remover = None
            if not private_remover.changed and not (
                argument_remover is not None and argument_remover.changed
            ):
                return RefactorEdit(source, False, "The unused binding was not safely removable.")
        candidate = updated.code
    elif finding.rule_id == "R5":
        transformer = _MutableDefaultTransformer(
            target_line,
            finding.reason,
            excluded,
        )
        updated = MetadataWrapper(module).visit(transformer)
        if not transformer.changed:
            return RefactorEdit(source, False, "The mutable default was not found or is excluded.")
        candidate = updated.code
    elif finding.rule_id == "R6":
        transformer = _IdiomsTransformer(target_line)
        updated = MetadataWrapper(module).visit(transformer)
        if not transformer.changed:
            return RefactorEdit(source, False, "The selected idiom was not safely recognized.")
        candidate = updated.code
    elif finding.rule_id == "R7":
        transformer = _DispatchTransformer(target_line)
        updated = MetadataWrapper(module).visit(transformer)
        if not transformer.changed:
            return RefactorEdit(source, False, "The selected dispatch ladder was not safely recognized.")
        candidate = updated.code
    else:
        return RefactorEdit(source, False, f"{finding.rule_id} has no Tier 1 transformer.")

    if not _excluded_intact(source, candidate, excluded):
        return RefactorEdit(
            source,
            False,
            "The edit would alter an excluded symbol or one of its statements.",
        )
    try:
        ast.parse(candidate)
    except SyntaxError as error:
        return RefactorEdit(source, False, f"The edit produced invalid syntax: {error.msg}.")
    return RefactorEdit(candidate, True, "Deterministic LibCST edit applied.")


class _PrivateHelperTransformer(cst.CSTTransformer):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, line: int, symbol: str) -> None:
        self.line = line
        self.symbol = symbol
        self.changed = False

    def leave_FunctionDef(
        self,
        original_node: cst.FunctionDef,
        updated_node: cst.FunctionDef,
    ) -> cst.BaseStatement | cst.RemovalSentinel:
        position = self.get_metadata(PositionProvider, original_node)
        if (
            position.start.line == self.line
            and original_node.name.value == self.symbol
            and self.symbol.startswith("_")
            and not original_node.decorators
        ):
            self.changed = True
            return cst.RemoveFromParent()
        return updated_node


class _UnusedArgumentTransformer(cst.CSTTransformer):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, line: int, symbol: str) -> None:
        self.line = line
        self.symbol = symbol
        self.changed = False

    def leave_FunctionDef(
        self,
        original_node: cst.FunctionDef,
        updated_node: cst.FunctionDef,
    ) -> cst.FunctionDef:
        params = updated_node.params
        for field in ("posonly_params", "params", "kwonly_params"):
            current = list(getattr(params, field))
            original_params = list(getattr(original_node.params, field))
            matching = [
                index
                for index, param in enumerate(original_params)
                if param.name.value == self.symbol
                and self.get_metadata(PositionProvider, param).start.line == self.line
            ]
            if not matching:
                continue
            index = matching[0]
            if index != len(current) - 1 or current[index].default is None:
                return updated_node
            current.pop(index)
            self.changed = True
            return updated_node.with_changes(
                params=params.with_changes(**{field: tuple(current)})
            )
        return updated_node


class _MutableDefaultTransformer(cst.CSTTransformer):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, line: int, reason: str, excluded: set[str]) -> None:
        self.line = line
        match = re.search(r"argument '([^']+)'", reason)
        self.parameter = match.group(1) if match else None
        self.excluded = excluded
        self.changed = False

    def leave_FunctionDef(
        self,
        original_node: cst.FunctionDef,
        updated_node: cst.FunctionDef,
    ) -> cst.FunctionDef:
        if self.parameter in self.excluded:
            return updated_node
        parameters = original_node.params
        mutable: list[cst.Param] = []
        for param in [
            *parameters.posonly_params,
            *parameters.params,
            *parameters.kwonly_params,
        ]:
            if (
                param.name.value == self.parameter
                and param.default is not None
                and self.get_metadata(PositionProvider, param).start.line == self.line
                and _is_mutable_default(param.default)
            ):
                mutable.append(param)
        if len(mutable) != 1:
            return updated_node
        updated_params = updated_node.params

        def replace_param(param: cst.Param) -> cst.Param:
            if param.name.value == self.parameter:
                return param.with_changes(default=cst.Name("None"))
            return param

        updated_params = updated_params.with_changes(
            posonly_params=tuple(map(replace_param, updated_params.posonly_params)),
            params=tuple(map(replace_param, updated_params.params)),
            kwonly_params=tuple(map(replace_param, updated_params.kwonly_params)),
        )
        if not isinstance(updated_node.body, cst.IndentedBlock):
            return updated_node
        guard = cst.If(
            test=cst.Comparison(
                left=cst.Name(self.parameter or ""),
                comparisons=(
                    cst.ComparisonTarget(
                        operator=cst.Is(),
                        comparator=cst.Name("None"),
                    ),
                ),
            ),
            body=cst.IndentedBlock(
                body=(
                    cst.SimpleStatementLine(
                        body=(
                            cst.Assign(
                                targets=(
                                    cst.AssignTarget(
                                        target=cst.Name(self.parameter or ""),
                                    ),
                                ),
                                value=mutable[0].default,
                            ),
                        ),
                    ),
                ),
            ),
        )
        body = list(updated_node.body.body)
        insertion = 0
        if body and isinstance(body[0], cst.SimpleStatementLine):
            first = body[0]
            if len(first.body) == 1 and isinstance(first.body[0], cst.Expr) and isinstance(
                first.body[0].value, cst.SimpleString
            ):
                insertion = 1
        body.insert(insertion, guard)
        self.changed = True
        return updated_node.with_changes(
            params=updated_params,
            body=updated_node.body.with_changes(body=tuple(body)),
        )


class _IdiomsTransformer(cst.CSTTransformer):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, line: int) -> None:
        self.line = line
        self.changed = False

    def leave_Comparison(
        self,
        original_node: cst.Comparison,
        updated_node: cst.Comparison,
    ) -> cst.BaseExpression:
        position = self.get_metadata(PositionProvider, original_node)
        if position.start.line != self.line or len(original_node.comparisons) != 1:
            return updated_node
        comparison = original_node.comparisons[0]
        if (
            isinstance(original_node.left, cst.Call)
            and isinstance(original_node.left.func, cst.Name)
            and original_node.left.func.value == "len"
            and len(original_node.left.args) == 1
            and isinstance(comparison.operator, cst.GreaterThan)
            and isinstance(comparison.comparator, cst.Integer)
            and comparison.comparator.value == "0"
        ):
            self.changed = True
            return cst.Call(
                func=cst.Name("bool"),
                args=(cst.Arg(original_node.left.args[0].value),),
            )
        if (
            isinstance(comparison.operator, cst.In)
            and isinstance(comparison.comparator, cst.List)
            and comparison.comparator.elements
            and all(isinstance(element, cst.Element) for element in comparison.comparator.elements)
        ):
            values = [
                _ast_node_for_expression(cast(cst.Element, element).value)
                for element in comparison.comparator.elements
            ]
            if not all(isinstance(value, ast.Constant) for value in values):
                return updated_node
            self.changed = True
            return updated_node.with_changes(
                comparisons=(
                    comparison.with_changes(
                        comparator=cst.Set(
                            elements=tuple(
                                cst.Element(cast(cst.Element, element).value)
                                for element in comparison.comparator.elements
                            )
                        )
                    ),
                )
            )
        return updated_node

    def leave_BooleanOperation(
        self,
        original_node: cst.BooleanOperation,
        updated_node: cst.BooleanOperation,
    ) -> cst.BaseExpression:
        position = self.get_metadata(PositionProvider, original_node)
        if (
            position.start.line != self.line
            or not isinstance(original_node.operator, cst.And)
            or not isinstance(original_node.left, cst.Comparison)
            or not isinstance(original_node.right, cst.Comparison)
        ):
            return updated_node
        left, right = original_node.left, original_node.right
        if (
            len(left.comparisons) == len(right.comparisons) == 1
            and isinstance(left.comparisons[0].operator, cst.LessThan)
            and isinstance(right.comparisons[0].operator, cst.LessThan)
            and _code(left.comparisons[0].comparator) == _code(right.left)
            and isinstance(left.comparisons[0].comparator, cst.Name)
        ):
            self.changed = True
            return cst.Comparison(
                left=left.left,
                comparisons=(
                    left.comparisons[0],
                    right.comparisons[0],
                ),
            )
        return updated_node


def _simple_return(block: cst.BaseSuite) -> cst.Return | None:
    if not isinstance(block, cst.IndentedBlock) or len(block.body) != 1:
        return None
    line = block.body[0]
    if (
        not isinstance(line, cst.SimpleStatementLine)
        or len(line.body) != 1
        or not isinstance(line.body[0], cst.Return)
        or line.body[0].value is None
    ):
        return None
    expression = _ast_node_for_expression(line.body[0].value)
    return line.body[0] if isinstance(expression, ast.Constant) else None


class _DispatchTransformer(cst.CSTTransformer):
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(self, line: int) -> None:
        self.line = line
        self.changed = False

    def _condition(self, node: cst.If) -> tuple[cst.Name, cst.BaseExpression] | None:
        if (
            not isinstance(node.test, cst.Comparison)
            or len(node.test.comparisons) != 1
            or not isinstance(node.test.comparisons[0].operator, cst.Equal)
        ):
            return None
        left = node.test.left
        right = node.test.comparisons[0].comparator
        if isinstance(left, cst.Name):
            name, key = left, right
        elif isinstance(right, cst.Name):
            name, key = right, left
        else:
            return None
        try:
            key_value = ast.literal_eval(_code(key))
        except (ValueError, SyntaxError):
            return None
        if type(key_value) not in (str, bytes, int, float, bool, type(None)):
            return None
        return name, key

    def _collect(
        self,
        node: cst.If,
        name: cst.Name | None,
        keys: list[cst.BaseExpression],
        values: list[cst.BaseExpression],
    ) -> tuple[cst.Name, cst.BaseExpression] | None:
        condition = self._condition(node)
        result = _simple_return(node.body)
        if condition is None or result is None or result.value is None:
            return None
        current_name, key = condition
        if name is not None and current_name.value != name.value:
            return None
        if any(_code(existing) == _code(key) for existing in keys):
            return None
        keys.append(key)
        values.append(result.value)
        if isinstance(node.orelse, cst.If):
            return self._collect(node.orelse, current_name, keys, values)
        default_suite = (
            node.orelse.body
            if isinstance(node.orelse, cst.Else)
            else node.orelse
        )
        default = _simple_return(default_suite) if default_suite is not None else None
        if default is None or default.value is None:
            return None
        values.append(default.value)
        return current_name, default.value

    def leave_If(
        self,
        original_node: cst.If,
        updated_node: cst.If,
    ) -> cst.BaseStatement:
        position = self.get_metadata(PositionProvider, original_node)
        if position.start.line != self.line:
            return updated_node
        keys: list[cst.BaseExpression] = []
        values: list[cst.BaseExpression] = []
        result = self._collect(original_node, None, keys, values)
        if result is None or len(values) != len(keys) + 1:
            return updated_node
        name, default = result
        mapping = cst.Dict(
            elements=tuple(
                cst.DictElement(key=key, value=value)
                for key, value in zip(keys, values[:-1])
            )
        )
        lookup = cst.Call(
            func=cst.Attribute(value=mapping, attr=cst.Name("get")),
            args=(cst.Arg(name), cst.Arg(default)),
        )
        self.changed = True
        return cst.SimpleStatementLine(
            body=(cst.Return(value=lookup),),
        )
