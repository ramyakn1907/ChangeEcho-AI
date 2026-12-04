import React, { useState } from 'react';
import { GitBranch, X } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { IconButton } from '../../components/common/IconButton';
import { repositoryService } from '../../services/repository-service';
import type { Repository } from '../../types/models';

const GITHUB_URL_RE = /^https:\/\/github\.com\/[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+(?:\.git)?\/?$/i;

export interface AddGitHubRepoDialogProps {
  open: boolean;
  onClose: () => void;
  onSuccess: (repo: Repository) => void;
}

export const AddGitHubRepoDialog: React.FC<AddGitHubRepoDialogProps> = ({
  open,
  onClose,
  onSuccess,
}) => {
  const [name, setName] = useState('');
  const [url, setUrl] = useState('');
  const [branch, setBranch] = useState('main');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;

    const trimmedName = name.trim();
    const trimmedUrl = url.trim();
    const trimmedBranch = branch.trim() || 'main';

    if (!trimmedName) {
      setError('Repository name is required.');
      return;
    }
    if (!trimmedUrl || !GITHUB_URL_RE.test(trimmedUrl)) {
      setError('Please enter a valid GitHub repository URL (https://github.com/owner/repo).');
      return;
    }

    setSubmitting(true);
    setError(null);
    try {
      const created = await repositoryService.createGitHubRepository({
        name: trimmedName,
        repository_url: trimmedUrl,
        default_branch: trimmedBranch,
      });
      setName('');
      setUrl('');
      setBranch('main');
      onSuccess(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to register GitHub repository.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="add-github-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
    >
      <div className="w-full max-w-md rounded-xl border border-slate-800 bg-slate-900 p-6 shadow-xl">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <GitBranch className="h-4 w-4 text-indigo-400" />
            <h3 id="add-github-title" className="text-base font-semibold text-white">
              Add GitHub Repository
            </h3>
          </div>
          <IconButton label="Close dialog" onClick={onClose} disabled={submitting}>
            <X className="h-4 w-4" />
          </IconButton>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-4" noValidate>
          {error && (
            <div
              role="alert"
              className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
            >
              {error}
            </div>
          )}

          <div>
            <label htmlFor="gh-repo-name" className="block text-xs font-medium text-slate-300">
              Repository Name
            </label>
            <input
              id="gh-repo-name"
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. changeecho-ai"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="gh-repo-url" className="block text-xs font-medium text-slate-300">
              GitHub Repository URL
            </label>
            <input
              id="gh-repo-url"
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://github.com/owner/repository"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="gh-repo-branch" className="block text-xs font-medium text-slate-300">
              Default Branch
            </label>
            <input
              id="gh-repo-branch"
              type="text"
              value={branch}
              onChange={(e) => setBranch(e.target.value)}
              placeholder="main"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={onClose} disabled={submitting}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" disabled={submitting}>
              {submitting ? 'Registering...' : 'Register Repository'}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
};
