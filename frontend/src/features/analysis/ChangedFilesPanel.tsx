import React, { useMemo, useState } from 'react';
import { FileCode2 } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { Pagination } from '../../components/common/Pagination';
import { SearchInput } from '../../components/forms/SearchInput';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { FileChange } from '../../types/models';

export interface ChangedFilesPanelProps {
  files: FileChange[];
  selectedFilePath?: string | null;
  onSelectFile: (file: FileChange) => void;
  loading?: boolean;
  pageSize?: number;
}

type SortKey = 'path' | 'change_type' | 'lines';

const CHANGE_BADGE_VARIANT: Record<string, BadgeVariant> = {
  added: 'success',
  modified: 'warning',
  deleted: 'error',
  renamed: 'info',
  unchanged: 'neutral',
};

export const ChangedFilesPanel: React.FC<ChangedFilesPanelProps> = ({
  files,
  selectedFilePath,
  onSelectFile,
  loading = false,
  pageSize = 20,
}) => {
  const [search, setSearch] = useState('');
  const [changeTypeFilter, setChangeTypeFilter] = useState<string>('all');
  const [sortBy, setSortBy] = useState<SortKey>('path');
  const [offset, setOffset] = useState(0);

  const availableChangeTypes = useMemo(() => {
    const types = new Set<string>();
    files.forEach((f) => types.add(f.change_type));
    return Array.from(types).sort();
  }, [files]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = files.filter((file) => {
      const matchesPath =
        !q ||
        file.file_path.toLowerCase().includes(q) ||
        (file.previous_file_path?.toLowerCase().includes(q) ?? false);
      const matchesType = changeTypeFilter === 'all' || file.change_type === changeTypeFilter;
      return matchesPath && matchesType;
    });

    return [...list].sort((a, b) => {
      if (sortBy === 'change_type') {
        return a.change_type.localeCompare(b.change_type) || a.file_path.localeCompare(b.file_path);
      }
      if (sortBy === 'lines') {
        const deltaA = a.added_lines + a.deleted_lines;
        const deltaB = b.added_lines + b.deleted_lines;
        return deltaB - deltaA || a.file_path.localeCompare(b.file_path);
      }
      return a.file_path.localeCompare(b.file_path);
    });
  }, [files, search, changeTypeFilter, sortBy]);

  const pagedFiles = useMemo(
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
    <Card>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="w-full sm:max-w-xs">
          <SearchInput
            value={search}
            onChange={(val) => {
              setSearch(val);
              setOffset(0);
            }}
            placeholder="Search changed files..."
            ariaLabel="Search changed files"
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Filter by change type"
            value={changeTypeFilter}
            onChange={(e) => {
              setChangeTypeFilter(e.target.value);
              setOffset(0);
            }}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="all">All Change Types</option>
            {availableChangeTypes.map((type) => (
              <option key={type} value={type}>
                {type}
              </option>
            ))}
          </select>

          <select
            aria-label="Sort changed files"
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as SortKey)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="path">Sort by Path</option>
            <option value="change_type">Sort by Change Type</option>
            <option value="lines">Sort by Line Delta</option>
          </select>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="mt-4">
          <EmptyState
            title="No changed files match"
            description="Adjust your search query or change type filter, or check if this analysis detected any file changes."
          />
        </div>
      ) : (
        <div className="mt-4 space-y-2">
          <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800 bg-slate-950/60">
            {pagedFiles.map((file) => {
              const isSelected = selectedFilePath === file.file_path;
              const badgeVariant =
                CHANGE_BADGE_VARIANT[file.change_type.toLowerCase()] ?? 'neutral';
              return (
                <li key={file.file_path}>
                  <button
                    type="button"
                    onClick={() => onSelectFile(file)}
                    className={`flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors ${
                      isSelected
                        ? 'bg-indigo-600/15 ring-1 ring-inset ring-indigo-500/40'
                        : 'hover:bg-slate-900/80'
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <FileCode2 className="h-4 w-4 shrink-0 text-slate-400" />
                        <span className="truncate font-mono text-xs font-medium text-slate-100">
                          {file.file_path}
                        </span>
                      </div>
                      {file.previous_file_path && (
                        <p className="mt-0.5 truncate pl-6 font-mono text-[11px] text-slate-400">
                          Renamed from {file.previous_file_path}
                        </p>
                      )}
                    </div>

                    <div className="flex shrink-0 items-center gap-3">
                      {file.language && (
                        <span className="hidden text-xs text-slate-400 sm:inline">
                          {file.language}
                        </span>
                      )}
                      <span className="font-mono text-xs">
                        <span className="text-emerald-400">+{file.added_lines}</span>{' '}
                        <span className="text-rose-400">-{file.deleted_lines}</span>
                      </span>
                      <Badge label={file.change_type} variant={badgeVariant} />
                    </div>
                  </button>
                </li>
              );
            })}
          </ul>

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
