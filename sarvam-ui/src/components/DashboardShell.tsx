import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { apiFetch } from '../lib/api';
import { BrandWordmark, NavMenuIcon } from './SarvamPrimitives';
import { ErrorBoundary } from './ui/ErrorBoundary';

export interface DashboardNavItem {
  id: string;
  label: string;
  iconKey: string;
  group?: string;
  badge?: number | string;
}

interface DashboardShellProps {
  roleLabel: 'Client Portal' | 'Superadmin';
  clientId?: string;
  workspaceName: string;
  workspaceSub: string;
  sectionTitle: string;
  showSectionArtwork?: boolean;
  navItems: DashboardNavItem[];
  activeNavId: string;
  onSelectNav: (id: string) => void;
  workspaceSwitcher?: React.ReactNode;
  searchQuery?: string;
  onSearchChange?: (q: string) => void;
  searchPlaceholder?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}

export function DashboardShell({
  roleLabel,
  clientId,
  workspaceName,
  workspaceSub,
  sectionTitle,
  showSectionArtwork = false,
  navItems,
  activeNavId,
  onSelectNav,
  workspaceSwitcher,
  searchQuery,
  onSearchChange,
  searchPlaceholder = 'Search callers, phone, bookings...',
  actions,
  children,
}: DashboardShellProps) {
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const navButtonRef = useRef<HTMLButtonElement>(null);
  const sectionRef = useRef<HTMLHeadingElement>(null);
  const previousSection = useRef(activeNavId);
  const closeNavigationAfterSelection = useRef(false);
  const searchButtonRef = useRef<HTMLButtonElement>(null);
  const mobileSearchRef = useRef<HTMLInputElement>(null);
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
        navButtonRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mobileSidebarOpen]);

  useEffect(() => {
    if (previousSection.current === activeNavId) return;
    previousSection.current = activeNavId;
    sectionRef.current?.focus();
    if (closeNavigationAfterSelection.current) {
      closeNavigationAfterSelection.current = false;
      setMobileSidebarOpen(false);
      // Orca can return focus to the disclosure when it announces the collapse.
      const timer = window.setTimeout(() => {
        if (document.activeElement === navButtonRef.current || document.activeElement === document.body) {
          sectionRef.current?.focus();
        }
      }, 300);
      return () => window.clearTimeout(timer);
    }
  }, [activeNavId]);

  useLayoutEffect(() => {
    if (mobileSearchOpen) mobileSearchRef.current?.focus();
  }, [mobileSearchOpen]);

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

  const navigationGroups = [...new Set(navItems.map((item) => item.group ?? 'Workspace'))];
  const linkedWorkspace = clientId || authMe?.user?.default_client_id;
  const showPlatformLink = roleLabel === 'Client Portal' && authMe?.authenticated && authMe.user?.global_role === 'superadmin';
  const shortcutClass = 'flex min-h-11 items-center gap-2.5 rounded-lg px-2.5 text-sm text-tx-secondary hover:bg-portal-bg hover:text-tx';

  const sidebarBody = (
    <div className="flex h-full min-h-0 flex-col border-r border-portal-border bg-white">
      <div className="shrink-0 border-b border-portal-border px-5 py-3">
        <Link to="/" className="site-nav-link" aria-label="iReceptionist home">
          <BrandWordmark />
        </Link>
        <p className="mt-2 break-words font-semibold">{workspaceName}</p>
        {workspaceSub && <p className="mt-1 break-words text-sm text-tx-secondary">{workspaceSub}</p>}
        {workspaceSwitcher && <div className="mt-3">{workspaceSwitcher}</div>}
      </div>

      <nav className="min-h-0 flex-1 space-y-5 overflow-y-auto p-3" aria-label={`${roleLabel} sections`}>
        {navigationGroups.map((group) => (
          <ul key={group} aria-label={group} className="space-y-1">
            <li aria-hidden="true" className="px-2.5 pb-1 text-xs font-semibold text-tx-tertiary">{group}</li>
            {navItems.filter((item) => (item.group ?? 'Workspace') === group).map((item) => {
              const active = item.id === activeNavId;
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    aria-current={active ? 'page' : undefined}
                    onClick={() => {
                      setMobileSearchOpen(false);
                      if (active) {
                        sectionRef.current?.focus();
                        setMobileSidebarOpen(false);
                        return;
                      }
                      closeNavigationAfterSelection.current = mobileSidebarOpen;
                      onSelectNav(item.id);
                    }}
                    className={`flex min-h-11 w-full cursor-pointer items-center gap-2.5 rounded-lg border px-2.5 py-2 text-left text-sm ${
                      active ? 'border-sr-indigo-200 bg-sr-indigo-100 font-semibold text-sr-indigo-900'
                        : 'border-transparent text-tx-secondary hover:bg-portal-bg hover:text-tx'
                    }`}
                  >
                    <span aria-hidden="true" className="shrink-0">
                      <NavMenuIcon iconKey={item.iconKey} className="h-4 w-4" />
                    </span>
                    <span className="flex-1 break-words">{item.label}</span>
                    {item.badge !== undefined && (
                      <span className="rounded bg-white px-1.5 py-0.5 text-xs tabular-nums">{item.badge}</span>
                    )}
                  </button>
                </li>
              );
            })}
          </ul>
        ))}

        {linkedWorkspace && (
          <div className="border-t border-portal-border pt-2">
            {roleLabel === 'Superadmin' ? (
              <Link to={`/client/${encodeURIComponent(linkedWorkspace)}`} className={shortcutClass}>
                Open client workspace
              </Link>
            ) : (
              <>
                <Link to={`/demo/${encodeURIComponent(linkedWorkspace)}`} className={shortcutClass}>Voice demo</Link>
                <Link to={`/book/${encodeURIComponent(linkedWorkspace)}`} className={shortcutClass}>Public booking page</Link>
              </>
            )}
          </div>
        )}
      </nav>

      <div className="shrink-0 border-t border-portal-border p-3">
        {logoutError && <p role="alert" className="px-2 py-1 text-sm text-red-800">{logoutError}</p>}
        {authMe?.user ? (
          <div className="flex flex-wrap items-center justify-between gap-x-2">
            <Link to="/account" className={shortcutClass}>Account</Link>
            <button
              type="button"
              disabled={signingOut}
              onClick={handleLogout}
              className="min-h-11 cursor-pointer rounded-lg px-2.5 text-sm text-tx-secondary hover:bg-portal-bg disabled:opacity-50"
            >
              {signingOut ? 'Signing out…' : 'Sign out'}
            </button>
            <p className="w-full break-all px-2.5 pb-1 text-xs text-tx-tertiary">{authMe.user.email}</p>
          </div>
        ) : (
          <Link to="/login" className={shortcutClass}>Sign in</Link>
        )}
      </div>
    </div>
  );

  return (
    <div className="min-h-screen bg-portal-bg text-tx font-matter flex">
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <aside className="hidden lg:block w-[246px] shrink-0 sticky top-0 h-screen z-30">
        {sidebarBody}
      </aside>

      {/* Main Column */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Top Command Bar */}
        <header className={`sticky top-0 z-20 border-b border-portal-border bg-white ${onSearchChange ? '' : 'lg:hidden'}`}>
          <div className="min-h-14 py-1 px-4 md:px-6 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-3 min-w-0">
              <button
                ref={navButtonRef}
                type="button"
                onClick={() => setMobileSidebarOpen((open) => !open)}
                aria-label={mobileSidebarOpen ? 'Close workspace navigation' : 'Open workspace navigation'}
                aria-expanded={mobileSidebarOpen}
                aria-controls="mobile-workspace-nav"
                className="lg:hidden flex shrink-0 h-11 w-11 items-center justify-center rounded-lg border border-portal-border text-tx hover:bg-portal-bg cursor-pointer"
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M4 6h16M4 12h16M4 18h16" />
                </svg>
              </button>
              <p className="truncate text-sm font-semibold lg:hidden">{workspaceName}</p>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2">
              {onSearchChange && (
                <>
                  <div className="relative hidden md:block">
                    <input
                      type="search"
                      value={searchQuery ?? ''}
                      onChange={(e) => onSearchChange(e.target.value)}
                      placeholder={searchPlaceholder}
                      aria-label="Search workspace"
                      className="h-10 w-56 lg:w-64 rounded-lg border border-form-control bg-white pl-8 pr-3 text-sm text-tx placeholder:text-tx-tertiary focus:outline-none focus:border-sr-indigo-500 focus:bg-white transition-colors"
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
                    ref={searchButtonRef}
                    aria-label={mobileSearchOpen ? 'Close workspace search' : 'Open workspace search'}
                    aria-controls={mobileSearchOpen ? 'mobile-workspace-search' : undefined}
                    aria-expanded={mobileSearchOpen}
                    className="md:hidden flex h-11 w-11 items-center justify-center rounded-lg border border-portal-border text-tx-secondary hover:text-tx hover:bg-portal-bg cursor-pointer"
                  >
                    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                      <circle cx="11" cy="11" r="7" />
                      <path d="m21 21-4.3-4.3" />
                    </svg>
                  </button>
                </>
              )}
            </div>
          </div>

          {onSearchChange && mobileSearchOpen && (
            <div id="mobile-workspace-search" className="md:hidden px-4 pb-3 pt-1 border-t border-portal-subtle bg-white">
              <div className="relative">
                <input
                  type="search"
                  value={searchQuery ?? ''}
                  onChange={(e) => onSearchChange(e.target.value)}
                  placeholder={searchPlaceholder}
                  aria-label="Search workspace"
                  ref={mobileSearchRef}
                  onKeyDown={(event) => {
                    if (event.key !== 'Escape') return;
                    setMobileSearchOpen(false);
                    searchButtonRef.current?.focus();
                  }}
                  className="h-11 w-full rounded-lg border border-form-control bg-white pl-8 pr-3 text-base text-tx placeholder:text-tx-tertiary focus:outline-none focus:border-sr-indigo-500 focus:bg-white"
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

        <div id="mobile-workspace-nav" hidden={!mobileSidebarOpen} className="lg:hidden border-b border-portal-border">
          {mobileSidebarOpen && sidebarBody}
        </div>
        <main id="main-content" tabIndex={-1} className="flex-1 p-4 md:p-6 space-y-5 max-w-[1600px] w-full mx-auto">
          <div className={`flex flex-wrap items-end justify-between gap-3 ${showSectionArtwork
            ? 'rounded-xl border border-portal-border bg-portal-bg bg-cover bg-right px-4 py-5 sm:px-6 sm:py-7 [background-image:linear-gradient(90deg,var(--color-portal-bg)_30%,rgba(255,255,255,0.85)_65%,rgba(255,255,255,0.55)),url(/assets/pages/home/demo-blue-geometry.webp)]'
            : 'border-b border-portal-border pb-4'}`}>
            <div>
              <h1 ref={sectionRef} tabIndex={-1} className="page-heading">{sectionTitle}</h1>
            </div>
            {(showPlatformLink || actions) && (
              <div className="flex flex-wrap gap-2">
                {showPlatformLink && <Link to="/admin" className="action-link action-link-secondary">Platform admin</Link>}
                {actions}
              </div>
            )}
          </div>
          <ErrorBoundary title="Unable to render workspace panel">
            {children}
          </ErrorBoundary>
        </main>
      </div>
    </div>
  );
}
