import React, { useMemo, useState } from 'react';
import { AlertCircle } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { Pagination } from '../../components/common/Pagination';
import { SearchInput } from '../../components/forms/SearchInput';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { ImpactFinding } from '../../types/models';

export interface ImpactFindingsPanelProps {
  findings: ImpactFinding[];
  selectedFindingId: number | null;
  onSelectFinding: (finding: ImpactFinding) => void;
  loading?: boolean;
  pageSize?: number;
}

const SEVERITY_BADGE_VARIANT: Record<string, BadgeVariant> = {
  critical: 'error',
  high: 'error',
  medium: 'warning',
  low: 'info',
  informational: 'neutral',
};

export const ImpactFindingsPanel: React.FC<ImpactFindingsPanelProps> = ({
  findings,
  selectedFindingId,
  onSelectFinding,
  loading = false,
  pageSize = 15,
}) => {
  const [search, setSearch] = useState('');
  const [severityFilter, setSeverityFilter] = useState('all');
  const [impactTypeFilter, setImpactTypeFilter] = useState('all');
  const [minScore, setMinScore] = useState('');
  const [maxScore, setMaxScore] = useState('');
  const [humanReviewOnly, setHumanReviewOnly] = useState(false);
  const [offset, setOffset] = useState(0);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const minVal = minScore.trim() !== '' ? Number(minScore) : null;
    const maxVal = maxScore.trim() !== '' ? Number(maxScore) : null;

    return findings.filter((f) => {
      if (severityFilter !== 'all' && f.severity.toLowerCase() !== severityFilter) {
        return false;
      }
      if (impactTypeFilter !== 'all' && f.impact_type.toLowerCase() !== impactTypeFilter) {
        return false;
      }
      if (minVal !== null && Number.isFinite(minVal) && f.impact_score < minVal) {
        return false;
      }
      if (maxVal !== null && Number.isFinite(maxVal) && f.impact_score > maxVal) {
        return false;
      }
      const needsReview = f.confidence < 60 || f.impact_type === 'unresolved';
      if (humanReviewOnly && !needsReview) {
        return false;
      }
      if (q) {
        const matchesId = String(f.id).includes(q);
        const matchesComp = f.affected_component.toLowerCase().includes(q);
        const matchesFile = f.affected_file_path?.toLowerCase().includes(q) ?? false;
        const matchesSymbol = f.affected_symbol?.toLowerCase().includes(q) ?? false;
        if (!matchesId && !matchesComp && !matchesFile && !matchesSymbol) return false;
      }
      return true;
    });
  }, [
    findings,
    search,
    severityFilter,
    impactTypeFilter,
    minScore,
    maxScore,
    humanReviewOnly,
  ]);

  const paged = useMemo(
    () => filtered.slice(offset, offset + pageSize),
    [filtered, offset, pageSize],
  );

  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={5} />
      </Card>
    );
  }

  return (
    <Card className="space-y-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="w-full lg:max-w-xs">
          <SearchInput
            value={search}
            onChange={(val) => {
              setSearch(val);
              setOffset(0);
            }}
            placeholder="Search file, symbol, or ID..."
            ariaLabel="Search impact findings"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter by impact severity"
            value={severityFilter}
            onChange={(e) => {
              setSeverityFilter(e.target.value);
              setOffset(0);
            }}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Severities</option>
            <option value="critical">critical</option>
            <option value="high">high</option>
            <option value="medium">medium</option>
            <option value="low">low</option>
            <option value="informational">informational</option>
          </select>

          <select
            aria-label="Filter by impact type"
            value={impactTypeFilter}
            onChange={(e) => {
              setImpactTypeFilter(e.target.value);
              setOffset(0);
            }}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Impact Types</option>
            <option value="direct">direct</option>
            <option value="indirect">indirect</option>
            <option value="unresolved">unresolved</option>
          </select>

          <input
            aria-label="Minimum impact score"
            type="number"
            min={0}
            max={100}
            value={minScore}
            onChange={(e) => {
              setMinScore(e.target.value);
              setOffset(0);
            }}
            placeholder="Min score"
            className="w-24 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />
          <input
            aria-label="Maximum impact score"
            type="number"
            min={0}
            max={100}
            value={maxScore}
            onChange={(e) => {
              setMaxScore(e.target.value);
              setOffset(0);
            }}
            placeholder="Max score"
            className="w-24 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
          />

          <label className="flex items-center gap-1.5 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={humanReviewOnly}
              onChange={(e) => {
                setHumanReviewOnly(e.target.checked);
                setOffset(0);
              }}
              className="h-3.5 w-3.5 rounded border-slate-700 bg-slate-950 text-indigo-500"
            />
            Needs Review
          </label>
        </div>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No impact findings match"
          description="Adjust your filters or run impact analysis if findings have not been generated yet."
        />
      ) : (
        <div className="space-y-2">
          <div className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900/90 text-slate-400">
                <tr>
                  <th className="px-3 py-2.5 font-medium">ID</th>
                  <th className="px-3 py-2.5 font-medium">Component / File</th>
                  <th className="px-3 py-2.5 font-medium">Score</th>
                  <th className="px-3 py-2.5 font-medium">Severity</th>
                  <th className="px-3 py-2.5 font-medium">Distance / Type</th>
                  <th className="px-3 py-2.5 font-medium">Confidence</th>
                  <th className="px-3 py-2.5 font-medium">Review</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 bg-slate-950/60 text-slate-200">
                {paged.map((finding) => {
                  const isSelected = selectedFindingId === finding.id;
                  const needsReview = finding.confidence < 60 || finding.impact_type === 'unresolved';
                  return (
                    <tr
                      key={finding.id}
                      onClick={() => onSelectFinding(finding)}
                      className={`cursor-pointer transition-colors ${
                        isSelected ? 'bg-indigo-600/15' : 'hover:bg-slate-900/80'
                      }`}
                    >
                      <td className="px-3 py-3 font-mono text-slate-400">#{finding.id}</td>
                      <td className="px-3 py-3">
                        <p className="font-medium text-white">{finding.affected_component}</p>
                        {finding.affected_file_path && (
                          <p className="font-mono text-[11px] text-slate-400">
                            {finding.affected_file_path}
                            {finding.affected_symbol ? ` · ${finding.affected_symbol}` : ''}
                          </p>
                        )}
                      </td>
                      <td className="px-3 py-3 font-mono font-semibold text-white">
                        {finding.impact_score.toFixed(1)}
                      </td>
                      <td className="px-3 py-3">
                        <Badge
                          label={finding.severity}
                          variant={SEVERITY_BADGE_VARIANT[finding.severity.toLowerCase()] ?? 'neutral'}
                        />
                      </td>
                      <td className="px-3 py-3 text-slate-300">
                        d={finding.dependency_distance} · {finding.impact_type}
                      </td>
                      <td className="px-3 py-3 font-mono text-slate-300">
                        {finding.confidence.toFixed(0)}%
                      </td>
                      <td className="px-3 py-3">
                        {needsReview ? (
                          <span className="inline-flex items-center gap-1 text-amber-300">
                            <AlertCircle className="h-3.5 w-3.5" />
                            Review
                          </span>
                        ) : (
                          <span className="text-slate-500">—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {filtered.length > pageSize && (
            <Pagination
              total={filtered.length}
              limit={pageSize}
              offset={offset}
              onPageChange={setOffset}
            />
          )}
        </div>
      )}
    </Card>
  );
};
