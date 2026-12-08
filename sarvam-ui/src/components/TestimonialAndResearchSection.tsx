import React from 'react';
import { BLOG_POSTS } from '../data/sarvamData';
import { GlowButton, SmartLink } from './SarvamPrimitives';

export function TestimonialSection() {
  return (
    <section id="testimonials" className="relative mx-auto w-[88%] md:w-10/12 2xl:max-w-width-mx">
      <div className="flex flex-col gap-10 md:gap-12">
        <div className="flex flex-col items-center text-center gap-4">
          <h2 className="font-season-mix font-medium leading-[1.2] tracking-[-0.02em] text-tx text-[28px] md:text-[36px]">
            Reference Architecture Showcase
          </h2>
        </div>

        <div className="flex flex-col gap-8 w-full">
          <div className="flex w-full min-h-48 min-w-[240px] flex-col gap-6 rounded-[32px] border border-st bg-white p-6 md:p-10">
            <div className="flex min-w-0 flex-col gap-5 items-center text-center md:items-start md:text-left">
              <span className="font-matter-semi-mono text-xs uppercase tracking-wider px-3 py-1 rounded-full bg-sr-indigo-50 text-sr-indigo-800 border border-sr-indigo-200 mx-auto md:mx-0">
                Internal Reference Tenant · darion_demo_realty (Sample Data)
              </span>
              <p className="type-heading-3 font-matter font-normal leading-[160%] text-tx text-pretty">
                Configured for Mokila open plots, Tellapur villas, and Kokapet apartments: answers inbound enquiries in
                English, Telugu, or Hindi, validates INR budget and timeline rules, reserves slots atomically, and
                dispatches confirmation receipts.
              </p>
            </div>

            <div className="mt-auto flex flex-col gap-4 md:flex-row md:items-center md:justify-between pt-2">
              <div className="flex min-w-0 items-center gap-4">
                <div className="size-12 shrink-0 rounded-full bg-sr-indigo-50 border border-sr-indigo-200 flex items-center justify-center font-matter font-semibold text-sm text-sr-indigo-800">
                  DT
                </div>
                <div className="flex min-w-0 flex-col gap-0.5">
                  <p className="font-matter font-medium text-base text-tx leading-normal">Darion Signature Estates</p>
                  <p className="type-supporting font-matter font-normal leading-normal text-tx-tertiary">
                    Reference Demonstration Workspace · Hyderabad
                  </p>
                </div>
              </div>

              <SmartLink href="/client/darion_demo_realty">
                <GlowButton variant="secondary" className="w-full md:w-auto">
                  View Reference Schedule Portal
                </GlowButton>
              </SmartLink>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

export function ResearchSection() {
  return (
    <section
      id="resources"
      className="relative flex flex-col items-center gap-8 md:gap-12 mx-auto w-[88%] md:w-10/12 2xl:max-w-width-mx"
    >
      <div className="flex flex-col items-center text-center gap-4">
        <h2 className="font-season-mix font-medium leading-[1.2] tracking-[-0.02em] text-tx text-[28px] md:text-[36px]">
          Documentation &amp; Architecture Guides
        </h2>
      </div>

      <div className="items-start gap-8 md:gap-10 lg:gap-12 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 w-full">
        {BLOG_POSTS.map((post, idx) => (
          <a
            key={post.title}
            href={post.href}
            className="group flex h-full flex-col gap-4 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sr-indigo-600"
          >
            <div
              className="aspect-video w-full shrink-0 overflow-hidden rounded-lg border border-st-secondary transition-colors duration-200 group-hover:border-st relative p-5 flex flex-col justify-between"
              style={{
                background:
                  idx === 0
                    ? 'linear-gradient(135deg, #eef2ff 0%, #dbe4ff 100%)'
                    : idx === 1
                    ? 'linear-gradient(135deg, #ecfdf5 0%, #d1fae5 100%)'
                    : 'linear-gradient(135deg, #fff7ed 0%, #ffedd5 100%)',
              }}
            >
              <span className="font-matter-semi-mono text-[11px] uppercase tracking-wider text-tx-secondary">
                {post.category}
              </span>
              <p className="font-matter text-sm text-tx-secondary leading-snug">{post.caption}</p>
            </div>
            <div className="flex flex-col gap-2 min-w-0">
              <div className="font-matter font-normal text-[13px] leading-[1.55] flex items-center gap-2 text-tx-tertiary">
                <span>{post.date}</span>
                <span aria-hidden="true">·</span>
                <span>{post.category}</span>
              </div>
              <h3 className="text-[18px] font-matter font-medium leading-[1.45] tracking-[-0.015em] line-clamp-2 text-tx transition-colors duration-200 group-hover:text-sr-indigo-800">
                {post.title}
              </h3>
            </div>
          </a>
        ))}
      </div>

      <a href="/demo">
        <GlowButton variant="secondary">Talk to Kavya Live</GlowButton>
      </a>
    </section>
  );
}

export function FinalCtaSection() {
  return (
    <section id="final-cta" className="relative mx-auto mb-10 md:mb-0 w-[88%] md:w-10/12 2xl:max-w-width-mx">
      <div className="rounded-2xl md:rounded-[24px] outline-2 outline-st outline-offset-2">
        <div
          className="relative flex flex-col justify-between items-center gap-8 md:gap-10 px-4 py-[50px] md:py-[60px] rounded-2xl md:rounded-[24px] min-h-[450px] overflow-hidden"
          style={{ background: 'linear-gradient(to bottom, #13121e 0%, #a5bbfc 116.55%)' }}
        >
          <div
            className="absolute inset-0 rotate-180 pointer-events-none mix-blend-soft-light"
            style={{
              backgroundImage: 'url(/assets/misc/noise-light-v1.webp)',
              backgroundSize: '64px 64px',
              backgroundPosition: 'top left',
              opacity: 0.5,
            }}
          />

          <div className="z-10 relative w-10/12 text-white text-center font-season-mix text-[28px] md:text-[36px] leading-normal">
            <p className="md:hidden">Never lose another inbound lead to voicemail</p>
            <p className="hidden md:block mb-0">Never lose another inbound lead</p>
            <p className="hidden md:block">with iReceptionist</p>
          </div>

          <div className="top-[225px] md:top-[237px] left-1/2 z-0 absolute w-[903px] h-[895px] scale-75 md:scale-100 -translate-x-1/2 pointer-events-none">
            <img src="/assets/final-cta-mandala.svg" alt="" className="w-full h-full object-contain" />
          </div>

          <a href="#playground" className="z-10 relative mt-4">
            <button
              type="button"
              className="group relative inline-flex items-center justify-center cursor-pointer font-matter rounded-full font-medium min-h-[44px] text-white bg-sr-slate/85 hover:bg-sr-slate px-7 py-3 text-base shadow-[inset_0_1px_0_rgba(255,255,255,0.35),0_8px_24px_rgba(0,0,0,0.18)] transition-all active:scale-[0.97]"
            >
              Launch Live Playground
            </button>
          </a>
        </div>
      </div>
    </section>
  );
}
