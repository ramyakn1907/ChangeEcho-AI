import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Box,
  FileCode2,
  GitBranch,
  Network,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { fetchHealth, type HealthStatus } from './api/client';
import { StatusBadge } from './components/StatusBadge';

type NavSection = 'overview' | 'repositories' | 'graph' | 'tests' | 'reports';

const NAV_ITEMS: { id: NavSection; label: string; icon: typeof Activity }[] = [
  { id: 'overview', label: 'Overview', icon: Activity },
  { id: 'repositories', label: 'Repository Input', icon: GitBranch },
  { id: 'graph', label: 'Dependency Graph', icon: Network },
  { id: 'tests', label: 'Impact & Tests', icon: Sparkles },
  { id: 'reports', label: 'Evidence Reports', icon: ShieldCheck },
];

export function App() {
  const [activeSection, setActiveSection] = useState<NavSection>('overview');
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const loadHealth = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchHealth();
      setHealth(data);
    } catch (err) {
      setHealth(null);
      setError(err instanceof Error ? err.message : 'Unable to reach backend API');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadHealth();
  }, [loadHealth]);

  const backendVariant = loading
    ? 'neutral'
    : health?.status === 'ok'
      ? 'success'
      : health
        ? 'warning'
        : 'error';

  const backendLabel = loading
    ? 'Checking API...'
    : health?.status === 'ok'
      ? 'Backend Connected'
      : health
        ? 'Backend Degraded'
        : 'Backend Offline';

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      <header className="border-b border-slate-800/80 bg-slate-900/60 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-500/20 border border-indigo-400/30 text-indigo-300">
              <FileCode2 className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-semibold tracking-tight text-white">
                {import.meta.env.VITE_APP_TITLE || 'ChangeEcho AI'}
              </h1>
              <p className="text-xs text-slate-400">
                Change Impact Analysis &amp; Regression Intelligence
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <StatusBadge label={backendLabel} variant={backendVariant} />
            <button
              type="button"
              onClick={() => void loadHealth()}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800 disabled:opacity-50 transition-colors cursor-pointer"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>
        </div>
      </header>

      <div className="mx-auto flex w-full max-w-7xl flex-1 gap-6 px-6 py-6">
        <aside className="w-56 shrink-0">
          <nav className="space-y-1">
            {NAV_ITEMS.map(({ id, label, icon: Icon }) => {
              const isActive = activeSection === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => setActiveSection(id)}
                  className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors cursor-pointer ${
                    isActive
                      ? 'bg-indigo-500/15 text-indigo-300 border border-indigo-500/30'
                      : 'text-slate-400 hover:bg-slate-900 hover:text-slate-200 border border-transparent'
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  {label}
                </button>
              );
            })}
          </nav>
        </aside>

        <main className="flex-1 space-y-6">
          <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-6">
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 className="text-lg font-semibold text-white">
                  {NAV_ITEMS.find((item) => item.id === activeSection)?.label}
                </h2>
                <p className="mt-1 text-sm text-slate-400">
                  Monorepo application shell initialized. Select a module or verify backend
                  connectivity below.
                </p>
              </div>
              <StatusBadge
                label={health?.environment ? `env: ${health.environment}` : 'env: local'}
                variant="neutral"
              />
            </div>

            {error && (
              <div className="mt-4 rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
                {error} — Make sure the FastAPI backend is running on port 8000.
              </div>
            )}

            <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
                <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
                  API Service
                </p>
                <p className="mt-2 text-sm font-semibold text-white">
                  {health?.service ?? 'Unavailable'}
                </p>
                <p className="mt-1 text-xs text-slate-400">FastAPI /api/v1/health</p>
              </div>

              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
                <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
                  Database
                </p>
                <p className="mt-2 text-sm font-semibold text-white capitalize">
                  {health?.database ?? 'Unknown'}
                </p>
                <p className="mt-1 text-xs text-slate-400">SQLAlchemy + SQLite</p>
              </div>

              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
                <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
                  LLM Adapter
                </p>
                <p className="mt-2 text-sm font-semibold text-white uppercase">
                  {health?.llm_provider ?? 'Unconfigured'}
                </p>
                <p className="mt-1 text-xs text-slate-400">Replaceable provider interface</p>
              </div>

              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
                <p className="text-xs font-medium uppercase tracking-wider text-slate-400">
                  Sandbox Runner
                </p>
                <p className="mt-2 flex items-center gap-1.5 text-sm font-semibold text-white">
                  <Box className="h-4 w-4 text-indigo-400" />
                  Docker Isolated
                </p>
                <p className="mt-1 text-xs text-slate-400">pytest execution container</p>
              </div>
            </div>
          </section>

          <section className="rounded-xl border border-dashed border-slate-800 bg-slate-900/30 p-8 text-center">
            <p className="text-sm font-medium text-slate-300">
              {activeSection === 'overview' &&
                'Core workspace ready. Connect a GitHub repository or upload a ZIP archive to begin building analysis pipelines.'}
              {activeSection === 'repositories' &&
                'Repository Ingestion Module — GitHub URL & ZIP archive upload workflows will live here.'}
              {activeSection === 'graph' &&
                'AST & NetworkX Dependency Graph — Interactive component impact visualization will live here.'}
              {activeSection === 'tests' &&
                'AI Impact Assessment & Regression Test Generator — LLM-assisted test recommendations will live here.'}
              {activeSection === 'reports' &&
                'Evidence-Backed Reports — Sandbox pytest execution logs and impact summaries will live here.'}
            </p>
          </section>
        </main>
      </div>
    </div>
  );
}

export default App;
