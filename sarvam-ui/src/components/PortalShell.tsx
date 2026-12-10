import React, { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { apiFetch, AuthMeResponse } from '../lib/api';
import { BrandWordmark, FourPointStar } from './SarvamPrimitives';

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
  const [authMe, setAuthMe] = useState<AuthMeResponse | null>(null);

  useEffect(() => {
    apiFetch<AuthMeResponse>('/api/v1/auth/me').then(setAuthMe).catch(() => {});
  }, []);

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

  return (
    <div className="min-h-screen bg-[#f4f5f8] text-tx font-matter flex flex-col">
      {/* Compact Sticky App Header */}
      <header className="sticky top-0 z-40 h-14 bg-white border-b border-[#e4e6ef]">
        <div className="mx-auto w-[94%] max-w-[1440px] h-full flex items-center justify-between gap-4">
          <div className="flex items-center gap-6">
            <Link to="/" className="shrink-0">
              <BrandWordmark />
            </Link>

            <nav className="hidden md:flex items-center gap-1" aria-label="App navigation">
              {navLinks.map((item) => {
                const active =
                  item.to === '/'
                    ? pathname === '/'
                    : pathname === item.to || pathname.startsWith(item.to.split('/').slice(0, 2).join('/'));
                return (
                  <Link
                    key={item.to}
                    to={item.to}
                    className={`px-3 py-1.5 rounded-lg text-[13px] transition-colors ${
                      active
                        ? 'bg-sr-indigo-50 text-sr-indigo-800 font-medium'
                        : 'text-tx-secondary hover:text-tx hover:bg-[#f4f5f8]'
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
          </div>
        </div>
      </header>

      <main className="flex-1 mx-auto w-[94%] max-w-[1440px] py-5">
        <div className="rounded-xl bg-white border border-[#e4e6ef] px-5 py-4 mb-5 flex flex-col md:flex-row md:items-center justify-between gap-3">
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

        {children}
      </main>
    </div>
  );
}
