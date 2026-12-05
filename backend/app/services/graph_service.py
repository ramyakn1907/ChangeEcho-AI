"""Code dependency graph construction, traversal, and cycle detection using NetworkX."""

from __future__ import annotations

import ast
import re
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import networkx as nx

from app.services.github_service import _detect_language

REL_CONTAINS = "CONTAINS"
REL_IMPORTS = "IMPORTS"
REL_CALLS = "CALLS"
REL_INHERITS = "INHERITS"
REL_REFERENCES = "REFERENCES"
REL_DEFINES = "DEFINES"

_JS_IMPORT_RE = re.compile(
    r"""(?:import\s+.*?\s+from\s+['"]([^'"]+)['"]|require\(\s*['"]([^'"]+)['"]\s*\))"""
)


@dataclass
class GraphNodeSpec:
    """Normalized node specification before insertion into NetworkX."""

    node_id: str
    node_type: str  # Repository | File | Module | Class | Function | Method | Import | Symbol
    name: str
    qualified_name: str
    file_path: str | None
    language: str | None
    start_line: int | None = None
    end_line: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class GraphEdgeSpec:
    """Normalized directed edge specification before insertion into NetworkX."""

    source_id: str
    target_id: str
    relationship_type: str
    file_path: str | None = None
    line_number: int | None = None
    confidence: float = 1.0
    resolution_status: str = "resolved"  # resolved | external | unresolved
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class BuiltRepositoryGraph:
    """Container for the constructed NetworkX graph, warnings, cycles, and stats."""

    graph: nx.MultiDiGraph
    warnings: list[dict[str, str]]
    cycles: list[dict[str, Any]]
    statistics: dict[str, Any]


