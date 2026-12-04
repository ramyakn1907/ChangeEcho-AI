import React, { useEffect, useState } from 'react';
import { Loader2, Sparkles, X } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { analysisService } from '../../services/analysis-service';
import type { AnalyzeChangesRequest, DiffAnalysisResponse, Repository } from '../../types/models';

export interface AnalyzeChangesDialogProps {
  open: boolean;
  repository: Repository | null;
  onClose: () => void;
  onSuccess: (response: DiffAnalysisResponse) => void;
}

export const AnalyzeChangesDialog: React.FC<AnalyzeChangesDialogProps> = ({
  open,
  repository,
  onClose,
  onSuccess,
}) => {
  const [baseCommit, setBaseCommit] = useState('');
  const [targetCommit, setTargetCommit] = useState('HEAD');
  const [baselineRepoId, setBaselineRepoId] = useState('');
  const [includeUnchanged, setIncludeUnchanged] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setBaseCommit('');
      setTargetCommit('HEAD');
      setBaselineRepoId('');
      setIncludeUnchanged(false);
      setError(null);
    }
  }, [open, repository?.id]);

  if (!open || !repository) return null;

  const isZip = repository.source_type === 'zip';

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;

    const payload: AnalyzeChangesRequest = {
      include_unchanged: includeUnchanged,
    };

    if (isZip) {
      const trimmedBaseline = baselineRepoId.trim();
      if (trimmedBaseline) {
        const parsed = Number(trimmedBaseline);
        if (!Number.isInteger(parsed) || parsed <= 0) {
          setError('Baseline repository ID must be a positive integer.');
          return;
        }
        payload.baseline_repository_id = parsed;
      }
    } else {
      if (baseCommit.trim()) {
        payload.base_commit = baseCommit.trim();
      }
      if (targetCommit.trim()) {
        payload.target_commit = targetCommit.trim();
      }
    }

    setSubmitting(true);
    setError(null);
    try {
      const response = await analysisService.analyzeChanges(repository.id, payload);
      onSuccess(response);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to start change analysis.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="analyze-changes-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-4"
    >
      <div className="w-full max-w-lg rounded-xl border border-slate-800 bg-slate-900 p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-300">
              <Sparkles className="h-4 w-4" />
            </div>
            <div>
              <h3 id="analyze-changes-title" className="text-base font-semibold text-white">
                Analyze Repository Changes
              </h3>
              <p className="text-xs text-slate-400">
                Repository: <span className="font-medium text-slate-200">{repository.name}</span> (
                {repository.source_type})
              </p>
            </div>
          </div>
          <button
            type="button"
            aria-label="Close dialog"
            disabled={submitting}
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-200 disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          {!isZip ? (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="analyze-base-commit"
                  className="block text-xs font-medium text-slate-300"
                >
                  Base Commit (optional)
                </label>
                <input
                  id="analyze-base-commit"
                  type="text"
                  value={baseCommit}
                  onChange={(e) => setBaseCommit(e.target.value)}
                  placeholder="Defaults to target~1"
                  disabled={submitting}
                  className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                />
              </div>
              <div>
                <label
                  htmlFor="analyze-target-commit"
                  className="block text-xs font-medium text-slate-300"
                >
                  Target Commit
                </label>
                <input
                  id="analyze-target-commit"
                  type="text"
                  value={targetCommit}
                  onChange={(e) => setTargetCommit(e.target.value)}
                  placeholder="HEAD"
                  disabled={submitting}
                  className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
                />
              </div>
            </div>
          ) : (
            <div>
              <label
                htmlFor="analyze-baseline-repo-id"
                className="block text-xs font-medium text-slate-300"
              >
                Baseline ZIP Repository ID (optional)
              </label>
              <input
                id="analyze-baseline-repo-id"
                type="text"
                inputMode="numeric"
                value={baselineRepoId}
                onChange={(e) => setBaselineRepoId(e.target.value)}
                placeholder="Leave blank to use repository baseline snapshot"
                disabled={submitting}
                className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-indigo-500 focus:outline-none"
              />
            </div>
          )}

          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={includeUnchanged}
              onChange={(e) => setIncludeUnchanged(e.target.checked)}
              disabled={submitting}
              className="h-4 w-4 rounded border-slate-700 bg-slate-950 text-indigo-500 focus:ring-indigo-500"
            />
            Include unchanged files in response
          </label>

          {error && (
            <div
              role="alert"
              className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
            >
              {error}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" disabled={submitting} onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" disabled={submitting}>
              {submitting ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Starting Analysis...
                </>
              ) : (
                <>
                  <Sparkles className="h-3.5 w-3.5" />
                  Start Analysis
                </>
              )}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
};
