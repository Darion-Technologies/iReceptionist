import React from 'react';
import { STACK_MARQUEE_ITEMS } from '../data/sarvamData';
import { GlowButton, SmartLink } from './SarvamPrimitives';

interface HeroSectionProps {
  onOpenModal?: (mode: 'login' | 'contact') => void;
}

export function HeroSection(_props: HeroSectionProps) {
  return (
    <section className="relative flex flex-col gap-8 md:gap-0 pt-36 md:pt-40 md:h-fit min-h-screen 2xl:min-h-[75vh] lg:max-h-[1080px] overflow-x-clip">
      <div
        className="top-0 left-0 z-10 absolute bg-gradient-to-b from-white to-transparent w-full h-28 pointer-events-none"
        aria-hidden="true"
      />
      <img
        src="/assets/pages/home/hero-gradient-1622-v1.webp"
        srcSet="/assets/pages/home/hero-gradient-811-v1.webp 811w, /assets/pages/home/hero-gradient-1622-v1.webp 1622w"
        sizes="(max-width: 767px) 811px, 1622px"
        alt=""
        aria-hidden="true"
        className="top-[-150%] md:-top-[110%] left-1/2 z-0 absolute max-w-none scale-60 md:scale-x-90 md:scale-y-80 -translate-x-1/2 pointer-events-none select-none"
      />

      <div className="z-10 relative flex flex-col md:flex-1 justify-center items-center mx-auto pb-[14vh] w-[85%] md:w-10/12 max-w-width-mx">
        <div
          className="top-1/2 left-1/2 -z-10 absolute opacity-30 md:opacity-40 blur-[80px] md:blur-[100px] w-72 md:w-[600px] h-72 md:h-[400px] -translate-x-1/2 -translate-y-1/2 pointer-events-none"
          style={{ background: 'radial-gradient(ellipse, #A5BBFC 0%, #D5E2FF 40%, transparent 70%)' }}
          aria-hidden="true"
        />

        <div className="w-9 h-9 rounded-xl bg-sr-indigo-50 border border-sr-indigo-100 flex items-center justify-center">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <rect x="3" y="9" width="2.5" height="6" rx="1.25" fill="#131313" />
            <rect x="7.5" y="5" width="2.5" height="14" rx="1.25" fill="#5162f6" />
            <rect x="12" y="2.5" width="2.5" height="19" rx="1.25" fill="#131313" />
            <rect x="16.5" y="6.5" width="2.5" height="11" rx="1.25" fill="#5162f6" />
            <rect x="20.5" y="9.5" width="2" height="5" rx="1" fill="#131313" />
          </svg>
        </div>

        <div className="flex flex-col items-center gap-1.5 md:gap-2.5 mt-5 md:mt-7 w-fit">
          <div
            className="w-full h-px"
            style={{ background: 'radial-gradient(circle, #6a88e2 0%, transparent 100%)' }}
            aria-hidden="true"
          />
          <p className="px-8 font-matter text-sr-indigo-900 text-sm md:text-base text-center leading-normal tracking-wide">
            Multilingual AI Voice Platform
          </p>
          <div
            className="w-full h-px"
            style={{ background: 'radial-gradient(circle, #6a88e2 0%, transparent 100%)' }}
            aria-hidden="true"
          />
        </div>

        <h1 className="mt-5 md:mt-8 max-w-4xl font-season-mix text-[44px] text-tx md:text-[64px] text-center leading-[1.05] tracking-tight">
          Every call answered.
          <br className="max-md:hidden" />
          Every lead&nbsp;qualified.
        </h1>

        <p className="mt-2.5 md:mt-3.5 w-full max-w-2xl font-matter text-tx-secondary md:text-[20px] text-base text-center leading-[1.75]">
          24/7 AI voice receptionists fluent in Indian English, Telugu, and Hindi.
          <br className="max-md:hidden" />
          Checking live calendars and booking confirmed visits in real&nbsp;time.
        </p>

        <div className="flex flex-wrap justify-center items-center gap-4 md:gap-5 mt-5 md:mt-8">
          <SmartLink href="/signup" ariaLabel="Create your business account">
            <GlowButton variant="blur-filled">Create account</GlowButton>
          </SmartLink>
          <SmartLink href="/login" ariaLabel="Sign in to workspace">
            <GlowButton variant="blur-outline">Sign in</GlowButton>
          </SmartLink>
        </div>
      </div>

      {/* Stack & Ecosystem Marquee */}
      <div className="z-10 relative flex flex-col items-center gap-5 md:gap-8 md:pb-12 w-full shrink-0">
        <p className="font-matter font-medium text-tx-tertiary text-xs uppercase tracking-[2px]">
          Trusted for 24/7 front-desk scheduling across India
        </p>

        <div className="logo-carousel-container w-full mx-auto" role="region" aria-label="Platform stack carousel">
          <div className="logo-carousel-track overflow-x-clip overflow-y-visible w-full relative h-[48px]">
            <div className="logo-carousel-inner">
              {[0, 1].map((dup) =>
                STACK_MARQUEE_ITEMS.map((item, idx) => (
                  <div
                    key={`${dup}-${item.name}-${idx}`}
                    className="logo-item group shrink-0 flex items-center gap-2.5 px-4 h-[40px] rounded-full border border-st-secondary/90 bg-white/80 backdrop-blur-xs opacity-75 hover:opacity-100 hover:border-st transition-all duration-300"
                    style={{ marginRight: 28 }}
                  >
                    <span className="font-matter font-semibold text-sm text-tx whitespace-nowrap">
                      {item.name}
                    </span>
                    <span className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary whitespace-nowrap">
                      {item.tag}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
