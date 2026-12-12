import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { apiFetch, type ClientDashboardResponse } from '../lib/api';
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
  navItems: DashboardNavItem[];
  activeNavId: string;
  onSelectNav: (id: string) => void;
  workspaces?: ClientDashboardResponse['all_clients'];
  searchQuery?: string;
  onSearchChange?: (q: string) => void;
  searchPlaceholder?: string;
  notifications?: React.ReactNode;
  actions?: React.ReactNode;
  children: React.ReactNode;
}

function WorkspaceSwitcher({ workspaces, currentId, onSelect }: {
  workspaces: ClientDashboardResponse['all_clients'];
  currentId: string;
  onSelect: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const container = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const current = workspaces.find((workspace) => workspace.client_id === currentId);
  const search = query.trim().toLowerCase();
  const matches = workspaces.filter(({ name, city, client_id }) =>
    [name, city, client_id].some((value) => value?.toLowerCase().includes(search))
  );

  useEffect(() => {
    if (!open) return;
    const closeOutside = (event: PointerEvent) => {
      if (!container.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', closeOutside);
    return () => document.removeEventListener('pointerdown', closeOutside);
  }, [open]);

  return (
    <div
      ref={container}
      className="mt-3"
      onBlur={(event) => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
      onKeyDown={(event) => {
        if (!open || event.key !== 'Escape') return;
        event.stopPropagation();
        setOpen(false);
        trigger.current?.focus();
      }}
    >
      <button
        ref={trigger}
        type="button"
        aria-expanded={open}
        onClick={() => {
          setQuery('');
          setOpen(!open);
        }}
        className="flex w-full items-center gap-2 rounded-lg border border-st bg-sf-secondary p-2.5 text-left hover:bg-sf-tertiary"
      >
        <span className="min-w-0 flex-1">
          <span className="block text-xs text-tx-secondary">Switch workspace</span>
          <span className="block wrap-anywhere text-sm font-semibold">{current?.name || currentId}</span>
          {current?.city && <span className="block wrap-anywhere text-xs text-tx-secondary">{current.city}</span>}
        </span>
        <span aria-hidden="true" className={`size-2 shrink-0 border-r-2 border-b-2 ${open ? 'rotate-225' : 'rotate-45'}`} />
      </button>
      {open && (
        <div className="mt-2">
          <input
            autoFocus
            type="search"
            aria-label="Search workspaces by name, city or ID"
            placeholder="Name, city or ID"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            className="app-field"
          />
          <ul aria-label="Workspaces" className="mt-2 space-y-1">
            {matches.map(({ client_id, name, city }) => (
              <li key={client_id}>
                <button
                  type="button"
                  aria-current={client_id === currentId ? 'true' : undefined}
                  onClick={() => {
                    setOpen(false);
                    if (client_id === currentId) trigger.current?.focus();
                    else onSelect(client_id);
                  }}
                  className="w-full rounded-lg px-2 py-2 text-left wrap-anywhere hover:bg-sf-secondary aria-current:bg-sf-tertiary"
                >
                  <span className="block text-sm font-medium">{client_id === currentId && '✓ '}{name}</span>
                  <span className="block text-xs text-tx-secondary">{[city, client_id].filter(Boolean).join(' · ')}</span>
                </button>
              </li>
            ))}
          </ul>
          {!matches.length && <p role="status" className="py-2 text-sm">No matching workspaces.</p>}
        </div>
      )}
    </div>
  );
}

function SectionSearch({ items, onSelect, mobile = false, onEscape }: {
  items: DashboardNavItem[];
  onSelect: (id: string) => void;
  mobile?: boolean;
  onEscape?: () => void;
}) {
  const [query, setQuery] = useState('');
  const term = query.trim().toLowerCase();
  const results = items.filter((item) => item.label.toLowerCase().includes(term));
  function choose(id: string) {
    setQuery('');
    onSelect(id);
  }

  return (
    <div
      className="relative"
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setQuery('');
      }}
      onKeyDown={(event) => {
        if (event.key === 'Escape') {
          setQuery('');
          onEscape?.();
        }
      }}
    >
      <input
        autoFocus={mobile}
        type="search"
        aria-label="Search dashboard sections"
        placeholder="Search dashboard sections"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && term && results.length) choose(results[0].id);
        }}
        className="h-11 w-full rounded-lg border border-form-control bg-white pl-8 pr-3 text-base text-tx placeholder:text-tx-tertiary md:h-10 md:text-sm"
      />
      {term && (
        <div className="absolute inset-x-0 top-full z-10 mt-1 max-h-[55dvh] overflow-y-auto rounded-lg border border-portal-border bg-white p-1 text-sm shadow-lg">
          {results.map((item) => (
            <button key={item.id} type="button" onClick={() => choose(item.id)}
              className="block min-h-11 w-full rounded-md px-3 text-left hover:bg-sf-secondary focus:bg-sf-secondary">
              {item.label}
            </button>
          ))}
          {!results.length && <p role="status" className="p-3">No matching sections.</p>}
        </div>
      )}
    </div>
  );
}

