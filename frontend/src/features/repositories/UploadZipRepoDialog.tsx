import React, { useRef, useState } from 'react';
import { FileArchive, UploadCloud, X } from 'lucide-react';
import { Button } from '../../components/common/Button';
import { IconButton } from '../../components/common/IconButton';
import { repositoryService } from '../../services/repository-service';
import type { ZipRepositoryIngestionResponse } from '../../types/models';

const MAX_ZIP_BYTES = 50 * 1024 * 1024; // 50 MB matching backend MAX_ZIP_UPLOAD_SIZE_MB

export interface UploadZipRepoDialogProps {
  open: boolean;
  onClose: () => void;
  onSuccess: (res: ZipRepositoryIngestionResponse) => void;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export const UploadZipRepoDialog: React.FC<UploadZipRepoDialogProps> = ({
  open,
  onClose,
  onSuccess,
}) => {
  const [name, setName] = useState('');
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  if (!open) return null;

  const validateAndSetFile = (file: File | null) => {
    setError(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    if (!file.name.toLowerCase().endsWith('.zip')) {
      setSelectedFile(null);
      setError('Only .zip archive files are supported.');
      return;
    }
    if (file.size > MAX_ZIP_BYTES) {
      setSelectedFile(null);
      setError(`ZIP file size exceeds the ${formatBytes(MAX_ZIP_BYTES)} limit.`);
      return;
    }
    setSelectedFile(file);
    if (!name.trim()) {
      setName(file.name.replace(/\.zip$/i, ''));
    }
  };

  const handleCancel = () => {
    abortRef.current?.abort();
    setSubmitting(false);
    setProgress(null);
    onClose();
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    const trimmedName = name.trim();
    if (!trimmedName) {
      setError('Repository name is required.');
      return;
    }
    if (!selectedFile) {
      setError('Please select a .zip archive file.');
      return;
    }

    const controller = new AbortController();
    abortRef.current = controller;
    setSubmitting(true);
    setProgress(0);
    setError(null);

    try {
      const res = await repositoryService.uploadZip(
        trimmedName,
        selectedFile,
        (pct) => setProgress(pct),
        controller.signal,
      );
      setName('');
      setSelectedFile(null);
      setProgress(null);
      onSuccess(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'ZIP upload failed.');
    } finally {
      abortRef.current = null;
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="upload-zip-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
    >
      <div className="w-full max-w-md rounded-xl border border-slate-800 bg-slate-900 p-6 shadow-xl">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <FileArchive className="h-4 w-4 text-indigo-400" />
            <h3 id="upload-zip-title" className="text-base font-semibold text-white">
              Upload ZIP Repository
            </h3>
          </div>
          <IconButton label="Close dialog" onClick={handleCancel}>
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
            <label htmlFor="zip-repo-name" className="block text-xs font-medium text-slate-300">
              Repository Name
            </label>
            <input
              id="zip-repo-name"
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. billing-service-v2"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white placeholder:text-slate-500 focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              const f = e.dataTransfer.files?.[0] ?? null;
              validateAndSetFile(f);
            }}
            className={`rounded-xl border-2 border-dashed p-5 text-center transition-colors ${
              dragActive
                ? 'border-indigo-400 bg-indigo-500/10'
                : 'border-slate-700 bg-slate-950/60'
            }`}
          >
            <UploadCloud className="mx-auto h-7 w-7 text-slate-400" />
            <p className="mt-2 text-xs text-slate-300">
              Drag and drop a <code>.zip</code> file here, or choose from disk
            </p>
            <label className="mt-3 inline-block cursor-pointer rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700">
              Choose ZIP File
              <input
                type="file"
                accept=".zip,application/zip"
                aria-label="ZIP archive file"
                className="sr-only"
                onChange={(e) => validateAndSetFile(e.target.files?.[0] ?? null)}
              />
            </label>

            {selectedFile && (
              <div className="mt-3 rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-left text-xs">
                <p className="font-medium text-white">{selectedFile.name}</p>
                <p className="text-slate-400">{formatBytes(selectedFile.size)}</p>
              </div>
            )}
          </div>

          {submitting && progress !== null && (
            <div className="space-y-1">
              <div className="flex justify-between text-xs text-slate-400">
                <span>Uploading archive...</span>
                <span>{progress}%</span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                <div
                  className="h-full bg-indigo-500 transition-all"
                  style={{ width: `${progress}%` }}
                />
              </div>
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" onClick={handleCancel}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" disabled={submitting}>
              {submitting ? 'Uploading...' : 'Upload & Ingest'}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
};
