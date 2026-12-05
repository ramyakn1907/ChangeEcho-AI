import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ImpactAnalysisPage } from '../features/impact/ImpactAnalysisPage';
import { evidenceService } from '../services/evidence-service';
import { impactService } from '../services/impact-service';
import { riskService } from '../services/risk-service';
import type {
  DependencyImpactReport,
  EvidenceAssessmentResponse,
  ImpactAnalysisResponse,
  ImpactFinding,
  RiskAssessmentReport,
  RiskReportResponse,
} from '../types/models';

const finding1: ImpactFinding = {
  id: 101,
  analysis_id: 8,
  origin_node_id: 'file:app/pricing.py',
  affected_node_id: 'fn:app/checkout.py:charge',
  affected_component: 'checkout.charge',
  affected_file_path: 'app/checkout.py',
  affected_symbol: 'charge',
  impact_score: 84.5,
  severity: 'high',
  impact_type: 'direct',
  dependency_distance: 1,
  confidence: 90,
  explanation: 'Calls updated calculate_total function directly.',
  impact_path: {
    origin_node_id: 'file:app/pricing.py',
    affected_node_id: 'fn:app/checkout.py:charge',
    path_nodes: ['app/pricing.py', 'app/checkout.py:charge'],
    relationship_types: ['calls'],
    source_file_paths: ['app/pricing.py', 'app/checkout.py'],
    depth: 1,
    changed_symbol: {},
  },
  metadata: {},
};

const finding2: ImpactFinding = {
  id: 102,
  analysis_id: 8,
  affected_component: 'invoices.render',
  affected_file_path: 'app/invoices.py',
  affected_symbol: 'render',
  impact_score: 42.0,
  severity: 'low',
  impact_type: 'unresolved',
  dependency_distance: 2,
  confidence: 45,
  explanation: 'Potential dynamic reference to pricing helper.',
  impact_path: {
    path_nodes: ['app/pricing.py', 'app/invoices.py:render'],
    relationship_types: ['references'],
    source_file_paths: ['app/pricing.py', 'app/invoices.py'],
    depth: 2,
    changed_symbol: {},
  },
  metadata: {},
};

const sampleImpact: ImpactAnalysisResponse = {
  analysis_id: 8,
  total_findings: 2,
  statistics: {
    total_impacted_components: 2,
    direct_impacts: 1,
    indirect_impacts: 1,
    findings_by_severity: { high: 1, low: 1 },
    findings_by_file: { 'app/checkout.py': 1, 'app/invoices.py': 1 },
    findings_by_symbol_type: { function: 2 },
    average_impact_score: 63.25,
    highest_impact_score: 84.5,
    maximum_dependency_depth: 2,
    resolved_relationships: 1,
    unresolved_relationships: 1,
    findings_with_incomplete_evidence: 1,
  },
  findings: [finding1, finding2],
  warnings: [],
};

const sampleDepImpact: DependencyImpactReport = {
  analysis_id: 8,
  agent_name: 'dependency_impact',
  agent_version: '1.0',
  execution_status: 'success',
  confidence_score: 85,
  total_direct_dependents: 1,
  total_transitive_dependents: 0,
  total_dependency_paths: 1,
  output: {
    executive_summary: 'One direct caller impacted.',
    analysis_mode: 'deterministic_fallback',
    changed_components: ['app/pricing.py'],
    direct_dependents: [
      {
        node_id: 'fn:app/checkout.py:charge',
        name: 'charge',
        qualified_name: 'app.checkout.charge',
        node_type: 'function',
        file_path: 'app/checkout.py',
        impact_type: 'direct',
        path_length: 1,
        distinct_paths_count: 1,
        relationship_types: ['calls'],
        existing_impact_score: 84.5,
        priority_score: 88.0,
        resolution_status: 'resolved',
      },
    ],
    transitive_dependents: [],
    dependency_paths: [],
    highest_exposure_components: [],
    blast_radius_summary: {
      changed_nodes_count: 1,
      direct_dependents_count: 1,
      transitive_dependents_count: 0,
      impacted_files_count: 1,
      impacted_symbols_count: 1,
      unresolved_dependencies_count: 0,
      affected_by_relationship_type: { calls: 1 },
      highest_exposure_components: ['checkout.charge'],
      calculation_method: 'deduplicated',
    },
    unresolved_dependencies: [],
    conclusions: [],
    evidence_references: [],
    confidence_assessment: 85,
    investigation_recommendations: [],
    limitations: [],
  },
};

