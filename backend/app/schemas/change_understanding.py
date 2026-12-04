"""Pydantic v2 schemas for the Change Understanding Agent."""

from __future__ import annotations

import enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class AnalysisDepth(str, enum.Enum):
    """Supported analysis depth levels."""

    BASIC = "basic"
    STANDARD = "standard"
    DEEP = "deep"


class ChangeClassification(str, enum.Enum):
    """High-level classification of repository changes."""

    FEATURE_ADDITION = "FEATURE_ADDITION"
    BUG_FIX = "BUG_FIX"
    REFACTORING = "REFACTORING"
    API_CHANGE = "API_CHANGE"
    PERFORMANCE_CHANGE = "PERFORMANCE_CHANGE"
    SECURITY_CHANGE = "SECURITY_CHANGE"
    CONFIGURATION_CHANGE = "CONFIGURATION_CHANGE"
    DEPENDENCY_CHANGE = "DEPENDENCY_CHANGE"
    MIXED = "MIXED"
    UNKNOWN = "UNKNOWN"


class ChangeUnderstandingInput(BaseModel):
    """Validated task input parameters for ChangeUnderstandingAgent."""

    analysis_id: int = Field(..., ge=1)
    file_filters: list[str] = Field(default_factory=list)
    symbol_filters: list[str] = Field(default_factory=list)
    analysis_depth: AnalysisDepth = AnalysisDepth.STANDARD
    include_evidence: bool = True
    include_dependency_context: bool = True

    @field_validator("file_filters")
    @classmethod
    def validate_file_filters(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in values:
            norm = item.strip().replace("\\", "/")
            if not norm:
                continue
            if norm.startswith("/") or ".." in norm.split("/") or (len(norm) >= 2 and norm[1] == ":"):
                raise ValueError(f"Unsafe file filter path rejected: '{item}'.")
            cleaned.append(norm)
        return cleaned


class EvidenceReference(BaseModel):
    """Traceable reference to an existing analysis artifact."""

    reference_id: str
    source_type: str  # changed_file | changed_symbol | evidence_record | graph_node
    file_path: Optional[str] = None
    line_range: Optional[str] = None
    description: str = ""


class FileChangeExplanation(BaseModel):
    """Structured explanation for a single changed file."""

    file_path: str
    change_type: str
    language: Optional[str] = None
    added_lines: int = 0
    deleted_lines: int = 0
    modified_symbol_count: int = 0
    summary: str


class SymbolChangeExplanation(BaseModel):
    """Structured explanation for a single changed symbol."""

    symbol_name: str
    qualified_name: str
    symbol_type: str
    change_type: str
    file_path: Optional[str] = None
    previous_signature: Optional[str] = None
    new_signature: Optional[str] = None
    line_range: Optional[str] = None
    behavioral_implication: str
    verification_status: str = "confirmed_code_change"


class StructuralChange(BaseModel):
    """Detected structural change (functions, classes, signatures, imports, inheritance)."""

    category: str  # added_symbol | removed_symbol | signature_change | import_change | inheritance_or_call
    description: str
    file_path: Optional[str] = None
    symbol_name: Optional[str] = None
    evidence_references: list[str] = Field(default_factory=list)


class BehavioralImplication(BaseModel):
    """Potential functional or behavioral implication grounded in evidence."""

    area: str  # api_contract | business_logic | validation | exception_handling | data_flow | dependency
    description: str
    verification_status: str  # potential_implication | unverified_behavior
    evidence_references: list[str] = Field(default_factory=list)


class ChangeConclusion(BaseModel):
    """Evidence-grounded conclusion produced by the Change Understanding Agent."""

    conclusion_text: str
    category: str
    confidence_score: float = Field(ge=0.0, le=100.0)
    evidence_references: list[str] = Field(default_factory=list)
    reasoning_summary: str
    verification_status: str  # confirmed | potential | insufficient_evidence


class ChangeUnderstandingOutput(BaseModel):
    """Complete structured output produced by ChangeUnderstandingAgent."""

    executive_summary: str
    classification: ChangeClassification
    analysis_mode: str = "deterministic_fallback"  # ai_assisted | deterministic_fallback
    file_explanations: list[FileChangeExplanation] = Field(default_factory=list)
    symbol_explanations: list[SymbolChangeExplanation] = Field(default_factory=list)
    structural_changes: list[StructuralChange] = Field(default_factory=list)
    behavioral_implications: list[BehavioralImplication] = Field(default_factory=list)
    conclusions: list[ChangeConclusion] = Field(default_factory=list)
    risks_and_uncertainties: list[str] = Field(default_factory=list)
    evidence_references: list[EvidenceReference] = Field(default_factory=list)
    confidence_assessment: float = Field(default=0.0, ge=0.0, le=100.0)
    limitations: list[str] = Field(default_factory=list)


class ChangeUnderstandingRetrievalResponse(BaseModel):
    """Paginated API response for GET /api/v1/analyses/{analysis_id}/change-understanding."""

    analysis_id: int
    agent_name: str
    agent_version: str
    execution_status: str
    model_used: Optional[str] = None
    confidence_score: float
    total_file_explanations: int
    total_symbol_explanations: int
    output: ChangeUnderstandingOutput
