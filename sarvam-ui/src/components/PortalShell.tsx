import React, { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { BrandWordmark, FourPointStar } from './SarvamPrimitives';
import { ErrorBoundary } from './ui/ErrorBoundary';

interface PortalShellProps {
  title: string;
  subtitle?: string;
  badge?: string;
  isFallback?: boolean;
  rightSlot?: React.ReactNode;
  children: React.ReactNode;
}

export function PortalShell({
  title,
  subtitle,
  badge,
  isFallback,
  rightSlot,
  children,
}: PortalShellProps) {
  const { pathname } = useLocation();
  const { authMe } = useAuth();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  useEffect(() => {
    setMobileMenuOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!mobileMenuOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMobileMenuOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mobileMenuOpen]);

  const navLinks = [
    { label: 'Home', to: '/' },
    { label: 'Agent Studio', to: '/agent-builder' },
    ...(authMe?.authenticated && authMe.user
      ? [
          ...(authMe.user.default_client_id
            ? [{ label: 'Workspace', to: `/client/${authMe.user.default_client_id}` }]
            : []),
          ...(authMe.user.global_role === 'superadmin'
            ? [{ label: 'Superadmin', to: '/admin' }]
            : []),
          { label: 'Account', to: '/account' },
        ]
      : [
          { label: 'Sign in', to: '/login' },
          { label: 'Create account', to: '/signup' },
        ]),
  ];

  const isNavActive = (to: string) =>
    to === '/'
      ? pathname === '/'
      : pathname === to || pathname.startsWith(to.split('/').slice(0, 2).join('/'));

  return (
    <div className="min-h-screen bg-portal-bg text-tx font-matter flex flex-col">
      {/* Compact Sticky App Header */}
      <header className="sticky top-0 z-40 bg-white border-b border-portal-border">
        <div className="mx-auto w-[94%] max-w-[1440px] h-14 flex items-center justify-between gap-4">
          <div className="flex items-center gap-6">
            <Link to="/" className="shrink-0">
              <BrandWordmark />
            </Link>

            <nav className="hidden md:flex items-center gap-1" aria-label="App navigation">
              {navLinks.map((item) => {
                const active = isNavActive(item.to);
                return (
                  <Link
                    key={item.to}
                    to={item.to}
                    className={`px-3 py-1.5 rounded-lg text-[13px] transition-colors ${
                      active
                        ? 'bg-sr-indigo-50 text-sr-indigo-800 font-medium'
                        : 'text-tx-secondary hover:text-tx hover:bg-portal-bg'
                    }`}
                  >
                    {item.label}
                  </Link>
                );
              })}
            </nav>
          </div>

          <div className="flex items-center gap-2">
            {isFallback !== undefined && (
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11px] font-matter-semi-mono uppercase border ${
                  isFallback
                    ? 'bg-amber-50 text-amber-800 border-amber-200'
                    : 'bg-emerald-50 text-emerald-800 border-emerald-200'
                }`}
              >
                <span className={`w-1.5 h-1.5 rounded-full ${isFallback ? 'bg-amber-500' : 'bg-emerald-500'}`} />
                {isFallback ? 'Preview' : 'API Live'}
              </span>
            )}
            <button
              type="button"
              onClick={() => setMobileMenuOpen((v) => !v)}
              aria-label="Toggle navigation menu"
              aria-expanded={mobileMenuOpen}
              className="md:hidden p-1.5 rounded-lg border border-portal-border text-tx hover:bg-portal-bg cursor-pointer"
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                {mobileMenuOpen ? (
                  <path d="M18 6 6 18M6 6l12 12" />
                ) : (
                  <path d="M4 6h16M4 12h16M4 18h16" />
                )}
              </svg>
            </button>
          </div>
        </div>

        {mobileMenuOpen && (
          <nav
            aria-label="Mobile app navigation"
            className="md:hidden border-t border-portal-border bg-white px-[3%] py-3 space-y-1 shadow-lg"
          >
            {navLinks.map((item) => {
              const active = isNavActive(item.to);
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  onClick={() => setMobileMenuOpen(false)}
                  className={`block px-3 py-2 rounded-lg text-sm transition-colors ${
                    active
                      ? 'bg-sr-indigo-50 text-sr-indigo-800 font-medium'
                      : 'text-tx-secondary hover:text-tx hover:bg-portal-bg'
                  }`}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>
        )}
      </header>

      <main className="flex-1 mx-auto w-[94%] max-w-[1440px] py-5">
        <div className="rounded-xl bg-white border border-portal-border px-5 py-4 mb-5 flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div>
            {badge && (
              <div className="inline-flex items-center gap-1.5 text-[10px] font-matter-semi-mono uppercase tracking-wider text-sr-indigo-800 mb-1">
                <FourPointStar size={10} />
                <span>{badge}</span>
              </div>
            )}
            <h1 className="font-matter font-semibold text-xl text-tx leading-snug">{title}</h1>
            {subtitle && <p className="text-xs text-tx-secondary mt-0.5">{subtitle}</p>}
          </div>
          {rightSlot && <div className="flex flex-wrap items-center gap-2 shrink-0">{rightSlot}</div>}
        </div>

        <ErrorBoundary title="Unable to display this section">
          {children}
        </ErrorBoundary>
      </main>
    </div>
  );
}
