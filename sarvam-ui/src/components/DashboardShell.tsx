import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { apiFetch } from '../lib/api';
import { BrandWordmark, NavMenuIcon } from './SarvamPrimitives';
import { ErrorBoundary } from './ui/ErrorBoundary';

export interface DashboardNavItem {
  id: string;
  label: string;
  iconKey: string;
  badge?: number | string;
}

interface DashboardShellProps {
  roleLabel: 'Client Portal' | 'Superadmin';
  clientId?: string;
  workspaceName: string;
  workspaceSub: string;
  breadcrumbSection: string;
  navItems: DashboardNavItem[];
  activeNavId: string;
  onSelectNav: (id: string) => void;
  workspaceSwitcher?: React.ReactNode;
  searchQuery?: string;
  onSearchChange?: (q: string) => void;
  searchPlaceholder?: string;
  isFallback?: boolean;
  actions?: React.ReactNode;
  children: React.ReactNode;
}

export function DashboardShell({
  roleLabel,
  clientId,
  workspaceName,
  workspaceSub,
  breadcrumbSection,
  navItems,
  activeNavId,
  onSelectNav,
  workspaceSwitcher,
  searchQuery,
  onSearchChange,
  searchPlaceholder = 'Search callers, phone, bookings...',
  isFallback,
  actions,
  children,
}: DashboardShellProps) {
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [mobileSearchOpen, setMobileSearchOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [logoutError, setLogoutError] = useState<string | null>(null);
  const { authMe, refreshAuth } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    if (!authMe) return;
    const nextEncoded = encodeURIComponent(`${location.pathname}${location.search}`);
    if (authMe.auth_mode === 'enforced' && !authMe.authenticated) {
      navigate(`/login?next=${nextEncoded}`);
      return;
    }
    if (authMe.user && authMe.user.global_role !== 'superadmin' && !authMe.user.phone_verified) {
      navigate(`/verify-mobile?next=${nextEncoded}`);
      return;
    }
    if (roleLabel === 'Superadmin' && authMe.authenticated && authMe.user?.global_role !== 'superadmin') {
      navigate('/client');
    }
  }, [authMe, location.pathname, location.search, navigate, roleLabel]);

  useEffect(() => {
    if (!mobileSidebarOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMobileSidebarOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mobileSidebarOpen]);

  const handleLogout = async () => {
    if (signingOut) return;
    setSigningOut(true);
    setLogoutError(null);
    try {
      await apiFetch('/api/v1/auth/logout', { method: 'POST' });
      await refreshAuth();
      navigate('/login');
    } catch (err) {
      setLogoutError(err instanceof Error ? err.message : 'Unable to sign out.');
    } finally {
      setSigningOut(false);
    }
  };

  const sidebarBody = (
    <div className="flex flex-col h-full bg-white border-r border-portal-border">
      {/* Brand + Role Header */}
      <div className="h-14 px-4 border-b border-portal-border flex items-center justify-between shrink-0">
        <Link to="/" className="flex items-center gap-2">
          <BrandWordmark />
        </Link>
        <span className="font-matter-semi-mono text-[10px] uppercase px-2 py-0.5 rounded-md bg-sr-indigo-50 text-sr-indigo-800 border border-sr-indigo-200/70">
          {roleLabel === 'Superadmin' ? 'Admin' : 'Portal'}
        </span>
      </div>

      {/* Workspace Card */}
      <div className="p-3 border-b border-portal-border bg-portal-surface space-y-2">
        <div className="px-2">
          <p className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
            {roleLabel}
          </p>
          <p className="font-matter font-semibold text-sm text-tx truncate mt-0.5">{workspaceName}</p>
          <p className="font-matter text-[11px] text-tx-tertiary truncate">{workspaceSub}</p>
        </div>
        {workspaceSwitcher && <div>{workspaceSwitcher}</div>}
      </div>

      {/* Primary Navigation */}
      <nav className="flex-1 overflow-y-auto p-3 space-y-1" aria-label={`${roleLabel} sections`}>
        <p className="px-2.5 pt-1 pb-1.5 font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
          Workspace
        </p>
        {navItems.map((item) => {
          const active = item.id === activeNavId;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                onSelectNav(item.id);
                setMobileSidebarOpen(false);
              }}
              className={`w-full flex items-center justify-between gap-2.5 px-2.5 py-2 rounded-lg text-[13px] font-matter transition-colors cursor-pointer ${
                active
                  ? 'bg-sr-indigo-50 text-sr-indigo-900 font-medium border border-sr-indigo-200/70'
                  : 'text-tx-secondary hover:text-tx hover:bg-portal-bg border border-transparent'
              }`}
            >
              <span className="flex items-center gap-2.5 min-w-0">
                <NavMenuIcon
                  iconKey={item.iconKey}
                  className={`w-4 h-4 shrink-0 ${active ? 'text-sr-indigo-700' : 'text-tx-tertiary'}`}
                />
                <span className="truncate">{item.label}</span>
              </span>
              {item.badge !== undefined && (
                <span
                  className={`font-matter-semi-mono text-[11px] px-1.5 py-0.5 rounded-md tabular-nums ${
                    active ? 'bg-white text-sr-indigo-800' : 'bg-portal-subtle text-tx-tertiary'
                  }`}
                >
                  {item.badge}
                </span>
              )}
            </button>
          );
        })}

        <div className="pt-4 mt-4 border-t border-portal-subtle space-y-1">
          <p className="px-2.5 pb-1 font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
            Workspace Tools
          </p>
          {(clientId || authMe?.user?.default_client_id) && (
            <Link
              to={`/client/${clientId || authMe?.user?.default_client_id}`}
              onClick={() => setMobileSidebarOpen(false)}
              className={`flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg text-[12.5px] font-matter ${
                roleLabel === 'Client Portal'
                  ? 'text-sr-indigo-800 font-medium bg-sr-indigo-50/40'
                  : 'text-tx-secondary hover:bg-portal-bg hover:text-tx'
              }`}
            >
              <NavMenuIcon iconKey="calendar" className="w-3.5 h-3.5" />
              <span>Client Portal</span>
            </Link>
          )}
          {roleLabel === 'Superadmin' && (
            <Link
              to="/admin"
              onClick={() => setMobileSidebarOpen(false)}
              className="flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg text-[12.5px] font-matter text-sr-indigo-800 font-medium bg-sr-indigo-50/40"
            >
              <NavMenuIcon iconKey="server" className="w-3.5 h-3.5" />
              <span>Superadmin Console</span>
            </Link>
          )}
          {(clientId || authMe?.user?.default_client_id) && (
            <>
              <Link
                to={`/demo/${clientId || authMe?.user?.default_client_id}`}
                className="flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg text-[12.5px] font-matter text-tx-secondary hover:bg-portal-bg hover:text-tx"
              >
                <NavMenuIcon iconKey="voice" className="w-3.5 h-3.5" />
                <span>Voice Sandbox ↗</span>
              </Link>
              <Link
                to={`/book/${clientId || authMe?.user?.default_client_id}`}
                className="flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg text-[12.5px] font-matter text-tx-secondary hover:bg-portal-bg hover:text-tx"
              >
                <NavMenuIcon iconKey="doc" className="w-3.5 h-3.5" />
                <span>Public Booking ↗</span>
              </Link>
            </>
          )}
        </div>
      </nav>

      {/* Footer Status */}
      <div className="p-3 border-t border-portal-border bg-portal-surface space-y-2 shrink-0">
        {logoutError && (
          <p className="text-[11px] text-red-700 bg-red-50 border border-red-200 rounded-md px-2 py-1">
            {logoutError}
          </p>
        )}
        {authMe?.user ? (
          <div className="flex items-center justify-between px-2 py-1.5 rounded-md bg-white border border-portal-border">
            <Link to="/account" className="min-w-0">
              <p className="text-[11px] font-medium text-tx truncate">{authMe.user.full_name}</p>
              <p className="text-[10px] text-tx-tertiary truncate">{authMe.user.email}</p>
            </Link>
            <button
              type="button"
              disabled={signingOut}
              onClick={handleLogout}
              className="text-[10px] font-matter-semi-mono text-tx-secondary hover:text-red-700 disabled:opacity-50 cursor-pointer shrink-0 ml-2"
            >
              {signingOut ? 'Signing out…' : 'Sign out'}
            </button>
          </div>
        ) : (
          <div className="flex items-center gap-1.5">
            <Link
              to="/login"
              className="flex-1 text-center py-1 rounded-md bg-white border border-portal-border text-[11px] font-medium text-sr-indigo-700 hover:bg-portal-bg"
            >
              Sign In
            </Link>
            <Link
              to="/onboarding"
              className="flex-1 text-center py-1 rounded-md bg-white border border-portal-border text-[11px] font-medium text-tx-secondary hover:bg-portal-bg"
            >
              Setup
            </Link>
          </div>
        )}
        {isFallback !== undefined && (
          <div className="flex items-center justify-between px-2 py-1 rounded-md bg-white border border-portal-border">
            <span className="flex items-center gap-1.5 text-[11px] font-matter text-tx-secondary">
              <span className={`w-2 h-2 rounded-full ${isFallback ? 'bg-amber-500' : 'bg-emerald-500'}`} />
              {isFallback ? 'Preview Mode' : 'API Connected'}
            </span>
            <Link to="/account" className="text-[11px] font-matter text-sr-indigo-700 hover:underline">
              Account
            </Link>
          </div>
        )}
        <Link
          to="/"
          className="block w-full text-center py-1.5 rounded-lg text-xs font-matter text-tx-secondary hover:text-tx hover:bg-white border border-transparent hover:border-portal-border transition-colors"
        >
          ← Public Website
        </Link>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-portal-bg text-tx font-matter flex">
      {/* Desktop Fixed Sidebar */}
      <aside className="hidden lg:block w-[248px] shrink-0 sticky top-0 h-screen z-30">
        {sidebarBody}
      </aside>

      {/* Mobile Drawer */}
      {mobileSidebarOpen && (
        <div
          className="lg:hidden fixed inset-0 z-50 bg-black/40 backdrop-blur-xs flex"
          onClick={() => setMobileSidebarOpen(false)}
        >
          <div className="w-[260px] h-full" onClick={(e) => e.stopPropagation()}>
            {sidebarBody}
          </div>
        </div>
      )}

      {/* Main Column */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Top Command Bar */}
        <header className="sticky top-0 z-20 bg-white border-b border-portal-border">
          <div className="h-14 px-4 md:px-6 flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <button
                type="button"
                onClick={() => setMobileSidebarOpen(true)}
                aria-label="Open navigation sidebar"
                className="lg:hidden p-1.5 rounded-lg border border-portal-border text-tx hover:bg-portal-bg cursor-pointer"
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M4 6h16M4 12h16M4 18h16" />
                </svg>
              </button>
              <div className="flex items-center gap-2 text-xs font-matter truncate">
                <span className="text-tx-tertiary hidden sm:inline">{roleLabel}</span>
                <span className="text-tx-tertiary hidden sm:inline">/</span>
                <span className="font-semibold text-tx truncate">{breadcrumbSection}</span>
              </div>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {onSearchChange && (
                <>
                  <div className="relative hidden md:block">
                    <input
                      type="search"
                      value={searchQuery ?? ''}
                      onChange={(e) => onSearchChange(e.target.value)}
                      placeholder={searchPlaceholder}
                      aria-label="Search workspace"
                      className="h-8 w-56 lg:w-64 rounded-lg border border-portal-border-strong bg-portal-surface pl-8 pr-3 text-xs text-tx placeholder:text-tx-tertiary focus:outline-none focus:border-sr-indigo-500 focus:bg-white transition-colors"
                    />
                    <svg
                      width="13"
                      height="13"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      className="absolute left-2.5 top-1/2 -translate-y-1/2 text-tx-tertiary pointer-events-none"
                    >
                      <circle cx="11" cy="11" r="7" />
                      <path d="m21 21-4.3-4.3" />
                    </svg>
                  </div>
                  <button
                    type="button"
                    onClick={() => setMobileSearchOpen((v) => !v)}
                    aria-label="Toggle workspace search"
                    aria-expanded={mobileSearchOpen}
                    className="md:hidden p-1.5 rounded-lg border border-portal-border text-tx-secondary hover:text-tx hover:bg-portal-bg cursor-pointer"
                  >
                    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <circle cx="11" cy="11" r="7" />
                      <path d="m21 21-4.3-4.3" />
                    </svg>
                  </button>
                </>
              )}
              {actions}
            </div>
          </div>

          {onSearchChange && mobileSearchOpen && (
            <div className="md:hidden px-4 pb-3 pt-1 border-t border-portal-subtle bg-white">
              <div className="relative">
                <input
                  type="search"
                  value={searchQuery ?? ''}
                  onChange={(e) => onSearchChange(e.target.value)}
                  placeholder={searchPlaceholder}
                  aria-label="Search workspace mobile"
                  className="h-9 w-full rounded-lg border border-portal-border-strong bg-portal-surface pl-8 pr-3 text-xs text-tx placeholder:text-tx-tertiary focus:outline-none focus:border-sr-indigo-500 focus:bg-white"
                />
                <svg
                  width="13"
                  height="13"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  className="absolute left-2.5 top-1/2 -translate-y-1/2 text-tx-tertiary pointer-events-none"
                >
                  <circle cx="11" cy="11" r="7" />
                  <path d="m21 21-4.3-4.3" />
                </svg>
              </div>
            </div>
          )}
        </header>

        {/* Fluid Workspace Body */}
        <main className="flex-1 p-4 md:p-6 space-y-5 max-w-[1600px] w-full mx-auto">
          <ErrorBoundary title="Unable to render workspace panel">
            {children}
          </ErrorBoundary>
        </main>
      </div>
    </div>
  );
}
