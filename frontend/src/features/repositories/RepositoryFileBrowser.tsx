import React, { useMemo, useState } from 'react';
import { FileCode, Folder } from 'lucide-react';
import { Pagination } from '../../components/common/Pagination';
import { EmptyState, ErrorState } from '../../components/feedback/FeedbackStates';
import { SearchInput } from '../../components/forms/SearchInput';
import type { DiscoveredFile } from '../../types/models';

export interface RepositoryFileBrowserProps {
  files: DiscoveredFile[];
  error?: string | null;
  pageSize?: number;
}

export const RepositoryFileBrowser: React.FC<RepositoryFileBrowserProps> = ({
  files,
  error = null,
  pageSize = 25,
}) => {
  const [search, setSearch] = useState('');
  const [extensionFilter, setExtensionFilter] = useState('ALL');
  const [offset, setOffset] = useState(0);

  const extensions = useMemo(() => {
    const set = new Set<string>();
    files.forEach((f) => {
      if (f.extension) set.add(f.extension);
    });
    return Array.from(set).sort();
  }, [files]);

  const filtered = useMemo(() => {
    return files.filter((f) => {
      const matchesSearch = f.relative_path.toLowerCase().includes(search.toLowerCase());
      const matchesExt = extensionFilter === 'ALL' || f.extension === extensionFilter;
      return matchesSearch && matchesExt;
    });
  }, [files, search, extensionFilter]);

  const paged = filtered.slice(offset, offset + pageSize);

  if (error) {
    return <ErrorState title="Unable to load repository files" message={error} />;
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-1 flex-wrap items-center gap-2">
          <SearchInput
            value={search}
            onChange={(v) => {
              setSearch(v);
              setOffset(0);
            }}
            placeholder="Search file paths..."
            ariaLabel="Search file paths"
            className="w-full sm:w-64"
          />
          <select
            aria-label="Filter by extension"
            value={extensionFilter}
            onChange={(e) => {
              setExtensionFilter(e.target.value);
              setOffset(0);
            }}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
          >
            <option value="ALL">All extensions</option>
            {extensions.map((ext) => (
              <option key={ext} value={ext}>
                {ext}
              </option>
            ))}
          </select>
        </div>
        <span className="text-xs text-slate-400">{filtered.length} file(s)</span>
      </div>

      {filtered.length === 0 ? (
        <EmptyState
          title="No files found"
          description="No discovered repository files match your current search or extension filter."
        />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 uppercase text-slate-400">
                <th className="py-2 pr-4">File Path</th>
                <th className="py-2 pr-4">Language</th>
                <th className="py-2 pr-4">Extension</th>
                <th className="py-2 text-right">Size</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {paged.map((file) => {
                const hasFolder = file.relative_path.includes('/');
                return (
                  <tr key={file.relative_path} className="text-slate-200">
                    <td className="py-2 pr-4 font-mono">
                      <span className="inline-flex items-center gap-1.5">
                        {hasFolder ? (
                          <Folder className="h-3.5 w-3.5 shrink-0 text-slate-500" />
                        ) : (
                          <FileCode className="h-3.5 w-3.5 shrink-0 text-indigo-400" />
                        )}
                        {file.relative_path}
                      </span>
                    </td>
                    <td className="py-2 pr-4 text-slate-400">{file.language || '—'}</td>
                    <td className="py-2 pr-4 text-slate-400">{file.extension || '—'}</td>
                    <td className="py-2 text-right text-slate-400">{file.size_bytes} B</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {filtered.length > pageSize && (
        <Pagination
          total={filtered.length}
          limit={pageSize}
          offset={offset}
          onPageChange={setOffset}
        />
      )}
    </div>
  );
};
