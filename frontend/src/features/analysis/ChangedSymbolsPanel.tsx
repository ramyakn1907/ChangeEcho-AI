import React, { useMemo, useState } from 'react';
import { Code2 } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Card } from '../../components/common/Card';
import { SearchInput } from '../../components/forms/SearchInput';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { ChangedSymbol, FileChange } from '../../types/models';

export interface ChangedSymbolsPanelProps {
  files: FileChange[];
  loading?: boolean;
}

interface FlattenedSymbol extends ChangedSymbol {
  file_path: string;
}

const SYMBOL_BADGE_VARIANT: Record<string, BadgeVariant> = {
  added: 'success',
  modified: 'warning',
  deleted: 'error',
};

function formatLineRange(start?: number | null, end?: number | null): string | null {
  if (start == null && end == null) return null;
  if (start != null && end != null && start !== end) return `L${start}–L${end}`;
  return `L${start ?? end}`;
}

export const ChangedSymbolsPanel: React.FC<ChangedSymbolsPanelProps> = ({
  files,
  loading = false,
}) => {
  const [search, setSearch] = useState('');
  const [changeFilter, setChangeFilter] = useState('all');

  const allSymbols = useMemo<FlattenedSymbol[]>(() => {
    const items: FlattenedSymbol[] = [];
    for (const file of files) {
      for (const sym of file.symbols ?? []) {
        items.push({ ...sym, file_path: file.file_path });
      }
    }
    return items;
  }, [files]);

  const availableChangeTypes = useMemo(() => {
    const set = new Set<string>();
    allSymbols.forEach((s) => set.add(s.symbol_change_type));
    return Array.from(set).sort();
  }, [allSymbols]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return allSymbols.filter((sym) => {
      const matchesQuery =
        !q ||
        sym.symbol_name.toLowerCase().includes(q) ||
        sym.qualified_name.toLowerCase().includes(q) ||
        sym.file_path.toLowerCase().includes(q) ||
        sym.symbol_type.toLowerCase().includes(q);
      const matchesType = changeFilter === 'all' || sym.symbol_change_type === changeFilter;
      return matchesQuery && matchesType;
    });
  }, [allSymbols, search, changeFilter]);

  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={4} />
      </Card>
    );
  }

  return (
    <Card>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="w-full sm:max-w-xs">
          <SearchInput
            value={search}
            onChange={setSearch}
            placeholder="Search symbols or files..."
            ariaLabel="Search changed symbols"
          />
        </div>
        <select
          aria-label="Filter symbols by change type"
          value={changeFilter}
          onChange={(e) => setChangeFilter(e.target.value)}
          className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
        >
          <option value="all">All Symbol Changes</option>
          {availableChangeTypes.map((type) => (
            <option key={type} value={type}>
              {type}
            </option>
          ))}
        </select>
      </div>

      {filtered.length === 0 ? (
        <div className="mt-4">
          <EmptyState
            title="No changed symbols detected"
            description="No AST symbol changes match the current filter or were reported by the backend."
          />
        </div>
      ) : (
        <div className="mt-4 overflow-x-auto rounded-lg border border-slate-800">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900/90 text-slate-400">
              <tr>
                <th className="px-4 py-2.5 font-medium">Symbol</th>
                <th className="px-4 py-2.5 font-medium">Type</th>
                <th className="px-4 py-2.5 font-medium">File</th>
                <th className="px-4 py-2.5 font-medium">Change</th>
                <th className="px-4 py-2.5 font-medium">Lines</th>
                <th className="px-4 py-2.5 font-medium">Signature</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800 bg-slate-950/50 text-slate-200">
              {filtered.map((sym, idx) => {
                const currentRange = formatLineRange(sym.start_line, sym.end_line);
                const oldRange = formatLineRange(sym.old_start_line, sym.old_end_line);
                const badgeVariant =
                  SYMBOL_BADGE_VARIANT[sym.symbol_change_type.toLowerCase()] ?? 'neutral';

                return (
                  <tr
                    key={`${sym.file_path}-${sym.qualified_name}-${idx}`}
                    className="hover:bg-slate-900/60"
                  >
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <Code2 className="h-3.5 w-3.5 shrink-0 text-indigo-300" />
                        <span className="font-mono font-medium text-white">
                          {sym.symbol_name}
                        </span>
                      </div>
                      {sym.qualified_name !== sym.symbol_name && (
                        <p className="mt-0.5 pl-5 font-mono text-[11px] text-slate-400">
                          {sym.qualified_name}
                        </p>
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-300">{sym.symbol_type}</td>
                    <td className="px-4 py-3 font-mono text-slate-300">{sym.file_path}</td>
                    <td className="px-4 py-3">
                      <Badge label={sym.symbol_change_type} variant={badgeVariant} />
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-300">
                      {currentRange ?? oldRange ?? '—'}
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-slate-300">
                      {sym.old_signature || sym.new_signature ? (
                        <div className="space-y-1">
                          {sym.old_signature && (
                            <div className="text-rose-300">- {sym.old_signature}</div>
                          )}
                          {sym.new_signature && (
                            <div className="text-emerald-300">+ {sym.new_signature}</div>
                          )}
                        </div>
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
      )}
    </Card>
  );
};
