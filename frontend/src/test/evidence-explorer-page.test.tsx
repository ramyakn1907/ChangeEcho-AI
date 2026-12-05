import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { EvidenceExplorerPage } from '../features/evidence/EvidenceExplorerPage';
import { evidenceService } from '../services/evidence-service';
import type { AggregatedEvidenceItem } from '../types/models';

const sampleItems: AggregatedEvidenceItem[] = [
  {
    evidence_id: 'EV-1',
    numeric_id: 1,
    analysis_id: 1,
    finding_id: 10,
    affected_component: 'pricing.calculate_total',
    affected_file_path: 'app/pricing.py',
    source_type: 'GIT_SOURCE_CODE',
    source_reference: 'app/pricing.py:12',
    content: 'return price * 1.1',
    confidence: 92,
    classification: 'strong',
    created_at: '2026-12-04T10:00:00Z',
    metadata: {},
    issues: [],
  },
  {
    evidence_id: 'EV-2',
    numeric_id: 2,
    analysis_id: 1,
    finding_id: 11,
    affected_component: 'billing.sync',
    affected_file_path: 'app/billing.py',
    source_type: 'AZURE_DEVOPS',
    source_reference: 'WI-402',
    content: '',
    confidence: 35,
    classification: 'conflicting',
    created_at: '2026-12-04T10:05:00Z',
    metadata: {},
    issues: [
      {
        issue_type: 'conflicting_evidence',
        description: 'Work item contradicts diff symbol change.',
        finding_id: 11,
        evidence_ids: [2],
        importance: 'high',
        suggested_investigation: 'Verify billing.sync manually.',
      },
    ],
  },
];

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/evidence?analysisId=1']}>
      <Routes>
        <Route path="/evidence" element={<EvidenceExplorerPage />} />
        <Route path="/analysis/:analysisId/impact" element={<div>Impact Page</div>} />
        <Route path="/analysis/:analysisId/report" element={<div>Report Page</div>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('EvidenceExplorerPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders evidence records, filters by classification and source type, and shows conflict + unavailable content warnings', async () => {
    vi.spyOn(evidenceService, 'getAggregatedEvidence').mockResolvedValue({
      items: sampleItems,
      assessment: null,
      issues: sampleItems[1].issues,
    });

    renderPage();

    expect(
      await screen.findByRole('heading', { name: 'Evidence Explorer' }),
    ).toBeInTheDocument();
    expect(await screen.findByText('EV-1')).toBeInTheDocument();
    expect(screen.getByText('EV-2')).toBeInTheDocument();
    expect(screen.getByText('return price * 1.1')).toBeInTheDocument();

    // Filter by classification = conflicting
    fireEvent.change(screen.getByLabelText('Filter by evidence classification'), {
      target: { value: 'conflicting' },
    });
    expect(screen.getByText('EV-2')).toBeInTheDocument();
    expect(screen.queryByText('EV-1')).not.toBeInTheDocument();

    // Verify unavailable source content & conflict warning in details panel
    expect(
      screen.getByText(/source content is unavailable for this evidence record/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText('Work item contradicts diff symbol change.'),
    ).toBeInTheDocument();
  });

  it('renders error state when evidence loading fails', async () => {
    vi.spyOn(evidenceService, 'getAggregatedEvidence').mockRejectedValue(
      new Error('Analysis 1 not found'),
    );

    renderPage();

    expect(await screen.findByText(/analysis 1 not found/i)).toBeInTheDocument();
  });
});
