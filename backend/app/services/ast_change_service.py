"""Python AST-based symbol extraction and structural change detection."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ExtractedSymbol:
    """Normalized AST representation of a Python symbol."""

    symbol_name: str
    qualified_name: str
    symbol_type: str
    start_line: int
    end_line: int
    signature: str
    decorators: tuple[str, ...]
    body_dump: str
    is_async: bool = False


@dataclass(frozen=True)
class SymbolChange:
    """Detected change for a single Python symbol."""

    symbol_name: str
    qualified_name: str
    symbol_type: str
    change_type: str  # added | modified | deleted
    old_start_line: int | None
    old_end_line: int | None
    new_start_line: int | None
    new_end_line: int | None
    signature_changed: bool
    old_signature: str | None
    new_signature: str | None
    decorators: list[str] = field(default_factory=list)
    is_async: bool = False


@dataclass(frozen=True)
class ASTDiffResult:
    """Complete AST comparison result for a single file."""

    symbol_changes: list[SymbolChange]
    warnings: list[str]
    supported: bool = True


def _unparse_node(node: ast.AST) -> str:
    """Safely unparse an AST node to canonical source text."""
    return ast.unparse(node)


def _format_function_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Build a canonical signature string for a function or method."""
    args_parts: list[str] = []
    posonly = getattr(node.args, "posonlyargs", [])
    regular = node.args.args
    all_positional = list(posonly) + list(regular)
    num_pos = len(all_positional)
    defaults = node.args.defaults
    default_offset = num_pos - len(defaults)

    for idx, arg in enumerate(all_positional):
        ann = f": {_unparse_node(arg.annotation)}" if arg.annotation else ""
        default_str = ""
        if idx >= default_offset:
            default_node = defaults[idx - default_offset]
            default_str = f" = {_unparse_node(default_node)}"
        args_parts.append(f"{arg.arg}{ann}{default_str}")
        if posonly and idx == len(posonly) - 1:
            args_parts.append("/")

    if node.args.vararg:
        ann = f": {_unparse_node(node.args.vararg.annotation)}" if node.args.vararg.annotation else ""
        args_parts.append(f"*{node.args.vararg.arg}{ann}")
    elif node.args.kwonlyargs:
        args_parts.append("*")

    for kwarg, kw_default in zip(node.args.kwonlyargs, node.args.kw_defaults):
        ann = f": {_unparse_node(kwarg.annotation)}" if kwarg.annotation else ""
        default_str = f" = {_unparse_node(kw_default)}" if kw_default is not None else ""
        args_parts.append(f"{kwarg.arg}{ann}{default_str}")

    if node.args.kwarg:
        ann = f": {_unparse_node(node.args.kwarg.annotation)}" if node.args.kwarg.annotation else ""
        args_parts.append(f"**{node.args.kwarg.arg}{ann}")

    ret = f" -> {_unparse_node(node.returns)}" if node.returns else ""
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    return f"{prefix} {node.name}({', '.join(args_parts)}){ret}"


def _format_class_signature(node: ast.ClassDef) -> str:
    """Build a canonical signature string for a class definition."""
    bases = [_unparse_node(b) for b in node.bases]
    keywords = [
        f"{kw.arg}={_unparse_node(kw.value)}" if kw.arg else f"**{_unparse_node(kw.value)}"
        for kw in node.keywords
    ]
    parts = bases + keywords
    return f"class {node.name}({', '.join(parts)})" if parts else f"class {node.name}"


