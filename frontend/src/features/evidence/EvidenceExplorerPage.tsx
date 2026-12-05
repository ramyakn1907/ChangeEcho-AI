import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { RefreshCw } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { PageHeader } from '../../components/common/PageHeader';
import { ErrorState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import { AnalysisHistoryList } from '../analysis/AnalysisHistoryList';
import { parseAnalysisId } from '../analysis/AnalysisRouteGuard';
import { SearchInput } from '../../components/forms/SearchInput';
import { evidenceService } from '../../services/evidence-service';
import type { AggregatedEvidenceItem } from '../../types/models';
import { EvidenceDetailsPanel } from './EvidenceDetailsPanel';
import { EvidenceTable } from './EvidenceTable';

export const EvidenceExplorerPage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  // The URL is the single source of truth for the loaded analysis; typing in the input
  // does not trigger requests until the form is submitted.
  const activeAnalysisId = parseAnalysisId(searchParams.get('analysisId') ?? undefined);

  const [analysisIdInput, setAnalysisIdInput] = useState(
    activeAnalysisId !== null ? String(activeAnalysisId) : '',
  );
  const [items, setItems] = useState<AggregatedEvidenceItem[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [classificationFilter, setClassificationFilter] = useState('all');
  const [sourceTypeFilter, setSourceTypeFilter] = useState('all');
  const [minConfidence, setMinConfidence] = useState('');
  const [maxConfidence, setMaxConfidence] = useState('');

  const [loading, setLoading] = useState(activeAnalysisId !== null);
  const [error, setError] = useState<string | null>(null);
  const requestSeq = useRef(0);

  const loadEvidence = useCallback(async (id: number) => {
    const seq = ++requestSeq.current;
    setLoading(true);
    setError(null);
    try {
      const res = await evidenceService.getAggregatedEvidence(id);
      if (seq !== requestSeq.current) return; // a newer request superseded this one
      setItems(res.items);
      setSelectedId((prev) =>
        prev && res.items.some((i) => i.evidence_id === prev)
          ? prev
          : (res.items[0]?.evidence_id ?? null),
      );
    } catch (err) {
      if (seq !== requestSeq.current) return;
      setError(err instanceof Error ? err.message : 'Unable to load evidence records.');
      setItems([]);
    } finally {
      if (seq === requestSeq.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (activeAnalysisId !== null) {
      setAnalysisIdInput(String(activeAnalysisId));
      void loadEvidence(activeAnalysisId);
    } else {
      requestSeq.current += 1;
      setItems([]);
      setLoading(false);
    }
  }, [activeAnalysisId, loadEvidence]);

  const availableSourceTypes = useMemo(() => {
    const set = new Set<string>();
    items.forEach((i) => set.add(i.source_type));
    return Array.from(set).sort();
  }, [items]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const minVal = minConfidence.trim() !== '' ? Number(minConfidence) : null;
    const maxVal = maxConfidence.trim() !== '' ? Number(maxConfidence) : null;

    return items.filter((item) => {
      if (
        classificationFilter !== 'all' &&
        item.classification.toLowerCase() !== classificationFilter
      ) {
        return false;
      }
      if (sourceTypeFilter !== 'all' && item.source_type !== sourceTypeFilter) {
        return false;
      }
      if (minVal !== null && Number.isFinite(minVal) && item.confidence < minVal) {
        return false;
      }
      if (maxVal !== null && Number.isFinite(maxVal) && item.confidence > maxVal) {
        return false;
      }
      if (q) {
        const matchesId = item.evidence_id.toLowerCase().includes(q);
        const matchesRef = item.source_reference.toLowerCase().includes(q);
        const matchesFile = item.affected_file_path?.toLowerCase().includes(q) ?? false;
        const matchesFinding = String(item.finding_id).includes(q);
        if (!matchesId && !matchesRef && !matchesFile && !matchesFinding) return false;
      }
      return true;
    });
  }, [items, search, classificationFilter, sourceTypeFilter, minConfidence, maxConfidence]);

  const selectedItem = useMemo(
    () => filtered.find((i) => i.evidence_id === selectedId) ?? filtered[0] ?? null,
    [filtered, selectedId],
  );

  const handleAnalysisSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const parsed = parseAnalysisId(analysisIdInput.trim());
    if (parsed === null) {
      setError('Enter a valid positive Analysis ID.');
      return;
    }
    if (parsed === activeAnalysisId) {
      void loadEvidence(parsed); // explicit reload of the same analysis
    } else {
      setSearchParams({ analysisId: String(parsed) }); // effect performs the single load
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Evidence Explorer"
        description="Inspect traceable evidence records, source provenance, and quality conflicts."
        actions={
          <form onSubmit={handleAnalysisSubmit} className="flex items-center gap-2">
            <label htmlFor="evidence-analysis-id" className="text-xs text-slate-300">
              Analysis ID:
            </label>
            <input
              id="evidence-analysis-id"
              type="number"
              min={1}
              value={analysisIdInput}
              onChange={(e) => setAnalysisIdInput(e.target.value)}
              className="w-20 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white focus:border-indigo-500 focus:outline-none"
            />
            <Button type="submit" variant="secondary" disabled={loading}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Load
            </Button>
          </form>
        }
      />

      <Card className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="w-full lg:max-w-xs">
          <SearchInput
            value={search}
            onChange={setSearch}
            placeholder="Search ID, file path, or finding..."
            ariaLabel="Search evidence records"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter by evidence classification"
            value={classificationFilter}
            onChange={(e) => setClassificationFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Classifications</option>
            <option value="strong">strong</option>
            <option value="moderate">moderate</option>
            <option value="weak">weak</option>
            <option value="insufficient">insufficient</option>
            <option value="conflicting">conflicting</option>
          </select>

          <select
            aria-label="Filter by source type"
            value={sourceTypeFilter}
            onChange={(e) => setSourceTypeFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Source Types</option>
            {availableSourceTypes.map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>

          <input
            aria-label="Minimum evidence confidence"
            type="number"
            min={0}
            max={100}
            value={minConfidence}
            onChange={(e) => setMinConfidence(e.target.value)}
            placeholder="Min %"
            className="w-20 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />
          <input
            aria-label="Maximum evidence confidence"
            type="number"
            min={0}
            max={100}
            value={maxConfidence}
            onChange={(e) => setMaxConfidence(e.target.value)}
            placeholder="Max %"
            className="w-20 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />
        </div>
      </Card>

      {loading ? (
        <Card>
          <SkeletonLoader lines={6} />
        </Card>
      ) : error ? (
        <ErrorState
          title="Failed to load evidence records"
          message={error}
          onRetry={activeAnalysisId !== null ? () => void loadEvidence(activeAnalysisId) : undefined}
        />
      ) : activeAnalysisId === null ? (
        <Card>
          <p className="mb-3 text-xs text-slate-400">
            Select an analysis to explore its evidence records.
          </p>
          <AnalysisHistoryList
            limit={20}
            buildHref={(analysisId) => `/evidence?analysisId=${analysisId}`}
          />
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <EvidenceTable
              items={filtered}
              selectedEvidenceId={selectedItem?.evidence_id ?? null}
              onSelect={(item) => setSelectedId(item.evidence_id)}
            />
          </div>
          <div className="lg:col-span-5">
            <EvidenceDetailsPanel item={selectedItem} />
          </div>
        </div>
      )}
    </div>
  );
};
