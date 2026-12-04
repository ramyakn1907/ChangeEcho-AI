"""Pydantic v2 schemas for Advanced Test Discovery & Coverage Gap Detection."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class DiscoveryMethod(str, enum.Enum):
    """How an existing test was discovered."""

    AST_DISCOVERY = "AST_DISCOVERY"
    FRAMEWORK_PATTERN = "FRAMEWORK_PATTERN"
    IMPORT_RELATIONSHIP = "IMPORT_RELATIONSHIP"
    GRAPH_RELATIONSHIP = "GRAPH_RELATIONSHIP"
    MANUAL_METADATA = "MANUAL_METADATA"


class MappingRelationship(str, enum.Enum):
    """How a discovered test maps to a source file or symbol."""

    DIRECT_IMPORT = "DIRECT_IMPORT"
    SYMBOL_REFERENCE = "SYMBOL_REFERENCE"
    GRAPH_RELATIONSHIP = "GRAPH_RELATIONSHIP"
    NAMING_CONVENTION = "NAMING_CONVENTION"
    UNKNOWN = "UNKNOWN"


class CoverageGapCategory(str, enum.Enum):
    """Categories of missing or insufficient test coverage."""

    NO_TEST_FOUND = "NO_TEST_FOUND"
    SYMBOL_NOT_COVERED = "SYMBOL_NOT_COVERED"
    HIGH_RISK_UNTESTED = "HIGH_RISK_UNTESTED"
    INDIRECT_TEST_COVERAGE = "INDIRECT_TEST_COVERAGE"
    EXECUTION_NOT_VERIFIED = "EXECUTION_NOT_VERIFIED"
    LOW_MEASURED_COVERAGE = "LOW_MEASURED_COVERAGE"
    COVERAGE_UNKNOWN = "COVERAGE_UNKNOWN"


class ExecutionHistoryStatus(str, enum.Enum):
    """Observed execution verification state for a discovered test."""

    NEVER_EXECUTED = "never_executed"
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    UNKNOWN = "unknown"


class TestSourceReference(BaseModel):
    """Source file/symbol reference discovered inside a test file."""

    source_file: Optional[str] = None
    source_symbol: Optional[str] = None
    imported_module: Optional[str] = None
    reference_type: str = "import"


class TestFrameworkInfo(BaseModel):
    """Detected test framework and verification level."""

    framework: str  # pytest | unittest | jest | vitest | playwright | pattern_only | unknown
    language: str
    ast_verified: bool = False
    fixtures_used: list[str] = Field(default_factory=list)


class DiscoveredTest(BaseModel):
    """Single existing test discovered inside an ingested repository."""

    test_identifier: str
    test_file_path: str
    function_or_class_name: str
    framework: str
    language: str
    test_type: str = "UNIT"  # UNIT | INTEGRATION | E2E | UNKNOWN
    related_source_files: list[str] = Field(default_factory=list)
    related_source_symbols: list[str] = Field(default_factory=list)
    discovery_method: DiscoveryMethod
    evidence_references: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=100.0)
    previously_executed: bool = False
    execution_status: ExecutionHistoryStatus = ExecutionHistoryStatus.NEVER_EXECUTED
    framework_info: Optional[TestFrameworkInfo] = None
    source_references: list[TestSourceReference] = Field(default_factory=list)


class TestCoverageMapping(BaseModel):
    """Traceable mapping between a discovered test and a source component."""

    mapping_id: str
    test_identifier: str
    test_file_path: str
    source_file: Optional[str] = None
    source_symbol: Optional[str] = None
    mapping_method: MappingRelationship
    confidence_score: float = Field(default=0.0, ge=0.0, le=100.0)
    evidence_references: list[str] = Field(default_factory=list)


class TestCoverageGap(BaseModel):
    """Identified missing or weak test coverage for a changed or impacted component."""

    gap_id: str
    category: CoverageGapCategory
    priority: str  # CRITICAL | HIGH | MEDIUM | LOW
    component_file: str
    component_symbol: Optional[str] = None
    description: str
    recommended_test_type: str = "UNIT"
    related_discovered_tests: list[str] = Field(default_factory=list)
    related_impact_finding_ids: list[int] = Field(default_factory=list)
    risk_level: Optional[str] = None
    measured_coverage_available: bool = False
    measured_coverage_percent: Optional[float] = None
    evidence_references: list[str] = Field(default_factory=list)
    human_review_required: bool = True


class TestDiscoveryInput(BaseModel):
    """Validated task input for TestDiscoveryAgent."""

    analysis_id: int = Field(..., ge=1)
    workspace_path: Optional[str] = None
    measured_coverage_threshold: float = Field(default=80.0, ge=0.0, le=100.0)
    max_discovered_tests: int = Field(default=500, ge=1, le=5000)


class TestDiscoverySummary(BaseModel):
    """Frontend-ready summary of test discovery, mapping, execution history, and coverage gaps."""

    total_discovered_tests: int = 0
    tests_by_framework: dict[str, int] = Field(default_factory=dict)
    tests_by_language: dict[str, int] = Field(default_factory=dict)
    tests_by_discovery_method: dict[str, int] = Field(default_factory=dict)
    direct_mappings_count: int = 0
    indirect_mappings_count: int = 0
    unmapped_tests_count: int = 0
    changed_components_with_tests: list[str] = Field(default_factory=list)
    changed_components_without_tests: list[str] = Field(default_factory=list)
    high_risk_components_without_tests: list[str] = Field(default_factory=list)
    execution_verification_counts: dict[str, int] = Field(default_factory=dict)
    measured_coverage_available: bool = False
    coverage_status_note: str = (
        "No measured coverage report was ingested; coverage is UNKNOWN and not reported as 0%."
    )
    coverage_gap_breakdown: dict[str, int] = Field(default_factory=dict)


class TestDiscoveryOutput(BaseModel):
    """Complete structured output produced by TestDiscoveryAgent."""

    executive_summary: str
    discovery_mode: str = "deterministic_fallback"  # ai_assisted | deterministic_fallback
    summary: TestDiscoverySummary = Field(default_factory=TestDiscoverySummary)
    discovered_tests: list[DiscoveredTest] = Field(default_factory=list)
    mappings: list[TestCoverageMapping] = Field(default_factory=list)
    coverage_gaps: list[TestCoverageGap] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    confidence_score: float = Field(default=0.0, ge=0.0, le=100.0)
    human_review_required: bool = True
    limitations: list[str] = Field(default_factory=list)


class TestDiscoveryResponse(BaseModel):
    """API response for persisted test discovery and coverage gap analysis."""

    report_id: int
    analysis_id: int
    repository_id: int
    discovery_mode: str
    human_review_required: bool
    summary: TestDiscoverySummary
    created_at: datetime
    output: TestDiscoveryOutput