class _SymbolVisitor(ast.NodeVisitor):
    """Collect functions, methods, classes, and imports with qualified names."""

    def __init__(self) -> None:
        self.symbols: dict[str, ExtractedSymbol] = {}
        self._scope: list[tuple[str, str]] = []  # (name, 'class' | 'function')

    def _qualify(self, name: str) -> str:
        if not self._scope:
            return name
        prefix = ".".join(item[0] for item in self._scope)
        return f"{prefix}.{name}"

    def _register(self, sym: ExtractedSymbol) -> None:
        key = f"{sym.symbol_type}:{sym.qualified_name}"
        if key in self.symbols:
            # Disambiguate duplicate definitions in the same scope by line
            key = f"{key}@{sym.start_line}"
        self.symbols[key] = sym

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        qual = self._qualify(node.name)
        decorators = tuple(_unparse_node(d) for d in node.decorator_list)
        sig = _format_class_signature(node)
        body_dump = "|".join(ast.dump(stmt, include_attributes=False) for stmt in node.body)
        self._register(
            ExtractedSymbol(
                symbol_name=node.name,
                qualified_name=qual,
                symbol_type="class",
                start_line=node.lineno,
                end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
                signature=f"{decorators}:{sig}",
                decorators=decorators,
                body_dump=body_dump,
            )
        )
        self._scope.append((node.name, "class"))
        self.generic_visit(node)
        self._scope.pop()

    def _visit_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        qual = self._qualify(node.name)
        in_class = bool(self._scope and self._scope[-1][1] == "class")
        is_async = isinstance(node, ast.AsyncFunctionDef)
        if in_class:
            sym_type = "async_method" if is_async else "method"
        else:
            sym_type = "async_function" if is_async else "function"

        decorators = tuple(_unparse_node(d) for d in node.decorator_list)
        sig = _format_function_signature(node)
        body_dump = "|".join(ast.dump(stmt, include_attributes=False) for stmt in node.body)
        self._register(
            ExtractedSymbol(
                symbol_name=node.name,
                qualified_name=qual,
                symbol_type=sym_type,
                start_line=node.lineno,
                end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
                signature=f"{decorators}:{sig}",
                decorators=decorators,
                body_dump=body_dump,
                is_async=is_async,
            )
        )
        self._scope.append((node.name, "function"))
        self.generic_visit(node)
        self._scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_func(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_func(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            name = alias.asname or alias.name
            qual = self._qualify(f"import:{alias.name}")
            sig = f"import {alias.name}" + (f" as {alias.asname}" if alias.asname else "")
            self._register(
                ExtractedSymbol(
                    symbol_name=name,
                    qualified_name=qual,
                    symbol_type="import",
                    start_line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
                    signature=sig,
                    decorators=(),
                    body_dump=sig,
                )
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = f"{'.' * node.level}{node.module or ''}"
        for alias in node.names:
            name = alias.asname or alias.name
            qual = self._qualify(f"from:{module}:{alias.name}")
            sig = f"from {module} import {alias.name}" + (
                f" as {alias.asname}" if alias.asname else ""
            )
            self._register(
                ExtractedSymbol(
                    symbol_name=name,
                    qualified_name=qual,
                    symbol_type="import",
                    start_line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno) or node.lineno,
                    signature=sig,
                    decorators=(),
                    body_dump=sig,
                )
            )


def extract_python_symbols(source: str) -> tuple[dict[str, ExtractedSymbol], str | None]:
    """Parse Python source into a mapping of keyed ExtractedSymbol instances."""
    if not source.strip():
        return {}, None
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return {}, f"Python syntax error at line {exc.lineno}: {exc.msg}"

    visitor = _SymbolVisitor()
    visitor.visit(tree)
    return visitor.symbols, None


def detect_python_ast_changes(
    old_source: str | None,
    new_source: str | None,
    language: str | None = "python",
) -> ASTDiffResult:
    """Compare old and new Python source strings using AST rather than line numbers."""
    if language != "python":
        return ASTDiffResult(
            symbol_changes=[],
            warnings=[f"Language '{language or 'unknown'}' is unsupported for Python AST analysis."],
            supported=False,
        )

    warnings: list[str] = []
    old_symbols: dict[str, ExtractedSymbol] = {}
    new_symbols: dict[str, ExtractedSymbol] = {}

    if old_source is not None:
        old_symbols, old_err = extract_python_symbols(old_source)
        if old_err:
            warnings.append(f"Old version: {old_err}")
    if new_source is not None:
        new_symbols, new_err = extract_python_symbols(new_source)
        if new_err:
            warnings.append(f"New version: {new_err}")

    if warnings:
        return ASTDiffResult(symbol_changes=[], warnings=warnings, supported=True)

    changes: list[SymbolChange] = []
    all_keys = sorted(set(old_symbols.keys()) | set(new_symbols.keys()))

    for key in all_keys:
        old_sym = old_symbols.get(key)
        new_sym = new_symbols.get(key)

        if old_sym is None and new_sym is not None:
            changes.append(
                SymbolChange(
                    symbol_name=new_sym.symbol_name,
                    qualified_name=new_sym.qualified_name,
                    symbol_type=new_sym.symbol_type,
                    change_type="added",
                    old_start_line=None,
                    old_end_line=None,
                    new_start_line=new_sym.start_line,
                    new_end_line=new_sym.end_line,
                    signature_changed=True,
                    old_signature=None,
                    new_signature=new_sym.signature,
                    decorators=list(new_sym.decorators),
                    is_async=new_sym.is_async,
                )
            )
        elif old_sym is not None and new_sym is None:
            changes.append(
                SymbolChange(
                    symbol_name=old_sym.symbol_name,
                    qualified_name=old_sym.qualified_name,
                    symbol_type=old_sym.symbol_type,
                    change_type="deleted",
                    old_start_line=old_sym.start_line,
                    old_end_line=old_sym.end_line,
                    new_start_line=None,
                    new_end_line=None,
                    signature_changed=True,
                    old_signature=old_sym.signature,
                    new_signature=None,
                    decorators=list(old_sym.decorators),
                    is_async=old_sym.is_async,
                )
            )
        elif old_sym is not None and new_sym is not None:
            sig_changed = old_sym.signature != new_sym.signature
            body_changed = old_sym.body_dump != new_sym.body_dump
            if sig_changed or body_changed:
                changes.append(
                    SymbolChange(
                        symbol_name=new_sym.symbol_name,
                        qualified_name=new_sym.qualified_name,
                        symbol_type=new_sym.symbol_type,
                        change_type="modified",
                        old_start_line=old_sym.start_line,
                        old_end_line=old_sym.end_line,
                        new_start_line=new_sym.start_line,
                        new_end_line=new_sym.end_line,
                        signature_changed=sig_changed,
                        old_signature=old_sym.signature,
                        new_signature=new_sym.signature,
                        decorators=list(new_sym.decorators),
                        is_async=new_sym.is_async,
                    )
                )

    return ASTDiffResult(symbol_changes=changes, warnings=[], supported=True)
