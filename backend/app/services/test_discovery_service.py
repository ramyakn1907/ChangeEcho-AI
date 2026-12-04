"""Safe, static repository test discovery service (never executes repository code)."""

from __future__ import annotations

import ast
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from app.schemas.test_discovery import (
    DiscoveredTest,
    DiscoveryMethod,
    TestFrameworkInfo,
    TestSourceReference,
)

IGNORED_DIRS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        "dist",
        "build",
        ".tox",
        ".mypy_cache",
        ".ruff_cache",
        "coverage",
        ".next",
    }
)
TEST_DIR_PARTS = frozenset({"tests", "test", "testing"})
_JS_TS_TEST_RE = re.compile(r".+\.(?:test|spec)\.(?:js|jsx|ts|tsx|mjs|cjs)$", re.IGNORECASE)
_JS_IMPORT_RE = re.compile(r"""(?:import\s+.*?\s+from\s+['"]([^'"]+)['"]|require\(\s*['"]([^'"]+)['"]\s*\))""")
_JS_TEST_CALL_RE = re.compile(r"""\b(?:it|test)\s*\(\s*['"`]([^'"`]+)['"`]""")
_OTHER_TEST_EXTS = {
    ".java": "java",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".cs": "csharp",
    ".php": "php",
}
_OTHER_TEST_NAME_RE = re.compile(r"(?:^test_.*|.*(?:_test|_spec|Test|Spec))\.[a-zA-Z0-9]+$")


@dataclass
class DiscoveryScanResult:
    """Result of scanning a repository workspace for existing tests."""

    discovered_tests: list[DiscoveredTest] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    ignored_files_count: int = 0


def _is_test_dir(rel_path: Path) -> bool:
    return any(part.lower() in TEST_DIR_PARTS for part in rel_path.parts[:-1])


def _infer_test_type(rel_path: Path) -> str:
    lower_parts = [p.lower() for p in rel_path.parts]
    if any(p in {"e2e", "playwright"} for p in lower_parts):
        return "E2E"
    if "integration" in lower_parts:
        return "INTEGRATION"
    if "unit" in lower_parts:
        return "UNIT"
    return "UNIT"


def _is_binary_bytes(sample: bytes) -> bool:
    return b"\x00" in sample


def _extract_python_imports_and_symbols(tree: ast.Module) -> tuple[list[TestSourceReference], list[str]]:
    refs: list[TestSourceReference] = []
    referenced_names: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                refs.append(
                    TestSourceReference(
                        imported_module=alias.name,
                        reference_type="import",
                    )
                )
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                refs.append(
                    TestSourceReference(
                        imported_module=mod or None,
                        source_symbol=alias.name if alias.name != "*" else None,
                        reference_type="from_import",
                    )
                )
                if alias.name != "*" and alias.name not in referenced_names:
                    referenced_names.append(alias.name)
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id not in referenced_names:
                referenced_names.append(node.func.id)
            elif isinstance(node.func, ast.Attribute) and node.func.attr not in referenced_names:
                referenced_names.append(node.func.attr)

    return refs, referenced_names


