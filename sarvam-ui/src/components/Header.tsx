import React, { useEffect, useState } from 'react';
import { NAV_MENUS, type NavMenuConfig } from '../data/sarvamData';
import { BrandWordmark, FourPointStar, GlowButton, NavMenuIcon, SmartLink } from './SarvamPrimitives';

interface HeaderProps {
  onOpenModal?: (mode: 'login' | 'contact') => void;
}

export function Header(_props: HeaderProps) {
  const [scrolled, setScrolled] = useState(false);
  const [activeMenu, setActiveMenu] = useState<NavMenuConfig['id'] | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24);
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setActiveMenu(null);
        setMobileOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const currentMenu = NAV_MENUS.find((m) => m.id === activeMenu) ?? null;
  const isSolid = scrolled || activeMenu !== null || mobileOpen;

  return (
    <>
      <header className="top-0 right-0 left-0 z-50 fixed w-full">
        <div className="relative z-20">
          {/* Announcement Ticker */}
          <div
            className="relative flex shrink-0 justify-center items-center border-b border-st-secondary h-9 overflow-hidden"
            style={{
              background: 'linear-gradient(180deg, #ffffff 0%, var(--color-sr-indigo-50) 100%)',
              boxShadow:
                'inset 0 1px 0 rgb(255 255 255 / 0.9), inset 0 -1px 4px color-mix(in srgb, var(--color-sr-indigo-400) 45%, transparent)',
            }}
          >
            <div className="relative z-10 hidden lg:flex justify-center items-center w-full h-full px-6">
              <div className="flex items-center gap-3.5 shrink-0">
                <span aria-hidden="true" className="flex items-center gap-3 shrink-0 pointer-events-none mr-3">
                  <FourPointStar style={{ opacity: 0.15, transform: 'scale(0.5)' }} />
                  <FourPointStar style={{ opacity: 0.35, transform: 'scale(0.7)' }} />
                  <FourPointStar style={{ opacity: 0.6, transform: 'scale(0.9)' }} />
                </span>
                <a
                  href="#playground"
                  className="flex items-center gap-3 font-matter font-medium text-tx hover:text-tx-secondary text-[14px] tracking-wide transition-colors"
                >
                  <span className="whitespace-nowrap">24/7 AI Voice Receptionist across English, Telugu &amp; Hindi.</span>
                  <span className="whitespace-nowrap underline underline-offset-2 text-sr-indigo-900 hover:text-sr-indigo-950">
                    Try Live Demo
                  </span>
                </a>
                <span aria-hidden="true" className="flex items-center gap-3 shrink-0 pointer-events-none ml-3">
                  <FourPointStar style={{ opacity: 0.6, transform: 'scale(0.9)' }} />
                  <FourPointStar style={{ opacity: 0.35, transform: 'scale(0.7)' }} />
                  <FourPointStar style={{ opacity: 0.15, transform: 'scale(0.5)' }} />
                </span>
              </div>
            </div>

            <div className="relative z-10 flex lg:hidden items-center w-full overflow-hidden">
              <div className="animate-ticker-marquee flex items-center min-w-max pr-4">
                {[0, 1].map((dup) => (
                  <div key={dup} className="flex items-center gap-3 px-4">
                    <FourPointStar className="scale-75" />
                    <a
                      href="#playground"
                      className="flex items-center gap-1.5"
                    >
                      <span className="font-matter font-medium text-[14px] tracking-wide whitespace-nowrap text-tx">
                        24/7 AI Voice Receptionist across English, Telugu &amp; Hindi.
                      </span>
                      <span className="font-matter font-medium text-[14px] tracking-wide whitespace-nowrap underline underline-offset-2 text-sr-indigo-900">
                        Try Live Demo
                      </span>
                    </a>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Desktop Navigation */}
          <div className="hidden lg:block w-full relative">
            <div className="relative w-full">
              <div
                aria-hidden="true"
                className={`absolute inset-0 bg-white transition-all duration-300 ${
                  isSolid ? 'opacity-100 translate-y-0' : 'opacity-0 -translate-y-2'
                }`}
              >
                <div className="absolute inset-x-0 bottom-0 h-px bg-st-secondary" />
              </div>

              <div className="relative flex justify-between items-center mx-auto w-10/12 2xl:max-w-width-mx py-3.5">
                <SmartLink href="/" className="flex flex-1 items-center" onClick={() => setActiveMenu(null)}>
                  <BrandWordmark />
                </SmartLink>

                <nav className="flex items-center gap-0 shrink-0" aria-label="Main navigation">
                  {NAV_MENUS.map((menu) => {
                    const isOpen = activeMenu === menu.id;
                    return (
                      <button
                        key={menu.id}
                        type="button"
                        aria-haspopup="true"
                        aria-expanded={isOpen}
                        aria-label={`${menu.label} menu`}
                        onClick={() => setActiveMenu(isOpen ? null : menu.id)}
                        className={`flex items-center cursor-pointer px-4 min-h-10 rounded-full transition-colors duration-200 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sr-indigo-600 ${
                          isOpen ? 'text-sr-indigo-800 bg-sr-indigo-50/70' : 'text-tx hover:text-tx-secondary'
                        }`}
                      >
                        <span className="font-matter text-[15px] leading-normal whitespace-nowrap">{menu.label}</span>
                      </button>
                    );
                  })}
                </nav>

                <div className="flex flex-1 justify-end items-center gap-2">
                  <SmartLink href="/login" onClick={() => setActiveMenu(null)}>
                    <GlowButton variant="secondary" className="!px-5 !py-2 !text-[15px]">
                      Sign in
                    </GlowButton>
                  </SmartLink>
                  <SmartLink href="/signup" onClick={() => setActiveMenu(null)}>
                    <GlowButton variant="primary" className="!px-5 !py-2 !text-[15px]">
                      Create account
                    </GlowButton>
                  </SmartLink>
                </div>
              </div>
            </div>

            {/* Mega-menu Dropdown Panel */}
            {currentMenu && (
              <div className="absolute left-0 right-0 top-full bg-white border-b border-st-secondary shadow-[0_24px_48px_-12px_rgba(0,0,0,0.08)] z-30">
                <div className="mx-auto w-10/12 2xl:max-w-width-mx py-10">
                  <div className="grid grid-cols-12 gap-8 items-start">
                    {/* Primary links */}
                    <div className={currentMenu.id === 'products' ? 'col-span-7' : currentMenu.secondaryItems ? 'col-span-4' : 'col-span-4'}>
                      {currentMenu.primaryTitle && (
                        <p className="font-matter-semi-mono text-[11px] uppercase tracking-wider text-tx-tertiary mb-4">
                          {currentMenu.primaryTitle}
                        </p>
                      )}
                      <div
                        className={
                          currentMenu.id === 'products'
                            ? 'grid grid-cols-2 gap-x-6 gap-y-3'
                            : 'flex flex-col gap-3'
                        }
                      >
                        {currentMenu.primaryItems.map((item) => (
                          <SmartLink
                            key={item.label}
                            href={item.href}
                            target={item.external ? '_blank' : undefined}
                            rel={item.external ? 'noopener noreferrer' : undefined}
                            onClick={() => setActiveMenu(null)}
                            className="group flex items-center gap-3.5 p-1.5 -m-1.5 rounded-xl hover:bg-sf-secondary/70 transition-colors"
                          >
                            <span
                              className={`flex items-center justify-center w-9 h-9 rounded-lg border border-st-secondary bg-white shrink-0 ${
                                item.colorClass ?? 'text-tx-secondary'
                              } ${item.iconKey === 'kivi' ? '!p-0 overflow-hidden border-none' : ''}`}
                            >
                              <NavMenuIcon iconKey={item.iconKey} className={item.iconKey === 'kivi' ? 'w-9 h-9' : ''} />
                            </span>
                            <span className="flex flex-col">
                              <span className="font-matter font-medium text-[15px] text-tx leading-snug group-hover:text-sr-indigo-800 transition-colors">
                                {item.label}
                              </span>
                              {item.description && (
                                <span className="font-matter text-[13px] text-tx-tertiary leading-snug">
                                  {item.description}
                                </span>
                              )}
                            </span>
                          </SmartLink>
                        ))}
                      </div>
                      {currentMenu.footerLink && (
                        <SmartLink
                          href={currentMenu.footerLink.href}
                          onClick={() => setActiveMenu(null)}
                          className="inline-block mt-6 font-matter font-medium text-sm text-sr-indigo-800 hover:underline"
                        >
                          {currentMenu.footerLink.label}
                        </SmartLink>
                      )}
                    </div>

                    {/* Optional Secondary Column */}
                    {currentMenu.secondaryItems && (
                      <div className="col-span-4">
                        {currentMenu.secondaryTitle && (
                          <p className="font-matter-semi-mono text-[11px] uppercase tracking-wider text-tx-tertiary mb-4">
                            {currentMenu.secondaryTitle}
                          </p>
                        )}
                        <div className="flex flex-col gap-3">
                          {currentMenu.secondaryItems.map((item) => (
                            <SmartLink
                              key={item.label}
                              href={item.href}
                              target={item.external ? '_blank' : undefined}
                              rel={item.external ? 'noopener noreferrer' : undefined}
                              onClick={() => setActiveMenu(null)}
                              className="group flex items-center gap-3.5 p-1.5 -m-1.5 rounded-xl hover:bg-sf-secondary/70 transition-colors"
                            >
                              <span
                                className={`flex items-center justify-center w-9 h-9 rounded-lg border border-st-secondary bg-white shrink-0 ${
                                  item.colorClass ?? 'text-tx-secondary'
                                }`}
                              >
                                <NavMenuIcon iconKey={item.iconKey} />
                              </span>
                              <span className="font-matter font-medium text-[15px] text-tx group-hover:text-sr-indigo-800 transition-colors">
                                {item.label}
                              </span>
                            </SmartLink>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* Featured Cards */}
                    <div
                      className={`${
                        currentMenu.id === 'products'
                          ? 'col-span-5 flex justify-end'
                          : currentMenu.secondaryItems
                          ? 'col-span-4 flex justify-end'
                          : 'col-span-8 grid grid-cols-2 gap-4'
                      }`}
                    >
                      {currentMenu.cards.map((card) => (
                        <SmartLink
                          key={card.title}
                          href={card.href}
                          target={card.external ? '_blank' : undefined}
                          rel={card.external ? 'noopener noreferrer' : undefined}
                          onClick={() => setActiveMenu(null)}
                          className="group block w-full max-w-[320px] rounded-2xl border border-st-secondary bg-white p-2.5 hover:border-st transition-all hover:shadow-[0_8px_24px_rgba(0,0,0,0.06)]"
                        >
                          <div className="relative aspect-[16/10] w-full overflow-hidden rounded-xl bg-gradient-to-br from-sr-indigo-50 via-white to-[#eef2ff] border border-[#e8ecf7] p-4 flex flex-col justify-between">
                            <span className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-sr-indigo-700">
                              iReceptionist
                            </span>
                            {card.description && (
                              <p className="font-matter text-xs text-tx-secondary line-clamp-3 leading-relaxed">
                                {card.description}
                              </p>
                            )}
                          </div>
                          <div className="flex items-center justify-between pt-3 px-1 pb-1">
                            <span className="font-matter font-normal text-[14px] text-tx-secondary group-hover:text-tx transition-colors">
                              {card.title}
                            </span>
                            <span className="text-tx-tertiary group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-transform text-sm">
                              ↗
                            </span>
                          </div>
                        </SmartLink>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Mobile Navigation */}
          <div className="lg:hidden relative z-20">
            <div className="relative w-full">
              <div
                aria-hidden="true"
                className={`absolute inset-0 bg-white transition-opacity duration-200 ${
                  isSolid ? 'opacity-100 border-b border-st-secondary' : 'opacity-0'
                }`}
              />
              <div className="relative flex justify-between items-center mx-auto w-[88%] py-3">
                <SmartLink href="/" className="flex items-center" onClick={() => setMobileOpen(false)}>
                  <BrandWordmark />
                </SmartLink>
                <div className="flex items-center gap-3">
                  <SmartLink href="/login" onClick={() => setMobileOpen(false)}>
                    <GlowButton variant="secondary" className="!px-4 !py-1.5 !text-sm !min-h-[36px]">
                      Sign in
                    </GlowButton>
                  </SmartLink>
                  <button
                    type="button"
                    aria-label="Toggle menu"
                    aria-expanded={mobileOpen}
                    onClick={() => setMobileOpen((v) => !v)}
                    className="flex flex-col justify-center items-center space-y-[4px] w-9 h-9"
                  >
                    <span className={`w-[18px] h-[1.5px] bg-tx transition-transform duration-200 ${mobileOpen ? 'translate-y-[5.5px] rotate-45' : ''}`} />
                    <span className={`w-[18px] h-[1.5px] bg-tx transition-opacity duration-200 ${mobileOpen ? 'opacity-0' : ''}`} />
                    <span className={`w-[18px] h-[1.5px] bg-tx transition-transform duration-200 ${mobileOpen ? '-translate-y-[5.5px] -rotate-45' : ''}`} />
                  </button>
                </div>
              </div>
            </div>

            {mobileOpen && (
              <div className="bg-white border-b border-st-secondary max-h-[80vh] overflow-y-auto px-[6%] py-6 flex flex-col gap-6 shadow-xl">
                {NAV_MENUS.map((menu) => (
                  <div key={menu.id} className="flex flex-col gap-2">
                    <p className="font-matter-semi-mono text-[11px] uppercase tracking-wider text-tx-tertiary">
                      {menu.label}
                    </p>
                    <div className="grid grid-cols-1 gap-2">
                      {menu.primaryItems.map((item) => (
                        <SmartLink
                          key={item.label}
                          href={item.href}
                          target={item.external ? '_blank' : undefined}
                          rel={item.external ? 'noopener noreferrer' : undefined}
                          onClick={() => setMobileOpen(false)}
                          className="flex items-center gap-3 py-1.5 text-tx hover:text-sr-indigo-800"
                        >
                          <NavMenuIcon iconKey={item.iconKey} className={item.colorClass} />
                          <span className="font-matter font-medium text-sm">{item.label}</span>
                        </SmartLink>
                      ))}
                    </div>
                  </div>
                ))}
                <div className="flex flex-col gap-2">
                  <SmartLink href="/login" onClick={() => setMobileOpen(false)}>
                    <GlowButton variant="secondary" className="w-full">
                      Sign in
                    </GlowButton>
                  </SmartLink>
                  <SmartLink href="/signup" onClick={() => setMobileOpen(false)}>
                    <GlowButton variant="primary" className="w-full">
                      Create account
                    </GlowButton>
                  </SmartLink>
                </div>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Blurred Backdrop when desktop dropdown is open */}
      {activeMenu && (
        <div
          aria-hidden="true"
          onClick={() => setActiveMenu(null)}
          className="hidden lg:block fixed inset-0 z-40 bg-black/25 backdrop-blur-sm transition-opacity"
        />
      )}
    </>
  );
}
