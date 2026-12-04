import React, { useMemo, useState } from 'react';
import { Check, Copy, Download, RefreshCw, Sparkles } from 'lucide-react';
import { Badge, type BadgeVariant } from '../../components/common/Badge';
import { Button } from '../../components/common/Button';
import { Card } from '../../components/common/Card';
import { SectionHeader } from '../../components/common/PageHeader';
import { EmptyState, SkeletonLoader } from '../../components/feedback/FeedbackStates';
import type { TestCodeArtifact } from '../../types/models';
import { GeneratedCodeValidationPanel } from './GeneratedCodeValidationPanel';

export interface TestCodeGenerationPanelProps {
  artifacts: TestCodeArtifact[];
  selectedCodeId: string | null;
  onSelectArtifact: (artifact: TestCodeArtifact) => void;
  onGenerateTestCode: () => void;
  onRefresh: () => void;
  loading?: boolean;
  generating?: boolean;
}

const CODE_STATUS_VARIANT: Record<string, BadgeVariant> = {
  generated: 'success',
  needs_review: 'warning',
  template_incomplete: 'warning',
  rejected_unsafe: 'error',
};

export const TestCodeGenerationPanel: React.FC<TestCodeGenerationPanelProps> = ({
  artifacts,
  selectedCodeId,
  onSelectArtifact,
  onGenerateTestCode,
  onRefresh,
  loading = false,
  generating = false,
}) => {
  const [statusFilter, setStatusFilter] = useState('all');
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const filtered = useMemo(
    () =>
      artifacts.filter((a) => {
        if (statusFilter !== 'all' && a.status !== statusFilter) return false;
        return true;
      }),
    [artifacts, statusFilter],
  );

  const selectedArtifact = useMemo(
    () =>
      filtered.find((a) => a.generated_code_id === selectedCodeId) ?? filtered[0] ?? null,
    [filtered, selectedCodeId],
  );

  const handleCopy = async (artifact: TestCodeArtifact) => {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(artifact.source_code);
      } else {
        const textarea = document.createElement('textarea');
        textarea.value = artifact.source_code;
        document.body.appendChild(textarea);
        textarea.select();
        document.execCommand('copy');
        document.body.removeChild(textarea);
      }
      setCopiedId(artifact.generated_code_id);
      setTimeout(() => setCopiedId(null), 2000);
    } catch {
      setCopiedId(null);
    }
  };

  const handleDownload = (artifact: TestCodeArtifact) => {
    const blob = new Blob([artifact.source_code], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = artifact.file_name || `${artifact.generated_code_id}.py`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  if (loading) {
    return (
      <Card>
        <SkeletonLoader lines={5} />
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <SectionHeader
            title={`Generated Test Code (${artifacts.length})`}
            subtitle="Read-only generated pytest artifacts. Code is never executed automatically."
          />
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter generated code by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200 focus:border-indigo-500 focus:outline-none"
            >
              <option value="all">All Statuses</option>
              <option value="generated">generated</option>
              <option value="needs_review">needs_review</option>
              <option value="template_incomplete">template_incomplete</option>
              <option value="rejected_unsafe">rejected_unsafe</option>
            </select>
            <Button variant="secondary" disabled={generating} onClick={onRefresh}>
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh Code
            </Button>
            <Button variant="primary" disabled={generating} onClick={onGenerateTestCode}>
              <Sparkles className="h-3.5 w-3.5" />
              {generating ? 'Generating Code...' : 'Generate Test Code'}
            </Button>
          </div>
        </div>

        {filtered.length === 0 ? (
          <EmptyState
            title="No generated test code artifacts"
            description="Generate test code from persisted test cases or adjust your status filter."
          />
        ) : (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <ul className="divide-y divide-slate-800 rounded-lg border border-slate-800 bg-slate-950/60 lg:col-span-4">
              {filtered.map((artifact) => {
                const isSelected =
                  selectedArtifact?.generated_code_id === artifact.generated_code_id;
                return (
                  <li key={artifact.generated_code_id}>
                    <button
                      type="button"
                      onClick={() => onSelectArtifact(artifact)}
                      className={`w-full space-y-1.5 px-3 py-3 text-left transition-colors ${
                        isSelected
                          ? 'bg-indigo-600/15 ring-1 ring-inset ring-indigo-500/40'
                          : 'hover:bg-slate-900/80'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-mono text-xs font-medium text-white">
                          {artifact.file_name}
                        </span>
                        <Badge
                          label={artifact.status}
                          variant={CODE_STATUS_VARIANT[artifact.status] ?? 'neutral'}
                        />
                      </div>
                      <p className="font-mono text-[11px] text-slate-400">
                        {artifact.generated_code_id} · {artifact.test_case_id}
                      </p>
                      <p className="text-[11px] text-slate-400">
                        {artifact.language} · {artifact.framework}
                      </p>
                    </button>
                  </li>
                );
              })}
            </ul>

            <div className="space-y-4 lg:col-span-8">
              {selectedArtifact && (
                <>
                  <div className="rounded-lg border border-slate-800 bg-slate-950">
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-4 py-2.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-white">
                          {selectedArtifact.file_name}
                        </span>
                        <Badge
                          label={`${selectedArtifact.language} / ${selectedArtifact.framework}`}
                          variant="info"
                        />
                        <Badge
                          label={selectedArtifact.generation_mode}
                          variant="neutral"
                        />
                      </div>
                      <div className="flex items-center gap-2">
                        <Button
                          variant="secondary"
                          onClick={() => void handleCopy(selectedArtifact)}
                        >
                          {copiedId === selectedArtifact.generated_code_id ? (
                            <>
                              <Check className="h-3.5 w-3.5 text-emerald-400" />
                              Copied
                            </>
                          ) : (
                            <>
                              <Copy className="h-3.5 w-3.5" />
                              Copy Code
                            </>
                          )}
                        </Button>
                        <Button
                          variant="secondary"
                          onClick={() => handleDownload(selectedArtifact)}
                        >
                          <Download className="h-3.5 w-3.5" />
                          Download
                        </Button>
                      </div>
                    </div>

                    <pre className="max-h-[420px] overflow-auto p-4 font-mono text-xs text-slate-200">
                      <code>{selectedArtifact.source_code}</code>
                    </pre>
                  </div>

                  <GeneratedCodeValidationPanel artifact={selectedArtifact} />
                </>
              )}
            </div>
          </div>
        )}
      </Card>
    </div>
  );
};