def _is_pytest_fixture(fn_node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for dec in fn_node.decorator_list:
        if isinstance(dec, ast.Name) and dec.id == "fixture":
            return True
        if isinstance(dec, ast.Attribute) and dec.attr == "fixture":
            return True
        if isinstance(dec, ast.Call):
            if isinstance(dec.func, ast.Name) and dec.func.id == "fixture":
                return True
            if isinstance(dec.func, ast.Attribute) and dec.func.attr == "fixture":
                return True
    return False


def _is_unittest_class(cls_node: ast.ClassDef) -> bool:
    for base in cls_node.bases:
        if isinstance(base, ast.Name) and base.id == "TestCase":
            return True
        if isinstance(base, ast.Attribute) and base.attr == "TestCase":
            return True
    return False


def _discover_python_file(
    *,
    rel_posix: str,
    rel_path: Path,
    source: str,
) -> tuple[list[DiscoveredTest], list[str]]:
    warnings: list[str] = []
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        warnings.append(f"AST parse failed for '{rel_posix}': {exc.msg} (line {exc.lineno}).")
        return [], warnings

    refs, _ = _extract_python_imports_and_symbols(tree)
    fixtures: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _is_pytest_fixture(node):
            fixtures.append(node.name)

    has_unittest_import = any(
        (r.imported_module or "").startswith("unittest") for r in refs
    )
    has_pytest_import = any(
        (r.imported_module or "").startswith("pytest") for r in refs
    ) or bool(fixtures)

    discovered: list[DiscoveredTest] = []
    test_type = _infer_test_type(rel_path)

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test_") and not _is_pytest_fixture(node):
                fw = "pytest" if (has_pytest_import or not has_unittest_import) else "unittest"
                discovered.append(
                    DiscoveredTest(
                        test_identifier=f"{rel_posix}::{node.name}",
                        test_file_path=rel_posix,
                        function_or_class_name=node.name,
                        framework=fw,
                        language="python",
                        test_type=test_type,
                        discovery_method=DiscoveryMethod.AST_DISCOVERY,
                        evidence_references=[f"ast:{rel_posix}:{node.name}"],
                        confidence=90.0,
                        framework_info=TestFrameworkInfo(
                            framework=fw,
                            language="python",
                            ast_verified=True,
                            fixtures_used=fixtures,
                        ),
                        source_references=refs,
                    )
                )
        elif isinstance(node, ast.ClassDef):
            is_ut = _is_unittest_class(node)
            if node.name.startswith("Test") or is_ut:
                fw = "unittest" if (is_ut or has_unittest_import) else "pytest"
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test_"):
                        discovered.append(
                            DiscoveredTest(
                                test_identifier=f"{rel_posix}::{node.name}::{item.name}",
                                test_file_path=rel_posix,
                                function_or_class_name=f"{node.name}.{item.name}",
                                framework=fw,
                                language="python",
                                test_type=test_type,
                                discovery_method=DiscoveryMethod.AST_DISCOVERY,
                                evidence_references=[f"ast:{rel_posix}:{node.name}.{item.name}"],
                                confidence=90.0,
                                framework_info=TestFrameworkInfo(
                                    framework=fw,
                                    language="python",
                                    ast_verified=True,
                                    fixtures_used=fixtures,
                                ),
                                source_references=refs,
                            )
                        )

    return discovered, warnings


def _discover_js_ts_file(
    *,
    rel_posix: str,
    rel_path: Path,
    source: str,
) -> list[DiscoveredTest]:
    lang = "typescript" if rel_path.suffix.lower() in {".ts", ".tsx"} else "javascript"
    lower = source.lower()
    if "@playwright/test" in lower or "playwright" in lower:
        fw = "playwright"
        test_type = "E2E"
    elif "vitest" in lower:
        fw = "vitest"
        test_type = _infer_test_type(rel_path)
    else:
        fw = "jest"
        test_type = _infer_test_type(rel_path)

    refs: list[TestSourceReference] = []
    for m in _JS_IMPORT_RE.finditer(source):
        mod = m.group(1) or m.group(2)
        if mod:
            refs.append(TestSourceReference(imported_module=mod, reference_type="import"))

    test_names = [m.group(1) for m in _JS_TEST_CALL_RE.finditer(source)]
    if not test_names:
        test_names = [rel_path.stem]

    return [
        DiscoveredTest(
            test_identifier=f"{rel_posix}::{tname}",
            test_file_path=rel_posix,
            function_or_class_name=tname,
            framework=fw,
            language=lang,
            test_type=test_type,
            discovery_method=DiscoveryMethod.FRAMEWORK_PATTERN,
            evidence_references=[f"pattern:{rel_posix}"],
            confidence=70.0,
            framework_info=TestFrameworkInfo(
                framework=fw,
                language=lang,
                ast_verified=False,
            ),
            source_references=refs,
        )
        for tname in test_names
    ]


def discover_repository_tests(
    workspace_path: str | Path,
    *,
    max_file_size_bytes: int = 1_048_576,
    max_discovered_tests: int = 500,
) -> DiscoveryScanResult:
    """Safely scan an ingested repository workspace for existing tests without executing code."""
    result = DiscoveryScanResult()
    root = Path(workspace_path)
    if not root.exists() or not root.is_dir():
        result.warnings.append(f"Repository workspace path '{workspace_path}' does not exist or is not a directory.")
        return result

    if root.is_symlink():
        result.warnings.append("Repository workspace root is a symbolic link and was rejected.")
        return result

    root_resolved = root.resolve()

    for dirpath, dirnames, filenames in os.walk(root_resolved, followlinks=False):
        # Prune ignored and symlinked directories in-place
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d in IGNORED_DIRS:
                continue
            cand = Path(dirpath) / d
            if cand.is_symlink():
                result.warnings.append(f"Skipped symlink directory '{d}'.")
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if len(result.discovered_tests) >= max_discovered_tests:
                result.warnings.append(f"Reached max_discovered_tests={max_discovered_tests} limit.")
                return result

            fpath = Path(dirpath) / fname
            if fpath.is_symlink():
                result.warnings.append(f"Skipped symbolic link '{fname}'.")
                result.ignored_files_count += 1
                continue

            resolved = fpath.resolve()
            if not resolved.is_relative_to(root_resolved):
                result.warnings.append(f"Skipped path outside workspace boundary: '{fname}'.")
                result.ignored_files_count += 1
                continue

            try:
                size = resolved.stat().st_size
            except OSError:
                result.ignored_files_count += 1
                continue

            if size > max_file_size_bytes:
                result.warnings.append(f"Skipped oversized file '{fname}' ({size} bytes).")
                result.ignored_files_count += 1
                continue

            rel_path = resolved.relative_to(root_resolved)
            rel_posix = rel_path.as_posix()

            # Check Python test files
            if resolved.suffix.lower() == ".py" and (
                fname.startswith("test_") or fname.endswith("_test.py") or _is_test_dir(rel_path)
            ):
                raw = resolved.read_bytes()
                if _is_binary_bytes(raw[:1024]):
                    result.ignored_files_count += 1
                    continue
                text = raw.decode("utf-8", errors="replace")
                py_tests, py_warns = _discover_python_file(
                    rel_posix=rel_posix, rel_path=rel_path, source=text
                )
                result.discovered_tests.extend(py_tests)
                result.warnings.extend(py_warns)
                continue

            # Check JS/TS test files
            if _JS_TS_TEST_RE.match(fname):
                raw = resolved.read_bytes()
                if _is_binary_bytes(raw[:1024]):
                    result.ignored_files_count += 1
                    continue
                text = raw.decode("utf-8", errors="replace")
                result.discovered_tests.extend(
                    _discover_js_ts_file(rel_posix=rel_posix, rel_path=rel_path, source=text)
                )
                continue

            # Conservative pattern-based discovery for other languages
            ext = resolved.suffix.lower()
            if ext in _OTHER_TEST_EXTS and (_OTHER_TEST_NAME_RE.match(fname) or _is_test_dir(rel_path)):
                lang = _OTHER_TEST_EXTS[ext]
                result.discovered_tests.append(
                    DiscoveredTest(
                        test_identifier=f"{rel_posix}::{rel_path.stem}",
                        test_file_path=rel_posix,
                        function_or_class_name=rel_path.stem,
                        framework="pattern_only",
                        language=lang,
                        test_type=_infer_test_type(rel_path),
                        discovery_method=DiscoveryMethod.FRAMEWORK_PATTERN,
                        evidence_references=[f"pattern:{rel_posix}"],
                        confidence=45.0,
                        framework_info=TestFrameworkInfo(
                            framework="pattern_only",
                            language=lang,
                            ast_verified=False,
                        ),
                    )
                )

    return result