const sampleRiskReport: RiskReportResponse = {
  analysis_id: 8,
  total_findings: 1,
  statistics: {
    total_findings: 1,
    risk_distribution: { high: 1, critical: 0, medium: 0, low: 0, informational: 0 },
    evidence_quality_distribution: { strong: 1 },
    average_risk_score: 80.0,
    highest_risk_score: 80.0,
    average_evidence_confidence: 90.0,
    low_confidence_findings_count: 0,
  },
  highest_risk_findings: [],
  low_confidence_findings: [],
  missing_evidence_summary: {},
  conflicting_evidence_summary: {},
  recommended_actions: [],
  findings: [
    {
      finding_id: 101,
      affected_component: 'checkout.charge',
      affected_file_path: 'app/checkout.py',
      impact_score: 84.5,
      evidence_confidence_score: 90,
      evidence_strength: 'strong',
      risk_score: 80.0,
      risk_level: 'high',
      risk_factors: [],
      risk_explanation: 'Direct payment calculation caller.',
      recommendations: ['Add regression test for tax multiplier.'],
    },
  ],
  warnings: [],
};

const sampleRiskAssessment: RiskAssessmentReport = {
  analysis_id: 8,
  agent_name: 'risk_assessment',
  agent_version: '1.0',
  execution_status: 'success',
  confidence_score: 82,
  total_risk_items: 1,
  filtered_risk_items: 1,
  output: {
    executive_summary: 'High regression risk in checkout.',
    analysis_mode: 'deterministic_fallback',
    risk_items: [
      {
        risk_id: 'RISK-1',
        title: 'Checkout tax calculation regression',
        description: 'Tax rate change affects checkout total.',
        risk_category: 'REGRESSION',
        severity: 'high',
        confidence: 'high',
        confidence_score: 90,
        affected_files: ['app/checkout.py'],
        affected_symbols: ['charge'],
        related_impact_finding_ids: [101],
        related_dependency_paths: [],
        evidence_references: ['EV-1'],
        potential_consequences: ['Incorrect order totals'],
        recommended_mitigations: [
          { action: 'Run checkout integration tests', priority: 'high', rationale: 'Verify tax' },
        ],
        human_review_required: true,
        traceable_explanation: 'Grounded in Finding #101',
      },
    ],
    evidence_references: [],
    release_readiness: {
      overall_risk_level: 'high',
      existing_average_risk_score: 80,
      existing_highest_risk_score: 80,
      critical_count: 0,
      high_count: 1,
      medium_count: 0,
      low_count: 0,
      informational_count: 0,
      high_confidence_concerns_count: 1,
      low_confidence_concerns_count: 0,
      unresolved_dependencies_count: 0,
      required_mitigations: ['Run checkout integration tests'],
      human_review_recommendations: ['Review checkout tax multiplier'],
      release_blockers: ['Missing checkout tax regression test'],
      release_readiness_note: 'Blocked until regression test passes.',
    },
    confidence_assessment: 82,
    limitations: [],
  },
};

const sampleEvidence: EvidenceAssessmentResponse = {
  analysis_id: 8,
  total_findings: 2,
  average_confidence_score: 67.5,
  evidence_quality_distribution: { strong: 1, weak: 1 },
  total_issues: 1,
  low_confidence_finding_ids: [102],
  assessments: [
    {
      finding_id: 101,
      affected_component: 'checkout.charge',
      strength: 'strong',
      confidence_score: 90,
      total_records: 2,
      unique_records: 2,
      duplicate_records: 0,
      summary: 'Confirmed call edge.',
      issues: [],
    },
  ],
  issues: [
    {
      issue_type: 'missing_static_edge',
      description: 'Dynamic call cannot be statically verified.',
      finding_id: 102,
      evidence_ids: [],
      importance: 'medium',
      suggested_investigation: 'Inspect invoices.py manually.',
    },
  ],
};

