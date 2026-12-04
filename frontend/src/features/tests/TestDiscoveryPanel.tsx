import React, { useMemo, useState } from 'react';
import { Search } from 'lucide-react';
import { Badge } from '../../components/common/Badge';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { Pagination } from '../../components/common/Pagination';
import { SearchInput } from '../../components/forms/SearchInput';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { DiscoveredTest } from '../../types/models';

export interface TestDiscoveryPanelProps {
  tests: DiscoveredTest[];
  loading?: boolean;
  discovering?: boolean;
  onDiscoverTests: () => void;
  pageSize?: number;
}

export const TestDiscoveryPanel: React.FC<TestDiscoveryPanelProps> = ({
  tests,
  loading = false,
  discovering = false,
  onDiscoverTests,
  pageSize = 15,
}) => {
  const [search, setSearch] = useState('');
  const [frameworkFilter, setFrameworkFilter] = useState('all');
  const [methodFilter, setMethodFilter] = useState('all');
  const [offset, setOffset] = useState(0);

  const availableFrameworks = useMemo(() => {
    const set = new Set<string>();
    tests.forEach((t) => set.add(t.framework));
    return Array.from(set).sort();
  }, [tests]);

  const availableMethods = useMemo(() => {
    const set = new Set<string>();
    tests.forEach((t) => set.add(t.discovery_method));
    return Array.from(set).sort();
  }, [tests]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return tests.filter((t) => {
      if (frameworkFilter !== 'all' && t.framework !== frameworkFilter) return false;
      if (methodFilter !== 'all' && t.discovery_method !== methodFilter) return false;
      if (q) {
        const matchesName = t.function_or_class_name.toLowerCase().includes(q);
        const matchesFile = t.test_file_path.toLowerCase().includes(q);
        if (!matchesName && !matchesFile) return false;
      }
      return true;
    });
  }, [tests, search, frameworkFilter, methodFilter]);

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
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionHeader
          title={`Discovered Repository Tests (${tests.length})`}
          subtitle="Existing tests found in the repository. Discovery does not imply execution."
        />
        <Button variant="primary" disabled={discovering} onClick={onDiscoverTests}>
          <Search className="h-3.5 w-3.5" />
          {discovering ? 'Discovering...' : 'Discover Tests'}
        </Button>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="w-full sm:max-w-xs">
          <SearchInput
            value={search}
            onChange={(val) => {
              setSearch(val);
              setOffset(0);
            }}
            placeholder="Search test name or file..."
            ariaLabel="Search discovered tests"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter discovered tests by framework"
            value={frameworkFilter}
            onChange={(e) => {
              setFrameworkFilter(e.target.value);
              setOffset(0);
            }}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Frameworks</option>
            {availableFrameworks.map((fw) => (
              <option key={fw} value={fw}>
                {fw}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter discovered tests by discovery method"
            value={methodFilter}
            onChange={(e) => {
              setMethodFilter(e.target.value);
              setOffset(0);
            }}
            className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Discovery Methods</option>
            {availableMethods.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </div>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No discovered tests found"
          description="Run 'Discover Tests' to scan the ingested repository for test files and symbols."
        />
      ) : (
        <div className="space-y-2">
          <div className="overflow-x-auto rounded-lg border border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-900/90 text-slate-400">
                <tr>
                  <th className="px-3 py-2.5 font-medium">Test</th>
                  <th className="px-3 py-2.5 font-medium">Framework / Type</th>
                  <th className="px-3 py-2.5 font-medium">Discovery Method</th>
                  <th className="px-3 py-2.5 font-medium">Related Sources</th>
                  <th className="px-3 py-2.5 font-medium">Execution History</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800 bg-slate-950/60 text-slate-200">
                {paged.map((test) => (
                  <tr key={test.test_identifier} className="hover:bg-slate-900/60">
                    <td className="px-3 py-2.5">
                      <p className="font-mono font-medium text-white">
                        {test.function_or_class_name}
                      </p>
                      <p className="font-mono text-[11px] text-slate-400">{test.test_file_path}</p>
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="flex flex-wrap gap-1.5">
                        <Badge label={test.framework} variant="info" />
                        <Badge label={test.test_type} variant="neutral" />
                      </div>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-slate-300">
                      {test.discovery_method}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] text-slate-300">
                      {test.related_source_files.length > 0
                        ? test.related_source_files.join(', ')
                        : 'Unmapped'}
                    </td>
                    <td className="px-3 py-2.5">
                      <Badge
                        label={test.execution_status}
                        variant={test.previously_executed ? 'info' : 'neutral'}
                      />
                    </td>
                  </tr>
                ))}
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
