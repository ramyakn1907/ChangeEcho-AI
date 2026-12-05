import React, { useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  Bell,
  FileCode2,
  FlaskConical,
  GitBranch,
  Menu,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  PlayCircle,
  ShieldCheck,
  Sparkles,
  User,
  X,
} from 'lucide-react';
import { IconButton } from '../common/IconButton';
import { StatusIndicator } from '../common/StatusIndicator';
import { Tooltip } from '../common/Tooltip';
import { SearchInput } from '../forms/SearchInput';

interface NavItem {
  to: string;
  label: string;
  icon: typeof Activity;
  end?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { to: '/', label: 'Overview', icon: Activity, end: true },
  { to: '/repositories', label: 'Repositories', icon: GitBranch },
  { to: '/analysis/1/dependencies', label: 'Dependency Graph', icon: Network },
  { to: '/analysis/1/impact', label: 'Impact Analysis', icon: Sparkles },
  { to: '/analysis/1/tests', label: 'Test Discovery', icon: FlaskConical },
  { to: '/analysis/1/executions', label: 'Test Execution', icon: PlayCircle },
  { to: '/analytics', label: 'Execution Analytics', icon: BarChart3 },
  { to: '/evidence', label: 'Evidence Reports', icon: ShieldCheck },
];

function resolvePageTitle(pathname: string): string {
  if (pathname === '/') return 'Overview';
  if (pathname.startsWith('/repositories/')) return 'Repository Details';
  if (pathname === '/repositories') return 'Repositories';
  if (pathname.includes('/dependencies')) return 'Dependency Graph';
  if (pathname.includes('/impact')) return 'Impact Analysis';
  if (pathname.includes('/tests')) return 'Test Discovery & Prioritization';
  if (pathname.includes('/executions')) return 'Test Execution';
  if (pathname.includes('/report')) return 'Analysis Report';
  if (pathname.startsWith('/analysis/')) return 'Analysis Overview';
  if (pathname === '/analytics') return 'Execution Analytics';
  if (pathname === '/evidence') return 'Evidence Reports';
  return 'Not Found';
}

export interface AppLayoutProps {
  backendLabel?: string;
  backendVariant?: 'success' | 'warning' | 'error' | 'neutral';
}

export const AppLayout: React.FC<AppLayoutProps> = ({
  backendLabel = 'API Ready',
  backendVariant = 'neutral',
}) => {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [globalSearch, setGlobalSearch] = useState('');
  const location = useLocation();
  const pageTitle = resolvePageTitle(location.pathname);

  const renderNavLinks = (isCollapsed: boolean, onNavigate?: () => void) => (
    <nav aria-label="Primary navigation" className="space-y-1">
      {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          onClick={onNavigate}
          aria-label={label}
          className={({ isActive }) =>
            `flex items-center gap-2.5 rounded-lg border px-3 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-400 ${
              isActive
                ? 'border-indigo-500/30 bg-indigo-500/15 text-indigo-300'
                : 'border-transparent text-slate-400 hover:bg-slate-900 hover:text-slate-200'
            } ${isCollapsed ? 'justify-center px-2' : ''}`
          }
        >
          {isCollapsed ? (
            <Tooltip content={label}>
              <Icon className="h-4 w-4 shrink-0" />
            </Tooltip>
          ) : (
            <>
              <Icon className="h-4 w-4 shrink-0" />
              <span className="truncate">{label}</span>
            </>
          )}
        </NavLink>
      ))}
    </nav>
  );

  return (
    <div className="flex min-h-screen flex-col bg-slate-950 text-slate-100">
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-slate-900/80 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <IconButton
              label="Open mobile navigation"
              className="lg:hidden"
              onClick={() => setMobileOpen(true)}
            >
              <Menu className="h-4 w-4" />
            </IconButton>
            <IconButton
              label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              className="hidden lg:inline-flex"
              onClick={() => setCollapsed((prev) => !prev)}
            >
              {collapsed ? (
                <PanelLeftOpen className="h-4 w-4" />
              ) : (
                <PanelLeftClose className="h-4 w-4" />
              )}
            </IconButton>

            <div className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-indigo-400/30 bg-indigo-500/20 text-indigo-300">
                <FileCode2 className="h-4 w-4" />
              </div>
              <div>
                <h1 className="text-sm font-semibold tracking-tight text-white">
                  {import.meta.env.VITE_APP_TITLE || 'ChangeEcho AI'}
                </h1>
                <p className="text-xs text-slate-400" data-testid="header-breadcrumb">
                  {pageTitle}
                </p>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <SearchInput
              value={globalSearch}
              onChange={setGlobalSearch}
              placeholder="Search repositories, analyses..."
              ariaLabel="Global search"
              className="hidden w-56 md:block"
            />
            <StatusIndicator label={backendLabel} variant={backendVariant} />
            <IconButton label="Notifications">
              <Bell className="h-4 w-4" />
            </IconButton>
            <IconButton label="User menu">
              <User className="h-4 w-4" />
            </IconButton>
          </div>
        </div>
      </header>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/70"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside
            aria-label="Mobile navigation"
            className="relative z-50 flex w-64 flex-col border-r border-slate-800 bg-slate-950 p-4"
          >
            <div className="mb-4 flex items-center justify-between">
              <span className="text-sm font-semibold text-white">ChangeEcho AI</span>
              <IconButton label="Close mobile navigation" onClick={() => setMobileOpen(false)}>
                <X className="h-4 w-4" />
              </IconButton>
            </div>
            {renderNavLinks(false, () => setMobileOpen(false))}
          </aside>
        </div>
      )}

      <div className="mx-auto flex w-full max-w-7xl flex-1 gap-6 px-4 py-6 sm:px-6">
        <aside
          aria-label="Desktop sidebar"
          data-collapsed={collapsed ? 'true' : 'false'}
          className={`hidden shrink-0 transition-all lg:block ${collapsed ? 'w-14' : 'w-56'}`}
        >
          {renderNavLinks(collapsed)}
        </aside>

        <main className="min-w-0 flex-1 space-y-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
};