function renderImpactPage() {
  return render(
    <MemoryRouter initialEntries={['/analysis/8/impact']}>
      <Routes>
        <Route path="/analysis/:analysisId/impact" element={<ImpactAnalysisPage />} />
        <Route path="/analysis/:analysisId/dependencies" element={<div>Dependency Graph Page</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('ImpactAnalysisPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('loads impact, dependency impact, risk, and evidence tabs and filters findings', async () => {
    vi.spyOn(impactService, 'getImpact').mockResolvedValue(sampleImpact);
    vi.spyOn(impactService, 'getDependencyImpact').mockResolvedValue(sampleDepImpact);
    vi.spyOn(impactService, 'getFinding').mockResolvedValue(finding1);
    vi.spyOn(impactService, 'getFindingEvidence').mockResolvedValue([
      {
        id: 1,
        source_type: 'graph_edge',
        source_reference: 'app/checkout.py:18',
        content: 'Direct call to calculate_total',
        confidence: 90,
        metadata: {},
      },
    ]);
    vi.spyOn(impactService, 'getFindingPath').mockResolvedValue(finding1.impact_path);
    vi.spyOn(riskService, 'getRiskReport').mockResolvedValue(sampleRiskReport);
    vi.spyOn(riskService, 'getRiskAssessment').mockResolvedValue(sampleRiskAssessment);
    vi.spyOn(evidenceService, 'getEvidenceQuality').mockResolvedValue(sampleEvidence);

    renderImpactPage();

    expect(
      await screen.findByRole('heading', { name: /impact & risk analysis \(analysis #8\)/i }),
    ).toBeInTheDocument();
    expect(screen.getByText('63.3')).toBeInTheDocument();
    expect(screen.getByText('checkout.charge')).toBeInTheDocument();
    expect(screen.getByText('invoices.render')).toBeInTheDocument();
    expect(await screen.findByText('Direct call to calculate_total')).toBeInTheDocument();

    // Filter by severity
    fireEvent.change(screen.getByLabelText('Filter by impact severity'), {
      target: { value: 'high' },
    });
    expect(screen.getByText('checkout.charge')).toBeInTheDocument();
    expect(screen.queryByText('invoices.render')).not.toBeInTheDocument();

    // Dependency Impact Agent tab
    fireEvent.click(screen.getByRole('button', { name: 'Dependency Impact Agent' }));
    expect(await screen.findByText('One direct caller impacted.')).toBeInTheDocument();
    expect(screen.getByText('88.0')).toBeInTheDocument();

    // Risk Analysis tab
    fireEvent.click(screen.getByRole('button', { name: /risk analysis/i }));
    expect(await screen.findByText('Deterministic Risk Findings')).toBeInTheDocument();
    expect(screen.getByText('Checkout tax calculation regression')).toBeInTheDocument();
    expect(screen.getAllByText('Human Review Required').length).toBeGreaterThan(1);
    expect(screen.getByText('Missing checkout tax regression test')).toBeInTheDocument();

    // Evidence Quality tab
    fireEvent.click(screen.getByRole('button', { name: /evidence quality/i }));
    expect(await screen.findByText('Evidence Quality Dashboard')).toBeInTheDocument();
    expect(screen.getByText('missing_static_edge')).toBeInTheDocument();
  });

  it('triggers Analyze Impact and handles API errors gracefully', async () => {
    vi.spyOn(impactService, 'getImpact').mockResolvedValue({
      ...sampleImpact,
      total_findings: 0,
      findings: [],
    });
    vi.spyOn(impactService, 'getDependencyImpact').mockRejectedValue(new Error('not run'));
    vi.spyOn(riskService, 'getRiskReport').mockRejectedValue(new Error('not run'));
    vi.spyOn(riskService, 'getRiskAssessment').mockRejectedValue(new Error('not run'));
    vi.spyOn(evidenceService, 'getEvidenceQuality').mockRejectedValue(new Error('not run'));

    const analyzeSpy = vi
      .spyOn(impactService, 'analyzeImpact')
      .mockRejectedValue(new Error('Dependency graph must be built first'));

    renderImpactPage();

    expect(await screen.findByText(/no impact findings recorded yet/i)).toBeInTheDocument();

    const analyzeButtons = screen.getAllByRole('button', { name: /analyze impact/i });
    fireEvent.click(analyzeButtons[0]);

    await waitFor(() => {
      expect(analyzeSpy).toHaveBeenCalledWith(8);
    });
    expect(await screen.findByText(/dependency graph must be built first/i)).toBeInTheDocument();
  });

  it('renders error state when initial impact load fails', async () => {
    vi.spyOn(impactService, 'getImpact').mockRejectedValue(new Error('Analysis 8 not found'));

    renderImpactPage();

    expect(await screen.findByText(/analysis 8 not found/i)).toBeInTheDocument();
  });

  describe('Assess Evidence workflow (regression: click appeared to do nothing)', () => {
    function mockNotYetAssessed() {
      vi.spyOn(impactService, 'getImpact').mockResolvedValue(sampleImpact);
      vi.spyOn(impactService, 'getDependencyImpact').mockRejectedValue(new Error('not run'));
      vi.spyOn(impactService, 'getFinding').mockResolvedValue(finding1);
      vi.spyOn(impactService, 'getFindingEvidence').mockResolvedValue([]);
      vi.spyOn(impactService, 'getFindingPath').mockResolvedValue(finding1.impact_path);
      vi.spyOn(riskService, 'getRiskReport').mockRejectedValue(
        new Error('Risk analysis has not been run for this analysis yet.'),
      );
      vi.spyOn(riskService, 'getRiskAssessment').mockRejectedValue(new Error('not run'));
      return vi
        .spyOn(evidenceService, 'getEvidenceQuality')
        .mockRejectedValueOnce(new Error('Evidence assessment has not been run for this analysis yet.'));
    }

    it('distinguishes "not run" from zero, shows loading, blocks duplicate clicks, and refreshes results', async () => {
      const qualitySpy = mockNotYetAssessed();
      const assessed: EvidenceAssessmentResponse = {
        ...sampleEvidence,
        assessments: sampleEvidence.assessments.map((a) => ({
          ...a,
          assessed_at: '2026-12-05T14:58:57Z',
        })),
      };
      qualitySpy.mockResolvedValue(assessed); // refresh after assessment
      let resolveAssess: (v: EvidenceAssessmentResponse) => void = () => {};
      const assessSpy = vi.spyOn(evidenceService, 'assessEvidence').mockImplementation(
        () => new Promise((resolve) => {
          resolveAssess = resolve;
        }),
      );

      renderImpactPage();

      // Before assessment: labels say "not run", never a misleading 0.
      expect(await screen.findByRole('button', { name: 'Evidence Quality (not assessed)' })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Risk Analysis (not run)' })).toBeInTheDocument();
      const impactCallsBefore = vi.mocked(impactService.getImpact).mock.calls.length;

      const assessButton = screen.getByRole('button', { name: /assess evidence/i });
      fireEvent.click(assessButton);
      fireEvent.click(assessButton); // rapid second click must not start another request

      const busy = await screen.findByRole('button', { name: /assessing evidence/i });
      expect(busy).toBeDisabled();
      expect(busy).toHaveAttribute('aria-busy', 'true');
      expect(assessSpy).toHaveBeenCalledTimes(1);
      expect(assessSpy).toHaveBeenCalledWith(8);

      resolveAssess(assessed);

      expect(
        await screen.findByText(
          'Evidence assessment completed for 2 findings (1 strong, 1 weak); 1 issue detected.',
        ),
      ).toBeInTheDocument();
      // Switched to the evidence tab, showing the dashboard rather than the empty state.
      expect(await screen.findByText('Evidence Quality Dashboard')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Evidence Quality (1 issue)' })).toBeInTheDocument();
      expect(screen.getByTestId('evidence-last-assessed')).toHaveTextContent(/Last assessed/);

      // Persisted evidence quality and impact findings were re-fetched for the same analysis.
      await waitFor(() => expect(qualitySpy).toHaveBeenCalledTimes(2));
      expect(qualitySpy).toHaveBeenLastCalledWith(8);
      expect(vi.mocked(impactService.getImpact).mock.calls.length).toBe(impactCallsBefore + 1);
      expect(screen.getByRole('button', { name: /assess evidence/i })).toBeEnabled();
      expect(assessSpy).toHaveBeenCalledTimes(1);
    });

    it('shows a meaningful error and re-enables the button when assessment fails', async () => {
      mockNotYetAssessed();
      vi.spyOn(evidenceService, 'assessEvidence').mockRejectedValue(
        new Error('Impact analysis has not been run for this analysis yet.'),
      );

      renderImpactPage();
      fireEvent.click(await screen.findByRole('button', { name: /assess evidence/i }));

      expect(
        await screen.findByText(
          'Evidence assessment failed: Impact analysis has not been run for this analysis yet.',
        ),
      ).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /assess evidence/i })).toBeEnabled();
      expect(screen.getByRole('button', { name: 'Evidence Quality (not assessed)' })).toBeInTheDocument();
      expect(screen.queryByText(/Evidence assessment completed/)).not.toBeInTheDocument();
    });
  });
});
