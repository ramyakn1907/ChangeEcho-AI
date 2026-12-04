import React, { useMemo, useState } from 'react';
import { Eye, RefreshCw, Sparkles } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { SearchInput } from '../../components/forms/SearchInput';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { GeneratedTestCase } from '../../types/models';

export interface TestCaseGenerationPanelProps {
  testCases: GeneratedTestCase[];
  generationMode?: string;
  selectedCaseId: string | null;
  onSelectCase: (testCase: GeneratedTestCase) => void;
  onGenerateTestCases: () => void;
  onRefresh: () => void;
  loading?: boolean;
  generating?: boolean;
}

const PRIORITY_VARIANT: Record<string, BadgeVariant> = {
  CRITICAL: 'error',
  HIGH: 'error',
  MEDIUM: 'warning',
  LOW: 'info',
};

const STATUS_VARIANT: Record<string, BadgeVariant> = {
  validated: 'success',
  needs_review: 'warning',
  draft: 'neutral',
  rejected: 'error',
};

export const TestCaseGenerationPanel: React.FC<TestCaseGenerationPanelProps> = ({
  testCases,
  generationMode,
  selectedCaseId,
  onSelectCase,
  onGenerateTestCases,
  onRefresh,
  loading = false,
  generating = false,
}) => {
  const [search, setSearch] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [priorityFilter, setPriorityFilter] = useState('all');
  const [statusFilter, setStatusFilter] = useState('all');
  const [humanReviewOnly, setHumanReviewOnly] = useState(false);

  const availableCategories = useMemo(() => {
    const set = new Set<string>();
    testCases.forEach((tc) => set.add(tc.test_category));
    return Array.from(set).sort();
  }, [testCases]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return testCases.filter((tc) => {
      if (categoryFilter !== 'all' && tc.test_category !== categoryFilter) return false;
      if (priorityFilter !== 'all' && tc.priority !== priorityFilter) return false;
      if (statusFilter !== 'all' && (tc.status ?? 'validated') !== statusFilter) return false;
      if (humanReviewOnly && !tc.human_review_required) return false;
      if (q) {
        const matchesId = tc.test_case_id.toLowerCase().includes(q);
        const matchesTitle = tc.title.toLowerCase().includes(q);
        const matchesDesc = (tc.description ?? tc.objective).toLowerCase().includes(q);
        if (!matchesId && !matchesTitle && !matchesDesc) return false;
      }
      return true;
    });
  }, [testCases, search, categoryFilter, priorityFilter, statusFilter, humanReviewOnly]);

  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={5} />
      </Card>
    );
  }

  return (
    <Card className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <SectionHeader
            title={`Generated Test Cases (${testCases.length})`}
            subtitle="Structured test cases derived from strategy recommendations. Never auto-approved."
          />
          {generationMode && (
            <Badge
              label={
                generationMode === 'deterministic_fallback'
                  ? 'Deterministic Fallback'
                  : 'AI-Assisted'
              }
              variant={generationMode === 'deterministic_fallback' ? 'warning' : 'info'}
            />
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" disabled={generating} onClick={onRefresh}>
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh Cases
          </Button>
          <Button variant="primary" disabled={generating} onClick={onGenerateTestCases}>
            <Sparkles className="h-3.5 w-3.5" />
            {generating ? 'Generating Cases...' : 'Generate Test Cases'}
          </Button>
        </div>
      </div>

      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="w-full lg:max-w-xs">
          <SearchInput
            value={search}
            onChange={setSearch}
            placeholder="Search test cases..."
            ariaLabel="Search generated test cases"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter test cases by category"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Categories</option>
            {availableCategories.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter test cases by priority"
            value={priorityFilter}
            onChange={(e) => setPriorityFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Priorities</option>
            <option value="CRITICAL">CRITICAL</option>
            <option value="HIGH">HIGH</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="LOW">LOW</option>
          </select>

          <select
            aria-label="Filter test cases by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Statuses</option>
            <option value="validated">validated</option>
            <option value="needs_review">needs_review</option>
            <option value="draft">draft</option>
            <option value="rejected">rejected</option>
          </select>

          <label className="flex items-center gap-1.5 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={humanReviewOnly}
              onChange={(e) => setHumanReviewOnly(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-slate-700 bg-slate-950 text-indigo-500"
            />
            Needs Review
          </label>
        </div>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No generated test cases found"
          description="Run 'Generate Test Cases' or adjust your search and filter criteria."
        />
      ) : (
        <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800 bg-slate-950/60">
          {filtered.map((tc) => {
            const isSelected = selectedCaseId === tc.test_case_id;
            return (
              <li key={tc.test_case_id}>
                <button
                  type="button"
                  onClick={() => onSelectCase(tc)}
                  className={`w-full space-y-1.5 px-4 py-3 text-left transition-colors ${
                    isSelected
                      ? 'bg-indigo-600/15 ring-1 ring-inset ring-indigo-500/40'
                      : 'hover:bg-slate-900/80'
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-white">
                      <span className="mr-2 font-mono text-slate-400">{tc.test_case_id}</span>
                      {tc.title}
                    </span>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge label={tc.test_category} variant="info" />
                      <Badge
                        label={tc.priority}
                        variant={PRIORITY_VARIANT[tc.priority] ?? 'neutral'}
                      />
                      {tc.status && (
                        <Badge
                          label={tc.status}
                          variant={STATUS_VARIANT[tc.status] ?? 'neutral'}
                        />
                      )}
                      {tc.human_review_required && (
                        <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/30 bg-amber-500/15 px-2 py-0.5 text-[11px] font-medium text-amber-200">
                          <Eye className="h-3 w-3" />
                          Review
                        </span>
                      )}
                    </div>
                  </div>
                  <p className="line-clamp-2 text-xs text-slate-300">
                    {tc.description ?? tc.objective}
                  </p>
                  {tc.related_files.length > 0 && (
                    <p className="font-mono text-[11px] text-slate-400">
                      Files: {tc.related_files.join(', ')}
                    </p>
                  )}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
};
