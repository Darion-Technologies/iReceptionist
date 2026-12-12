import { useId, useRef, useState } from 'react';
import { Link, NavLink } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { BrandWordmark } from './SarvamPrimitives';

export function PublicHeader() {
  const { authMe } = useAuth();
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const menuButton = useRef<HTMLButtonElement>(null);
  const isPlatformAdmin = authMe?.authenticated && authMe.user?.global_role === 'superadmin';
  const accountPath = isPlatformAdmin ? '/admin' : authMe?.authenticated ? '/client' : '/login';
  const accountLabel = isPlatformAdmin ? 'Platform admin' : authMe?.authenticated ? 'Workspace' : 'Sign in';

  return (
    <>
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <header className="sticky top-0 z-40 border-b border-portal-border bg-white"
        onKeyDown={(event) => {
          if (event.key === 'Escape' && open) {
            setOpen(false);
            menuButton.current?.focus();
          }
        }}
        onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
        }}>
        <div className="site-container flex min-h-16 items-center justify-between gap-4">
          <Link to="/" className="site-nav-link" aria-label="iReceptionist home" onClick={() => setOpen(false)}>
            <BrandWordmark />
          </Link>
          <button ref={menuButton} type="button" className="action-link action-link-secondary md:hidden"
            aria-expanded={open} aria-controls={menuId} onClick={() => setOpen(!open)}>
            Menu
          </button>
          <nav id={menuId} aria-label="Main navigation"
            className={`${open ? 'flex' : 'hidden'} absolute inset-x-0 top-full max-h-[calc(100dvh-4rem)] flex-col overflow-auto border-b border-portal-border bg-white px-4 py-3 md:static md:flex md:max-h-none md:flex-row md:items-center md:gap-5 md:overflow-visible md:border-0 md:p-0`}
            onClick={() => setOpen(false)}>
            <Link to="/#product" className="site-nav-link">Product</Link>
            <Link to="/#how-it-works" className="site-nav-link">How it works</Link>
            <NavLink to="/pricing" className="site-nav-link">Pricing</NavLink>
            <NavLink to="/demo" className="site-nav-link">Voice demo</NavLink>
            <NavLink to={accountPath} className="site-nav-link font-semibold text-sr-indigo-800">{accountLabel}</NavLink>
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