def _path_to_module_name(rel_path: str) -> str:
    """Convert a relative Python file path into a dotted module name."""
    pure = Path(rel_path)
    parts = list(pure.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts else pure.stem


def _resolve_relative_import(current_module: str, module: str | None, level: int) -> str:
    """Resolve a Python relative import against current_module."""
    if level == 0:
        return module or ""
    parts = current_module.split(".") if current_module else []
    base_parts = parts[: max(0, len(parts) - level)]
    if module:
        return ".".join([*base_parts, module]) if base_parts else module
    return ".".join(base_parts)


def _node_dict(spec: GraphNodeSpec) -> dict[str, Any]:
    return {
        "node_id": spec.node_id,
        "node_type": spec.node_type,
        "name": spec.name,
        "qualified_name": spec.qualified_name,
        "file_path": spec.file_path,
        "language": spec.language,
        "start_line": spec.start_line,
        "end_line": spec.end_line,
        "metadata": spec.metadata,
    }


def _add_node(graph: nx.MultiDiGraph, spec: GraphNodeSpec) -> None:
    if spec.node_id not in graph:
        graph.add_node(spec.node_id, **_node_dict(spec))


def add_graph_relationships(
    graph: nx.MultiDiGraph,
    edges: list[GraphEdgeSpec],
) -> None:
    """Add directed edges to graph while avoiding duplicate (src, dst, rel, line) edges."""
    for edge in edges:
        if edge.source_id not in graph or edge.target_id not in graph:
            continue
        existing = graph.get_edge_data(edge.source_id, edge.target_id, default={})
        duplicate = any(
            data.get("relationship_type") == edge.relationship_type
            and data.get("line_number") == edge.line_number
            for data in existing.values()
        )
        if duplicate:
            continue
        graph.add_edge(
            edge.source_id,
            edge.target_id,
            relationship_type=edge.relationship_type,
            file_path=edge.file_path,
            line_number=edge.line_number,
            confidence=edge.confidence,
            resolution_status=edge.resolution_status,
            metadata=edge.metadata,
        )


def extract_file_nodes(
    files_snapshot: dict[str, str],
    repository_name: str = "repository",
) -> tuple[GraphNodeSpec, dict[str, GraphNodeSpec], list[GraphEdgeSpec]]:
    """Create Repository root node, File nodes, and CONTAINS edges."""
    repo_node = GraphNodeSpec(
        node_id=f"repository:{repository_name}",
        node_type="Repository",
        name=repository_name,
        qualified_name=repository_name,
        file_path=None,
        language=None,
    )
    file_nodes: dict[str, GraphNodeSpec] = {}
    edges: list[GraphEdgeSpec] = []

    for rel_path in sorted(files_snapshot.keys()):
        lang = _detect_language(Path(rel_path))
        fnode = GraphNodeSpec(
            node_id=f"file:{rel_path}",
            node_type="File",
            name=Path(rel_path).name,
            qualified_name=rel_path,
            file_path=rel_path,
            language=lang,
        )
        file_nodes[rel_path] = fnode
        edges.append(
            GraphEdgeSpec(
                source_id=repo_node.node_id,
                target_id=fnode.node_id,
                relationship_type=REL_CONTAINS,
                file_path=rel_path,
            )
        )
    return repo_node, file_nodes, edges


def extract_module_nodes(
    files_snapshot: dict[str, str],
) -> tuple[dict[str, GraphNodeSpec], dict[str, str], list[GraphEdgeSpec]]:
    """Create Module nodes for source files and map module names to node IDs."""
    module_nodes: dict[str, GraphNodeSpec] = {}
    module_to_file: dict[str, str] = {}
    edges: list[GraphEdgeSpec] = []

    for rel_path in sorted(files_snapshot.keys()):
        lang = _detect_language(Path(rel_path))
        mod_name = _path_to_module_name(rel_path) if lang == "python" else rel_path
        mnode = GraphNodeSpec(
            node_id=f"module:{mod_name}",
            node_type="Module",
            name=mod_name.split(".")[-1] if "." in mod_name else mod_name,
            qualified_name=mod_name,
            file_path=rel_path,
            language=lang,
        )
        module_nodes[rel_path] = mnode
        if lang == "python":
            module_to_file[mod_name] = rel_path
        edges.append(
            GraphEdgeSpec(
                source_id=f"file:{rel_path}",
                target_id=mnode.node_id,
                relationship_type=REL_CONTAINS,
                file_path=rel_path,
            )
        )
    return module_nodes, module_to_file, edges


class _ProjectModuleResolver:
    """Resolve absolute Python imports to project modules, including subfolder source roots.

    Graph modules are named from the repository root (``backend.app.core.config``), while code
    imports them from its own source root (``app.core.config``). A direct match always wins;
    otherwise the import may match a module *suffix*, but only when:

    * the stripped prefix is a plausible source root: no directory in it is a Python package
      (has ``__init__.py``), so ``backend`` qualifies but ``backend.app.core`` does not;
    * the import does not name a standard-library module; and
    * exactly one project module matches. Several matches are reported as ambiguous and are
      never guessed.
    """

    def __init__(self, known_modules: dict[str, str]) -> None:
        self.known_modules = known_modules
        self._suffix_index: dict[str, list[str]] = {}
        for mod in known_modules:
            parts = mod.split(".")
            for i in range(1, len(parts)):
                if ".".join(parts[:i]) in known_modules:
                    break  # the prefix is a package, so it (and anything deeper) is not a source root
                self._suffix_index.setdefault(".".join(parts[i:]), []).append(mod)

    def resolve(self, name: str) -> tuple[str | None, list[str]]:
        """Return (project module, []) or (None, ambiguous candidates) for an exact module name."""
        if not name:
            return None, []
        if name in self.known_modules:
            return name, []
        if name.split(".")[0] in sys.stdlib_module_names:
            return None, []
        candidates = self._suffix_index.get(name, [])
        if len(candidates) == 1:
            return candidates[0], []
        return None, sorted(candidates)

    def canonicalize(self, dotted: str) -> tuple[str, bool, list[str]]:
        """Map an imported dotted name onto its project module via its longest resolvable prefix.

        Returns (name, is_local, ambiguous_candidates). Names that do not resolve are returned
        unchanged; the first ambiguous prefix stops the search so nothing is guessed.
        """
        parts = dotted.split(".")
        for i in range(len(parts), 0, -1):
            head = ".".join(parts[:i])
            resolved, candidates = self.resolve(head)
            if resolved is not None:
                return ".".join([resolved, *parts[i:]]), True, []
            if candidates:
                return dotted, False, candidates
        return dotted, False, []


class _PythonGraphASTVisitor(ast.NodeVisitor):
    """Extract classes, functions, methods, imports, calls, inheritance, and references."""

    def __init__(
        self,
        rel_path: str,
        module_name: str,
        module_node_id: str,
        known_modules: dict[str, str],
    ) -> None:
        self.rel_path = rel_path
        self.module_name = module_name
        self.module_node_id = module_node_id
        self.known_modules = known_modules
        self.resolver = _ProjectModuleResolver(known_modules)

        self.nodes: list[GraphNodeSpec] = []
        self.edges: list[GraphEdgeSpec] = []

        self._scope: list[tuple[str, str, str]] = []  # (name, kind, node_id)
        self._local_symbols: dict[str, str] = {}  # local_name -> node_id
        self._import_aliases: dict[str, tuple[str, bool]] = {}  # alias -> (target_module_or_sym, is_local)

    def _current_container_id(self) -> str:
        return self._scope[-1][2] if self._scope else self.module_node_id

    def _qualify(self, name: str) -> str:
        if not self._scope:
            return f"{self.module_name}.{name}" if self.module_name else name
        prefix = ".".join(item[0] for item in self._scope)
        return f"{self.module_name}.{prefix}.{name}" if self.module_name else f"{prefix}.{name}"

    def _register_import_node(
        self,
        target_name: str,
        alias_name: str,
        line_no: int,
        is_local: bool,
        ambiguous_candidates: list[str] | None = None,
    ) -> None:
        imp_node_id = f"import:{self.module_name}:{target_name}:{line_no}"
        import_metadata: dict[str, Any] = {"external": not is_local}
        if ambiguous_candidates:
            import_metadata = {
                "external": False,
                "ambiguous": True,
                "candidates": list(ambiguous_candidates),
            }
        self.nodes.append(
            GraphNodeSpec(
                node_id=imp_node_id,
                node_type="Import",
                name=alias_name,
                qualified_name=target_name,
                file_path=self.rel_path,
                language="python",
                start_line=line_no,
                end_line=line_no,
                metadata=import_metadata,
            )
        )
        self.edges.append(
            GraphEdgeSpec(
                source_id=self.module_node_id,
                target_id=imp_node_id,
                relationship_type=REL_CONTAINS,
                file_path=self.rel_path,
                line_number=line_no,
            )
        )

        top_mod = target_name.split(".")[0]
        if is_local:
            # Resolve to the deepest matching local module
            matched_mod = target_name if target_name in self.known_modules else None
            if matched_mod is None and "." in target_name:
                parent_mod = target_name.rsplit(".", 1)[0]
                if parent_mod in self.known_modules:
                    matched_mod = parent_mod
            if matched_mod is None and top_mod in self.known_modules:
                matched_mod = top_mod
            if matched_mod is None:
                # Canonicalized source-root imports: use the deepest known module prefix.
                parts = target_name.split(".")
                for i in range(len(parts) - 1, 0, -1):
                    prefix = ".".join(parts[:i])
                    if prefix in self.known_modules:
                        matched_mod = prefix
                        break
            if matched_mod:
                self.edges.append(
                    GraphEdgeSpec(
                        source_id=self.module_node_id,
                        target_id=f"module:{matched_mod}",
                        relationship_type=REL_IMPORTS,
                        file_path=self.rel_path,
                        line_number=line_no,
                        confidence=1.0,
                        resolution_status="resolved",
                    )
                )
                return

        if ambiguous_candidates:
            # Several project modules match: record the uncertainty instead of guessing.
            unresolved_id = f"unresolved:import:{target_name}"
            self.nodes.append(
                GraphNodeSpec(
                    node_id=unresolved_id,
                    node_type="Module",
                    name=target_name,
                    qualified_name=target_name,
                    file_path=None,
                    language="python",
                    metadata={
                        "unresolved": True,
                        "ambiguous": True,
                        "candidates": list(ambiguous_candidates),
                    },
                )
            )
            self.edges.append(
                GraphEdgeSpec(
                    source_id=self.module_node_id,
                    target_id=unresolved_id,
                    relationship_type=REL_IMPORTS,
                    file_path=self.rel_path,
                    line_number=line_no,
                    confidence=0.3,
                    resolution_status="unresolved",
                )
            )
            return

        ext_id = f"external:{target_name}"
        self.nodes.append(
            GraphNodeSpec(
                node_id=ext_id,
                node_type="Module",
                name=target_name,
                qualified_name=target_name,
                file_path=None,
                language=None,
                metadata={"external": True},
            )
        )
        self.edges.append(
            GraphEdgeSpec(
                source_id=self.module_node_id,
                target_id=ext_id,
                relationship_type=REL_IMPORTS,
                file_path=self.rel_path,
                line_number=line_no,
                confidence=1.0,
                resolution_status="external",
            )
        )

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            local_name = alias.asname or alias.name.split(".")[0]
            # For repository-root layouts this is equivalent to the previous check
            # (full name or top-level package known); it additionally maps source-root
            # imports such as ``app.core.config`` onto ``backend.app.core.config``.
            target_name, is_local, ambiguous = self.resolver.canonicalize(alias.name)
            self._import_aliases[local_name] = (target_name, is_local)
            self._register_import_node(target_name, local_name, node.lineno, is_local, ambiguous)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        resolved_mod = _resolve_relative_import(self.module_name, node.module, node.level)
        ambiguous: list[str] = []
        if node.level == 0 and resolved_mod:
            # Relative imports are already anchored to this module; only absolute ones need
            # source-root resolution.
            canonical, canonical_local, ambiguous = self.resolver.canonicalize(resolved_mod)
            if canonical_local:
                resolved_mod = canonical
        is_local = resolved_mod in self.known_modules
        for alias in node.names:
            local_name = alias.asname or alias.name
            target = f"{resolved_mod}.{alias.name}" if resolved_mod else alias.name
            if not is_local and target in self.known_modules:
                is_local = True
            self._import_aliases[local_name] = (target, is_local)
            self._register_import_node(
                resolved_mod or target, local_name, node.lineno, is_local, ambiguous
            )

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        qual = self._qualify(node.name)
        cls_id = f"class:{qual}"
        end_line = getattr(node, "end_lineno", node.lineno) or node.lineno
        self.nodes.append(
            GraphNodeSpec(
                node_id=cls_id,
                node_type="Class",
                name=node.name,
                qualified_name=qual,
                file_path=self.rel_path,
                language="python",
                start_line=node.lineno,
                end_line=end_line,
            )
        )
        self._local_symbols[node.name] = cls_id
        parent_id = self._current_container_id()
        self.edges.append(
            GraphEdgeSpec(
                source_id=parent_id,
                target_id=cls_id,
                relationship_type=REL_DEFINES,
                file_path=self.rel_path,
                line_number=node.lineno,
            )
        )
        self.edges.append(
            GraphEdgeSpec(
                source_id=f"file:{self.rel_path}",
                target_id=cls_id,
                relationship_type=REL_CONTAINS,
                file_path=self.rel_path,
                line_number=node.lineno,
            )
        )

        # Inheritance extraction
        for base in node.bases:
            base_name = ast.unparse(base)
            if base_name in self._local_symbols:
                target_id = self._local_symbols[base_name]
                status = "resolved"
                conf = 1.0
            elif base_name in self._import_aliases:
                imp_target, is_local = self._import_aliases[base_name]
                target_id = f"class:{imp_target}" if is_local else f"external:{imp_target}"
                if target_id not in {n.node_id for n in self.nodes}:
                    self.nodes.append(
                        GraphNodeSpec(
                            node_id=target_id,
                            node_type="Class" if is_local else "Symbol",
                            name=base_name,
                            qualified_name=imp_target,
                            file_path=None,
                            language="python" if is_local else None,
                            metadata={"external": not is_local},
                        )
                    )
                status = "resolved" if is_local else "external"
                conf = 0.85 if is_local else 1.0
            else:
                target_id = f"unresolved:class:{base_name}"
                self.nodes.append(
                    GraphNodeSpec(
                        node_id=target_id,
                        node_type="Symbol",
                        name=base_name,
                        qualified_name=base_name,
                        file_path=None,
                        language=None,
                        metadata={"unresolved": True},
                    )
                )
                status = "unresolved"
                conf = 0.5

            self.edges.append(
                GraphEdgeSpec(
                    source_id=cls_id,
                    target_id=target_id,
                    relationship_type=REL_INHERITS,
                    file_path=self.rel_path,
                    line_number=node.lineno,
                    confidence=conf,
                    resolution_status=status,
                )
            )

        self._scope.append((node.name, "class", cls_id))
        self.generic_visit(node)
        self._scope.pop()

    def _visit_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        in_class = bool(self._scope and self._scope[-1][1] == "class")
        node_type = "Method" if in_class else "Function"
        qual = self._qualify(node.name)
        func_id = f"{node_type.lower()}:{qual}"
        end_line = getattr(node, "end_lineno", node.lineno) or node.lineno

        self.nodes.append(
            GraphNodeSpec(
                node_id=func_id,
                node_type=node_type,
                name=node.name,
                qualified_name=qual,
                file_path=self.rel_path,
                language="python",
                start_line=node.lineno,
                end_line=end_line,
                metadata={"is_async": isinstance(node, ast.AsyncFunctionDef)},
            )
        )
        if not in_class:
            self._local_symbols[node.name] = func_id
        else:
            cls_name = self._scope[-1][0]
            self._local_symbols[f"{cls_name}.{node.name}"] = func_id

        container_id = self._current_container_id()
        self.edges.append(
            GraphEdgeSpec(
                source_id=container_id,
                target_id=func_id,
                relationship_type=REL_DEFINES,
                file_path=self.rel_path,
                line_number=node.lineno,
            )
        )
        self.edges.append(
            GraphEdgeSpec(
                source_id=f"file:{self.rel_path}",
                target_id=func_id,
                relationship_type=REL_CONTAINS,
                file_path=self.rel_path,
                line_number=node.lineno,
            )
        )

        # Decorator references
        for dec in node.decorator_list:
            dec_name = ast.unparse(dec).split("(")[0]
            ref_id = self._local_symbols.get(dec_name) or f"symbol:{dec_name}"
            if ref_id.startswith("symbol:"):
                self.nodes.append(
                    GraphNodeSpec(
                        node_id=ref_id,
                        node_type="Symbol",
                        name=dec_name,
                        qualified_name=dec_name,
                        file_path=None,
                        language=None,
                        metadata={"unresolved": dec_name not in self._import_aliases},
                    )
                )
            self.edges.append(
                GraphEdgeSpec(
                    source_id=func_id,
                    target_id=ref_id,
                    relationship_type=REL_REFERENCES,
                    file_path=self.rel_path,
                    line_number=node.lineno,
                    confidence=0.9 if dec_name in self._local_symbols else 0.6,
                    resolution_status="resolved" if dec_name in self._local_symbols else "unresolved",
                )
            )

        self._scope.append((node.name, "function", func_id))
        self.generic_visit(node)
        self._scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_func(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_func(node)

    def visit_Call(self, node: ast.Call) -> None:
        caller_id = self._current_container_id()
        call_name = ast.unparse(node.func)
        target_id: str
        status: str
        conf: float

        if isinstance(node.func, ast.Name):
            fname = node.func.id
            if fname in self._local_symbols:
                target_id = self._local_symbols[fname]
                status = "resolved"
                conf = 1.0
            elif fname in self._import_aliases:
                imp_target, is_local = self._import_aliases[fname]
                target_id = f"symbol:{imp_target}" if is_local else f"external:{imp_target}"
                self.nodes.append(
                    GraphNodeSpec(
                        node_id=target_id,
                        node_type="Symbol",
                        name=fname,
                        qualified_name=imp_target,
                        file_path=None,
                        language="python" if is_local else None,
                        metadata={"external": not is_local, "imported": True},
                    )
                )
                status = "resolved" if is_local else "external"
                conf = 0.85 if is_local else 1.0
            else:
                target_id = f"unresolved:call:{fname}"
                self.nodes.append(
                    GraphNodeSpec(
                        node_id=target_id,
                        node_type="Symbol",
                        name=fname,
                        qualified_name=fname,
                        file_path=None,
                        language=None,
                        metadata={"unresolved": True},
                    )
                )
                status = "unresolved"
                conf = 0.3
        elif isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
            obj_name = node.func.value.id
            attr_name = node.func.attr
            enclosing_classes = [s[0] for s in self._scope if s[1] == "class"]
            if obj_name == "self" and enclosing_classes:
                cls_method_key = f"{enclosing_classes[-1]}.{attr_name}"
                if cls_method_key in self._local_symbols:
                    target_id = self._local_symbols[cls_method_key]
                    status = "resolved"
                    conf = 0.95
                else:
                    target_id = f"unresolved:call:{cls_method_key}"
                    self.nodes.append(
                        GraphNodeSpec(
                            node_id=target_id,
                            node_type="Symbol",
                            name=attr_name,
                            qualified_name=cls_method_key,
                            file_path=None,
                            language=None,
                            metadata={"unresolved": True},
                        )
                    )
                    status = "unresolved"
                    conf = 0.3
            elif obj_name in self._import_aliases:
                imp_target, is_local = self._import_aliases[obj_name]
                qualified_call = f"{imp_target}.{attr_name}"
                target_id = f"symbol:{qualified_call}" if is_local else f"external:{qualified_call}"
                self.nodes.append(
                    GraphNodeSpec(
                        node_id=target_id,
                        node_type="Symbol",
                        name=attr_name,
                        qualified_name=qualified_call,
                        file_path=None,
                        language="python" if is_local else None,
                        metadata={"external": not is_local, "imported": True},
                    )
                )
                status = "resolved" if is_local else "external"
                conf = 0.8 if is_local else 1.0
            else:
                target_id = f"unresolved:call:{call_name}"
                self.nodes.append(
                    GraphNodeSpec(
                        node_id=target_id,
                        node_type="Symbol",
                        name=attr_name,
                        qualified_name=call_name,
                        file_path=None,
                        language=None,
                        metadata={"unresolved": True},
                    )
                )
                status = "unresolved"
                conf = 0.25
        else:
            target_id = f"unresolved:call:{call_name}"
            self.nodes.append(
                GraphNodeSpec(
                    node_id=target_id,
                    node_type="Symbol",
                    name=call_name,
                    qualified_name=call_name,
                    file_path=None,
                    language=None,
                    metadata={"unresolved": True},
                )
            )
            status = "unresolved"
            conf = 0.2

        self.edges.append(
            GraphEdgeSpec(
                source_id=caller_id,
                target_id=target_id,
                relationship_type=REL_CALLS,
                file_path=self.rel_path,
                line_number=node.lineno,
                confidence=conf,
                resolution_status=status,
            )
        )
        self.generic_visit(node)


def _parse_python_file(
    rel_path: str,
    source: str,
    module_node_id: str,
    known_modules: dict[str, str],
) -> tuple[list[GraphNodeSpec], list[GraphEdgeSpec], list[dict[str, str]]]:
    """Parse a Python source file into graph nodes and edges."""
    if not source.strip():
        return [], [], []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [], [], [
            {"file_path": rel_path, "message": f"Python syntax error at line {exc.lineno}: {exc.msg}"}
        ]

    mod_name = _path_to_module_name(rel_path)
    visitor = _PythonGraphASTVisitor(
        rel_path=rel_path,
        module_name=mod_name,
        module_node_id=module_node_id,
        known_modules=known_modules,
    )
    visitor.visit(tree)
    return visitor.nodes, visitor.edges, []


def _parse_generic_file(
    rel_path: str,
    source: str,
    language: str | None,
    module_node_id: str,
) -> tuple[list[GraphNodeSpec], list[GraphEdgeSpec], list[dict[str, str]]]:
    """Extract basic import edges for JS/TS or record an unsupported-language warning."""
    nodes: list[GraphNodeSpec] = []
    edges: list[GraphEdgeSpec] = []
    warnings: list[dict[str, str]] = []

    if language in {"javascript", "typescript"}:
        for idx, line in enumerate(source.splitlines(), start=1):
            match = _JS_IMPORT_RE.search(line)
            if match:
                target = match.group(1) or match.group(2)
                ext_id = f"external:{target}"
                nodes.append(
                    GraphNodeSpec(
                        node_id=ext_id,
                        node_type="Module",
                        name=target,
                        qualified_name=target,
                        file_path=None,
                        language=language,
                        metadata={"external": True},
                    )
                )
                edges.append(
                    GraphEdgeSpec(
                        source_id=module_node_id,
                        target_id=ext_id,
                        relationship_type=REL_IMPORTS,
                        file_path=rel_path,
                        line_number=idx,
                        confidence=0.7,
                        resolution_status="external",
                    )
                )
        warnings.append(
            {
                "file_path": rel_path,
                "message": f"Full AST/call-graph parsing is not yet supported for {language}; extracted basic imports only.",
            }
        )
    else:
        warnings.append(
            {
                "file_path": rel_path,
                "message": f"Language '{language or 'unknown'}' is unsupported for AST graph extraction.",
            }
        )
    return nodes, edges, warnings


def extract_symbol_nodes(graph: nx.MultiDiGraph) -> list[dict[str, Any]]:
    """Return all Class, Function, Method, Import, and Symbol nodes from graph."""
    target_types = {"Class", "Function", "Method", "Import", "Symbol"}
    return [
        dict(data)
        for _nid, data in graph.nodes(data=True)
        if data.get("node_type") in target_types
    ]


def extract_import_dependencies(graph: nx.MultiDiGraph) -> list[dict[str, Any]]:
    """Return all IMPORTS edges from graph."""
    return [
        {"source_id": u, "target_id": v, **data}
        for u, v, data in graph.edges(data=True)
        if data.get("relationship_type") == REL_IMPORTS
    ]


def extract_function_calls(graph: nx.MultiDiGraph) -> list[dict[str, Any]]:
    """Return all CALLS edges from graph."""
    return [
        {"source_id": u, "target_id": v, **data}
        for u, v, data in graph.edges(data=True)
        if data.get("relationship_type") == REL_CALLS
    ]


def extract_class_inheritance(graph: nx.MultiDiGraph) -> list[dict[str, Any]]:
    """Return all INHERITS edges from graph."""
    return [
        {"source_id": u, "target_id": v, **data}
        for u, v, data in graph.edges(data=True)
        if data.get("relationship_type") == REL_INHERITS
    ]


def detect_circular_dependencies(graph: nx.MultiDiGraph) -> list[dict[str, Any]]:
    """Detect non-trivial circular import cycles (strongly connected components of size > 1)."""
    import_subgraph = nx.DiGraph()
    for u, v, data in graph.edges(data=True):
        if data.get("relationship_type") == REL_IMPORTS and u != v:
            import_subgraph.add_edge(u, v)

    cycles: list[dict[str, Any]] = []
    for scc in nx.strongly_connected_components(import_subgraph):
        if len(scc) > 1:
            sorted_ids = sorted(scc)
            nodes_info = [
                {
                    "node_id": nid,
                    "name": graph.nodes[nid].get("name", nid),
                    "file_path": graph.nodes[nid].get("file_path"),
                }
                for nid in sorted_ids
            ]
            cycles.append(
                {
                    "cycle_length": len(sorted_ids),
                    "node_ids": sorted_ids,
                    "nodes": nodes_info,
                }
            )
    return cycles


def get_node_details(graph: nx.MultiDiGraph, node_id: str) -> dict[str, Any] | None:
    """Return node attributes if node_id exists in graph."""
    if node_id not in graph:
        return None
    return dict(graph.nodes[node_id])


def _matching_neighbors(
    graph: nx.MultiDiGraph,
    node_id: str,
    direction: str,
    relationship_types: set[str] | None = None,
) -> list[str]:
    """Return sorted unique neighbor IDs filtered by direction and relationship type."""
    neighbors: set[str] = set()
    if direction == "out":
        for _u, v, data in graph.out_edges(node_id, data=True):
            if relationship_types is None or data.get("relationship_type") in relationship_types:
                neighbors.add(v)
    else:
        for u, _v, data in graph.in_edges(node_id, data=True):
            if relationship_types is None or data.get("relationship_type") in relationship_types:
                neighbors.add(u)
    return sorted(neighbors)


def get_direct_dependencies(
    graph: nx.MultiDiGraph,
    node_id: str,
    relationship_types: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return direct outgoing dependencies of node_id."""
    if node_id not in graph:
        return []
    ids = _matching_neighbors(graph, node_id, "out", relationship_types)
    return [dict(graph.nodes[nid]) for nid in ids]


def get_direct_dependents(
    graph: nx.MultiDiGraph,
    node_id: str,
    relationship_types: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return direct incoming dependents of node_id."""
    if node_id not in graph:
        return []
    ids = _matching_neighbors(graph, node_id, "in", relationship_types)
    return [dict(graph.nodes[nid]) for nid in ids]


def _bfs_traverse(
    graph: nx.MultiDiGraph,
    start_id: str,
    direction: str,
    max_depth: int,
    relationship_types: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Bounded BFS traversal preventing infinite loops and duplicate results."""
    if start_id not in graph or max_depth < 1:
        return []

    visited: set[str] = {start_id}
    queue: deque[tuple[str, int]] = deque([(start_id, 0)])
    results: list[dict[str, Any]] = []

    while queue:
        current_id, depth = queue.popleft()
        if depth >= max_depth:
            continue
        for nxt in _matching_neighbors(graph, current_id, direction, relationship_types):
            if nxt in visited:
                continue
            visited.add(nxt)
            node_data = dict(graph.nodes[nxt])
            node_data["depth"] = depth + 1
            results.append(node_data)
            queue.append((nxt, depth + 1))

    return results


def get_transitive_dependencies(
    graph: nx.MultiDiGraph,
    node_id: str,
    max_depth: int = 5,
    relationship_types: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return transitive outgoing dependencies up to max_depth."""
    return _bfs_traverse(graph, node_id, "out", max_depth, relationship_types)


def get_transitive_dependents(
    graph: nx.MultiDiGraph,
    node_id: str,
    max_depth: int = 5,
    relationship_types: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return transitive incoming dependents up to max_depth."""
    return _bfs_traverse(graph, node_id, "in", max_depth, relationship_types)


def get_shortest_dependency_path(
    graph: nx.MultiDiGraph,
    source_id: str,
    target_id: str,
    relationship_types: set[str] | None = None,
) -> list[str] | None:
    """Return shortest directed path from source_id to target_id, or None."""
    if source_id not in graph or target_id not in graph:
        return None
    sub = nx.DiGraph()
    for u, v, data in graph.edges(data=True):
        if relationship_types is None or data.get("relationship_type") in relationship_types:
            sub.add_edge(u, v)
    try:
        return nx.shortest_path(sub, source=source_id, target=target_id)
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return None


def validate_graph(graph: nx.MultiDiGraph) -> list[str]:
    """Validate structural integrity of the constructed graph."""
    issues: list[str] = []
    for nid, data in graph.nodes(data=True):
        if not data.get("node_type"):
            issues.append(f"Node '{nid}' is missing node_type.")
    for u, v, data in graph.edges(data=True):
        if u not in graph or v not in graph:
            issues.append(f"Edge ({u} -> {v}) references missing node.")
        if not data.get("relationship_type"):
            issues.append(f"Edge ({u} -> {v}) is missing relationship_type.")
    return issues


def calculate_graph_statistics(
    graph: nx.MultiDiGraph,
    cycles: list[dict[str, Any]],
) -> dict[str, Any]:
    """Calculate directed graph metrics and symbol counts."""
    nodes_by_type: dict[str, int] = {}
    external_deps = 0
    for _nid, data in graph.nodes(data=True):
        ntype = data.get("node_type", "Unknown")
        nodes_by_type[ntype] = nodes_by_type.get(ntype, 0) + 1
        if data.get("metadata", {}).get("external"):
            external_deps += 1

    edges_by_rel: dict[str, int] = {}
    unresolved_rels = 0
    for _u, _v, data in graph.edges(data=True):
        rel = data.get("relationship_type", "UNKNOWN")
        edges_by_rel[rel] = edges_by_rel.get(rel, 0) + 1
        if data.get("resolution_status") == "unresolved":
            unresolved_rels += 1

    total_nodes = graph.number_of_nodes()
    total_edges = graph.number_of_edges()
    simple_dir = nx.DiGraph(graph)
    density = float(nx.density(simple_dir)) if total_nodes > 1 else 0.0
    components = nx.number_weakly_connected_components(graph) if total_nodes > 0 else 0

    return {
        "total_nodes": total_nodes,
        "total_edges": total_edges,
        "nodes_by_type": nodes_by_type,
        "edges_by_relationship": edges_by_rel,
        "files_analyzed": nodes_by_type.get("File", 0),
        "functions": nodes_by_type.get("Function", 0) + nodes_by_type.get("Method", 0),
        "classes": nodes_by_type.get("Class", 0),
        "modules": nodes_by_type.get("Module", 0),
        "external_dependencies": external_deps,
        "unresolved_relationships": unresolved_rels,
        "circular_dependency_count": len(cycles),
        "graph_density": round(density, 6),
        "connected_components": components,
    }


def serialize_graph(
    graph: nx.MultiDiGraph,
    warnings: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Serialize NetworkX MultiDiGraph into JSON-compatible node and edge lists."""
    nodes = [dict(data) for _nid, data in graph.nodes(data=True)]
    edges = [
        {"source_id": u, "target_id": v, **data}
        for u, v, data in graph.edges(data=True)
    ]
    cycles = detect_circular_dependencies(graph)
    statistics = calculate_graph_statistics(graph, cycles)
    return {
        "nodes": nodes,
        "edges": edges,
        "cycles": cycles,
        "statistics": statistics,
        "warnings": warnings or [],
    }


def build_repository_graph(
    files_snapshot: dict[str, str],
    repository_name: str = "repository",
) -> BuiltRepositoryGraph:
    """Build a complete NetworkX dependency graph from a repository file snapshot."""
    graph = nx.MultiDiGraph()
    warnings: list[dict[str, str]] = []

    repo_node, file_nodes, file_edges = extract_file_nodes(files_snapshot, repository_name)
    _add_node(graph, repo_node)
    for fnode in file_nodes.values():
        _add_node(graph, fnode)

    module_nodes, known_modules, mod_edges = extract_module_nodes(files_snapshot)
    for mnode in module_nodes.values():
        _add_node(graph, mnode)

    pending_edges: list[GraphEdgeSpec] = [*file_edges, *mod_edges]
    deferred_edges: list[GraphEdgeSpec] = []

    # Pass 1: parse all files and register all nodes first so cross-module edges resolve cleanly
    for rel_path in sorted(files_snapshot.keys()):
        source = files_snapshot[rel_path]
        lang = _detect_language(Path(rel_path))
        mod_node_id = module_nodes[rel_path].node_id

        if lang == "python":
            nodes, edges, file_warns = _parse_python_file(
                rel_path=rel_path,
                source=source,
                module_node_id=mod_node_id,
                known_modules=known_modules,
            )
        else:
            nodes, edges, file_warns = _parse_generic_file(
                rel_path=rel_path,
                source=source,
                language=lang,
                module_node_id=mod_node_id,
            )

        for node in nodes:
            _add_node(graph, node)
        deferred_edges.extend(edges)
        warnings.extend(file_warns)

    add_graph_relationships(graph, pending_edges)
    add_graph_relationships(graph, deferred_edges)

    cycles = detect_circular_dependencies(graph)
    statistics = calculate_graph_statistics(graph, cycles)
    return BuiltRepositoryGraph(
        graph=graph,
        warnings=warnings,
        cycles=cycles,
        statistics=statistics,
    )
