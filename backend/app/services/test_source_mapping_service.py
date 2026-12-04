"""Source-to-test mapping service linking discovered tests to files, symbols, and graph nodes."""

from __future__ import annotations

from pathlib import Path

from app.agents.context import AnalysisContext
from app.schemas.test_discovery import (
    DiscoveredTest,
    MappingRelationship,
    TestCoverageMapping,
)


def _file_module_candidates(file_path: str) -> set[str]:
    p = Path(file_path)
    no_ext = p.with_suffix("").as_posix()
    dotted = no_ext.replace("/", ".")
    parts = dotted.split(".")
    candidates = {dotted, p.stem.lower()}
    if len(parts) > 1:
        candidates.add(".".join(parts[1:]).lower())
    return {c.lower() for c in candidates if c}


def _normalize_test_stem(test_file_path: str) -> str:
    stem = Path(test_file_path).stem.lower()
    for prefix in ("test_",):
        if stem.startswith(prefix):
            stem = stem[len(prefix) :]
    for suffix in ("_test", ".test", ".spec", "_spec", "test", "spec"):
        if stem.endswith(suffix) and len(stem) > len(suffix):
            stem = stem[: -len(suffix)]
    return stem.strip("_.")


def map_tests_to_sources(
    discovered_tests: list[DiscoveredTest],
    context: AnalysisContext,
) -> tuple[list[DiscoveredTest], list[TestCoverageMapping]]:
    """Map discovered tests to changed/graph source files and symbols without fabrication."""
    known_files: dict[str, set[str]] = {}
    for cf in context.changed_files:
        fp = str(cf.get("file_path") or "")
        if fp:
            known_files[fp] = _file_module_candidates(fp)

    for node in context.execution_metadata.get("graph_nodes") or []:
        fp = str(node.get("file_path") or "")
        if fp and fp not in known_files:
            known_files[fp] = _file_module_candidates(fp)

    symbols_by_name: dict[str, list[str]] = {}
    for cs in context.changed_symbols:
        sym = str(cs.get("symbol_name") or "")
        fp = str(cs.get("file_path") or "")
        if sym:
            symbols_by_name.setdefault(sym.lower(), [])
            if fp and fp not in symbols_by_name[sym.lower()]:
                symbols_by_name[sym.lower()].append(fp)

    graph_edges = list(context.execution_metadata.get("graph_edges") or [])
    graph_nodes_by_id = {
        str(n.get("node_id") or n.get("id") or ""): str(n.get("file_path") or "")
        for n in (context.execution_metadata.get("graph_nodes") or [])
    }

    mappings: list[TestCoverageMapping] = []
    updated_tests: list[DiscoveredTest] = []
    map_idx = 0

    for test in discovered_tests:
        matched_for_test: list[TestCoverageMapping] = []
        rel_files: list[str] = []
        rel_symbols: list[str] = []
        ev_refs = list(test.evidence_references)

        # 1. Direct import & symbol reference matching
        for ref in test.source_references:
            imp_mod = (ref.imported_module or "").strip().lower().lstrip("./")
            sym = (ref.source_symbol or "").strip()

            if imp_mod:
                imp_norm = imp_mod.replace("/", ".")
                for fp, cands in known_files.items():
                    if imp_norm in cands or any(imp_norm.endswith(f".{c}") for c in cands):
                        map_idx += 1
                        ev_ref = f"import:{test.test_file_path}->{fp}"
                        if ev_ref not in ev_refs:
                            ev_refs.append(ev_ref)
                        if fp not in rel_files:
                            rel_files.append(fp)
                        if sym and sym not in rel_symbols:
                            rel_symbols.append(sym)
                        matched_for_test.append(
                            TestCoverageMapping(
                                mapping_id=f"map_{map_idx}",
                                test_identifier=test.test_identifier,
                                test_file_path=test.test_file_path,
                                source_file=fp,
                                source_symbol=sym or None,
                                mapping_method=MappingRelationship.DIRECT_IMPORT,
                                confidence_score=90.0,
                                evidence_references=[ev_ref],
                            )
                        )

            if sym and sym.lower() in symbols_by_name:
                for fp in symbols_by_name[sym.lower()]:
                    if any(
                        m.source_file == fp and m.source_symbol == sym
                        for m in matched_for_test
                    ):
                        continue
                    map_idx += 1
                    ev_ref = f"symbol:{fp}:{sym}"
                    if ev_ref not in ev_refs:
                        ev_refs.append(ev_ref)
                    if fp not in rel_files:
                        rel_files.append(fp)
                    if sym not in rel_symbols:
                        rel_symbols.append(sym)
                    matched_for_test.append(
                        TestCoverageMapping(
                            mapping_id=f"map_{map_idx}",
                            test_identifier=test.test_identifier,
                            test_file_path=test.test_file_path,
                            source_file=fp,
                            source_symbol=sym,
                            mapping_method=MappingRelationship.SYMBOL_REFERENCE,
                            confidence_score=85.0,
                            evidence_references=[ev_ref],
                        )
                    )

        # 2. Dependency graph relationship matching
        if not matched_for_test and graph_edges:
            for edge in graph_edges:
                src_fp = graph_nodes_by_id.get(str(edge.get("source") or ""), "")
                tgt_fp = graph_nodes_by_id.get(str(edge.get("target") or ""), "")
                if src_fp == test.test_file_path and tgt_fp in known_files:
                    map_idx += 1
                    ev_ref = f"graph:{src_fp}->{tgt_fp}"
                    if ev_ref not in ev_refs:
                        ev_refs.append(ev_ref)
                    if tgt_fp not in rel_files:
                        rel_files.append(tgt_fp)
                    matched_for_test.append(
                        TestCoverageMapping(
                            mapping_id=f"map_{map_idx}",
                            test_identifier=test.test_identifier,
                            test_file_path=test.test_file_path,
                            source_file=tgt_fp,
                            source_symbol=None,
                            mapping_method=MappingRelationship.GRAPH_RELATIONSHIP,
                            confidence_score=70.0,
                            evidence_references=[ev_ref],
                        )
                    )

        # 3. Conservative naming convention fallback
        if not matched_for_test:
            t_stem = _normalize_test_stem(test.test_file_path)
            if t_stem:
                for fp in known_files:
                    if Path(fp).stem.lower() == t_stem:
                        map_idx += 1
                        ev_ref = f"naming:{test.test_file_path}~{fp}"
                        if ev_ref not in ev_refs:
                            ev_refs.append(ev_ref)
                        if fp not in rel_files:
                            rel_files.append(fp)
                        matched_for_test.append(
                            TestCoverageMapping(
                                mapping_id=f"map_{map_idx}",
                                test_identifier=test.test_identifier,
                                test_file_path=test.test_file_path,
                                source_file=fp,
                                source_symbol=None,
                                mapping_method=MappingRelationship.NAMING_CONVENTION,
                                confidence_score=45.0,
                                evidence_references=[ev_ref],
                            )
                        )

        # 4. Retain unmapped tests as UNKNOWN (never fabricate)
        if not matched_for_test:
            map_idx += 1
            matched_for_test.append(
                TestCoverageMapping(
                    mapping_id=f"map_{map_idx}",
                    test_identifier=test.test_identifier,
                    test_file_path=test.test_file_path,
                    source_file=None,
                    source_symbol=None,
                    mapping_method=MappingRelationship.UNKNOWN,
                    confidence_score=0.0,
                    evidence_references=list(test.evidence_references),
                )
            )

        mappings.extend(matched_for_test)
        updated_tests.append(
            test.model_copy(
                update={
                    "related_source_files": rel_files,
                    "related_source_symbols": rel_symbols,
                    "evidence_references": ev_refs,
                }
            )
        )

    return updated_tests, mappings