export function DashboardShell({
  roleLabel,
  clientId,
  workspaceName,
  workspaceSub,
  sectionTitle,
  navItems,
  activeNavId,
  onSelectNav,
  workspaces,
  searchQuery,
  onSearchChange,
  searchPlaceholder = 'Search callers, phone, bookings...',
  notifications,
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
  const openSection = (id: string) => {
    setMobileSearchOpen(false);
    setMobileSidebarOpen(false);
    onSelectNav(id);
    if (id === activeNavId) sectionRef.current?.focus();
  };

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
  const shortcutClass = 'flex min-h-11 lg:min-h-9 items-center gap-2.5 rounded-lg px-2.5 text-sm text-tx-secondary hover:bg-sf-secondary hover:text-tx';

  const sidebarBody = (
    <div className="flex flex-col lg:min-h-dvh border-r border-portal-border bg-white">
      <div className="shrink-0 border-b border-portal-border px-5 py-3">
        <Link to={location.pathname} className="site-nav-link" aria-label="Dashboard home">
          <BrandWordmark />
        </Link>
        {workspaces && workspaces.length > 1 && clientId ? (
          <WorkspaceSwitcher
            key={clientId}
            workspaces={workspaces}
            currentId={clientId}
            onSelect={(id) => {
              setMobileSidebarOpen(false);
              setMobileSearchOpen(false);
              navigate(`/client/${encodeURIComponent(id)}`);
              sectionRef.current?.focus();
            }}
          />
        ) : (
          <>
            <p className="mt-2 break-words font-semibold">{workspaceName}</p>
            {workspaceSub && <p className="mt-1 break-words text-sm text-tx-secondary">{workspaceSub}</p>}
          </>
        )}
      </div>

      <nav className="flex-1 space-y-4 p-3 lg:space-y-2 lg:py-2" aria-label={`${roleLabel} sections`}>
        {navigationGroups.map((group) => (
          <ul key={group} aria-label={group} className="space-y-1 lg:space-y-0">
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
                    className={`flex min-h-11 lg:min-h-9 w-full cursor-pointer items-center gap-2.5 rounded-lg border px-2.5 py-1 text-left text-sm ${
                      active ? 'border-st bg-sf-tertiary font-semibold text-tx'
                        : 'border-transparent text-tx-secondary hover:bg-sf-secondary hover:text-tx'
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
      <aside className="sticky top-0 hidden h-dvh w-[246px] shrink-0 overflow-y-auto bg-white [scrollbar-width:none] lg:block">
        {sidebarBody}
      </aside>

      {/* Main Column */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Top Command Bar */}
        <header className="sticky top-0 z-20 border-b border-portal-border bg-white">
          <div className="relative min-h-14 py-1 px-4 md:px-6 flex items-center justify-between gap-2">
            <div className="flex items-center gap-3 min-w-0">
              <button
                ref={navButtonRef}
                type="button"
                onClick={() => { setMobileSearchOpen(false); setMobileSidebarOpen((open) => !open); }}
                aria-label={mobileSidebarOpen ? 'Close workspace navigation' : 'Open workspace navigation'}
                aria-expanded={mobileSidebarOpen}
                aria-controls="mobile-workspace-nav"
                className="lg:hidden flex shrink-0 h-11 w-11 items-center justify-center rounded-lg border border-portal-border text-tx hover:bg-portal-bg cursor-pointer"
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M4 6h16M4 12h16M4 18h16" />
                </svg>
              </button>
              <p className="truncate text-sm font-semibold md:max-w-[16vw] lg:hidden">{workspaceName}</p>
            </div>

            <div className="flex shrink-0 items-center justify-end gap-2">
              <div className="absolute left-1/2 hidden w-[min(45%,30rem)] -translate-x-1/2 md:block">
                {onSearchChange ? <input
                  type="search"
                  value={searchQuery ?? ''}
                  onChange={(e) => onSearchChange(e.target.value)}
                  placeholder={searchPlaceholder}
                  aria-label="Search workspace"
                  className="h-10 w-full rounded-lg border border-form-control bg-white pl-8 pr-3 text-sm text-tx placeholder:text-tx-tertiary focus:outline-none focus:border-sr-indigo-500 focus:bg-white transition-colors"
                /> : <SectionSearch key={activeNavId} items={navItems} onSelect={openSection} />}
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
                onClick={() => { setMobileSidebarOpen(false); setMobileSearchOpen((v) => !v); }}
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
              {notifications}
            </div>
          </div>

          {mobileSearchOpen && (
            <div id="mobile-workspace-search" className="md:hidden px-4 pb-3 pt-1 border-t border-portal-subtle bg-white">
              <div className="relative">
                {onSearchChange ? <input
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
                /> : (
                  <SectionSearch key={activeNavId} mobile items={navItems} onSelect={openSection}
                    onEscape={() => {
                      setMobileSearchOpen(false);
                      searchButtonRef.current?.focus();
                    }}
                  />
                )}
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
          <div
            id="mobile-workspace-nav"
            hidden={!mobileSidebarOpen}
            className="absolute inset-x-0 top-full max-h-[calc(100dvh-100%)] overflow-y-auto overscroll-contain border-b border-portal-border bg-white [scrollbar-width:none] lg:hidden"
          >
            {mobileSidebarOpen && sidebarBody}
          </div>
        </header>
        <main id="main-content" tabIndex={-1} className="flex-1 p-4 md:p-6 space-y-5 max-w-[1600px] w-full mx-auto">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 ref={sectionRef} tabIndex={-1} className="text-2xl font-semibold tracking-tight text-tx sm:text-3xl">{sectionTitle}</h1>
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
