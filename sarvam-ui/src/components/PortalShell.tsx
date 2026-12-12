import type { ReactNode } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { BrandWordmark } from './SarvamPrimitives';
import { ErrorBoundary } from './ui/ErrorBoundary';

interface PortalShellProps {
  title: string;
  subtitle?: string;
  audience?: 'visitor' | 'workspace';
  width?: 'form' | 'wide';
  headingClassName?: string;
  rightSlot?: ReactNode;
  children: ReactNode;
}

export function PortalShell({
  title,
  subtitle,
  audience = 'workspace',
  width = 'wide',
  headingClassName = '',
  rightSlot,
  children,
}: PortalShellProps) {
  const { authMe } = useAuth();
  const { pathname } = useLocation();
  const user = authMe?.authenticated ? authMe.user : null;

  return (
    <div className="min-h-screen bg-portal-bg text-tx font-matter">
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <header className="border-b border-portal-border bg-white">
        <div className="site-container flex min-h-14 flex-wrap items-center justify-between gap-x-5 gap-y-1 py-2">
          <Link to="/" className="site-nav-link" aria-label="iReceptionist home">
            <BrandWordmark />
          </Link>
          {audience === 'visitor' ? (
            pathname !== '/visit' && (
              <nav aria-label="Visit navigation">
                <NavLink to="/visit" className="site-nav-link">Manage a visit</NavLink>
              </nav>
            )
          ) : (user || pathname !== '/login') && (
            <nav className="flex flex-wrap gap-x-5" aria-label="App navigation">
              {user ? (
                <>
                  {user.global_role === 'superadmin' && <NavLink to="/admin" className="site-nav-link">Platform admin</NavLink>}
                  {(user.global_role !== 'superadmin' || user.default_client_id) && <NavLink to="/client" className="site-nav-link">Workspace</NavLink>}
                  {pathname !== '/account' && <NavLink to="/account" className="site-nav-link">Account</NavLink>}
                </>
              ) : (
                <NavLink to="/login" className="site-nav-link text-sr-indigo-800">Sign in</NavLink>
              )}
            </nav>
          )}
        </div>
      </header>

      <main id="main-content" tabIndex={-1} className={`site-container py-7 sm:py-10 ${width === 'form' ? 'max-w-xl' : ''}`}>
        <div className={`mb-6 flex flex-wrap items-end justify-between gap-4 ${headingClassName}`}>
          <div className="min-w-0">
            <h1 className="page-heading">{title}</h1>
            {subtitle && <p className="mt-2 max-w-2xl leading-relaxed text-tx-secondary">{subtitle}</p>}
          </div>
          {rightSlot && <div className="flex flex-wrap items-center gap-2">{rightSlot}</div>}
        </div>

        <ErrorBoundary title="Unable to display this page">
          {children}
        </ErrorBoundary>
      </main>
    </div>
  );
}
