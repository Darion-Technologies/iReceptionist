import { Link, NavLink } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { BrandWordmark } from './SarvamPrimitives';

export function PublicHeader({ home = false }: { home?: boolean }) {
  const { authMe } = useAuth();
  const isPlatformAdmin = authMe?.authenticated && authMe.user?.global_role === 'superadmin';
  return (
    <>
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <header className="border-b border-portal-border bg-white">
        <div className="site-container flex flex-wrap items-center justify-between gap-x-5 gap-y-1 py-3">
          <Link to="/" className="site-nav-link" aria-label="iReceptionist home">
            <BrandWordmark />
          </Link>
          <nav aria-label="Main navigation" className="flex flex-wrap items-center gap-x-4 sm:gap-x-6">
            {home ? (
              <a href="#how-it-works" className="site-nav-link">How it works</a>
            ) : (
              <NavLink to="/demo" className="site-nav-link">Voice demo</NavLink>
            )}
            <NavLink to="/pricing" className="site-nav-link">Pricing</NavLink>
            <NavLink to={isPlatformAdmin ? '/admin' : authMe?.authenticated ? '/client' : '/login'} className="site-nav-link font-semibold text-sr-indigo-800">
              {isPlatformAdmin ? 'Platform admin' : authMe?.authenticated ? 'Workspace' : 'Sign in'}
            </NavLink>
          </nav>
        </div>
      </header>
    </>
  );
}

const footerLinks = [
  ['Manage a visit', '/visit'],
  ['Contact', '/contact'],
  ['Privacy', '/privacy'],
  ['Terms', '/terms'],
  ['Refunds', '/refunds'],
];

export function PublicFooter() {
  return (
    <footer className="border-t border-portal-border bg-portal-surface">
      <div className="site-container flex flex-wrap items-center justify-between gap-x-8 gap-y-2 py-5">
        <p className="text-sm text-tx-secondary">© 2026 Darion Technologies</p>
        <nav aria-label="Footer" className="flex flex-wrap gap-x-5">
          {footerLinks.map(([label, to]) => (
            <NavLink key={to} to={to} className="site-nav-link text-sr-indigo-900 underline underline-offset-4">
              {label}
            </NavLink>
          ))}
        </nav>
      </div>
    </footer>
  );
}
