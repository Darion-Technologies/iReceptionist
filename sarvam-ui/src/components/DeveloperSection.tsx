import React, { useState } from 'react';
import { API_FEATURES, type ApiFeatureItem } from '../data/sarvamData';
import { GlowButton, NavMenuIcon, SmartLink } from './SarvamPrimitives';

export function DeveloperSection() {
  const [activeApiId, setActiveApiId] = useState<ApiFeatureItem['id']>('tts');

  const activeApi = API_FEATURES.find((a) => a.id === activeApiId) ?? API_FEATURES[0];

  return (
    <section id="developers" className="relative mx-auto w-[88%] md:w-10/12 2xl:max-w-width-mx">
      <div className="flex flex-col items-center gap-12 md:gap-16">
        <div className="flex flex-col items-center text-center gap-4">
          <h2 className="font-season-mix font-medium leading-[1.2] tracking-[-0.02em] text-tx text-[28px] md:text-[36px]">
            Go live in four simple steps
          </h2>
          <p className="text-base md:text-lg font-matter font-normal leading-[1.65] max-w-2xl text-tx-tertiary">
            Connect your business phone line, sign in with Google Calendar, add your catalog, and start booking verified visits automatically.
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 w-full items-stretch">
          {/* Left Interactive Step Card */}
          <div className="lg:col-span-6 relative rounded-2xl border border-st-secondary bg-white p-6 md:p-8 flex flex-col justify-between gap-6 overflow-hidden shadow-[0_0_40px_rgba(0,0,0,0.03)]">
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-x-0 bottom-0 h-32"
              style={{
                background: 'linear-gradient(to top, rgba(232,239,252,0.8) 0%, transparent 100%)',
              }}
            />

            <div className="relative z-10 flex flex-col gap-5">
              <div className="flex items-center justify-between gap-3">
                <span className="inline-flex items-center px-3 py-1 rounded-full bg-sr-indigo-50 text-sr-indigo-700 font-matter-semi-mono text-[11px] uppercase tracking-wider border border-sr-indigo-100">
                  {activeApi.badge}
                </span>
                <span className="text-xs font-matter text-emerald-700 bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 rounded-full">
                  No coding needed
                </span>
              </div>

              <h3 className="font-matter font-medium text-[22px] md:text-[26px] leading-[1.25] tracking-[-0.02em] text-tx">
                <span className="text-sr-indigo-600">{activeApi.name}</span>
                <br />
                {activeApi.headline}
              </h3>

              <div className="rounded-xl border border-st-secondary bg-[#fafbfe] p-4 md:p-5 space-y-3">
                {activeApi.highlights.map((point) => (
                  <div key={point} className="flex items-start gap-3">
                    <span className="w-5 h-5 rounded-full bg-emerald-100 text-emerald-700 flex items-center justify-center text-xs font-bold shrink-0 mt-0.5">
                      ✓
                    </span>
                    <p className="font-matter text-sm text-tx-secondary leading-relaxed">
                      {point}
                    </p>
                  </div>
                ))}
              </div>
            </div>

            <div className="relative z-10 pt-2">
              <SmartLink href={activeApi.ctaHref} className="block w-full">
                <GlowButton variant="primary" className="w-full !py-3">
                  {activeApi.ctaLabel}
                </GlowButton>
              </SmartLink>
            </div>
          </div>

          {/* Right Feature Grid */}
          <div className="lg:col-span-6 flex flex-col gap-3 justify-between">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 flex-1">
              {API_FEATURES.map((feat) => {
                const active = feat.id === activeApiId;
                return (
                  <button
                    key={feat.id}
                    type="button"
                    onClick={() => setActiveApiId(feat.id)}
                    className={`relative group flex flex-col justify-between gap-5 p-6 md:p-7 text-left rounded-xl border transition-all duration-200 cursor-pointer overflow-hidden bg-white ${
                      active
                        ? 'border-sr-indigo-200 shadow-[0_6px_24px_rgba(85,106,220,0.08)]'
                        : 'border-st-secondary hover:border-st'
                    }`}
                  >
                    <img
                      src={feat.motif}
                      alt=""
                      aria-hidden="true"
                      className={`absolute -top-4 -right-4 w-24 h-24 object-contain pointer-events-none transition-opacity duration-300 ${
                        active ? 'opacity-90' : 'opacity-0 group-hover:opacity-40'
                      }`}
                    />

                    <span
                      className="w-8 h-8 rounded-lg flex items-center justify-center transition-colors"
                      style={{ color: active ? feat.iconHex : '#d4d4d8' }}
                    >
                      <NavMenuIcon
                        iconKey={
                          feat.id === 'tts'
                            ? 'phone'
                            : feat.id === 'stt'
                            ? 'calendar'
                            : feat.id === 'translate'
                            ? 'doc'
                            : 'plug'
                        }
                        className="w-6 h-6"
                      />
                    </span>

                    <div className="flex flex-col gap-1.5 relative z-10">
                      <span className="font-matter font-medium text-[18px] text-tx leading-snug">
                        {feat.name}
                      </span>
                      <span className="font-matter font-normal text-[14px] leading-[1.55] text-tx-tertiary">
                        {feat.description}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>

            {/* Bottom 3 quick links */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <SmartLink
                href="/demo"
                className="rounded-xl border border-st-secondary bg-white p-5 hover:border-st transition-colors flex flex-col gap-1.5"
              >
                <span className="font-matter font-medium text-sm text-tx">Live Voice Demo</span>
                <p className="font-matter text-xs leading-relaxed text-tx-tertiary">
                  Speak with Kavya right in your browser
                </p>
              </SmartLink>

              <SmartLink
                href="/book/darion_demo_realty"
                className="rounded-xl border border-st-secondary bg-white p-5 hover:border-st transition-colors flex flex-col gap-1.5"
              >
                <span className="font-matter font-medium text-sm text-tx">Self-Serve Booking</span>
                <p className="font-matter text-xs leading-relaxed text-tx-tertiary">
                  Pick live calendar visit slots
                </p>
              </SmartLink>

              <SmartLink
                href="/client/darion_demo_realty"
                className="rounded-xl border border-st-secondary bg-white p-5 hover:border-st transition-colors flex flex-col gap-1.5"
              >
                <span className="font-matter font-medium text-sm text-tx">Client Portal</span>
                <p className="font-matter text-xs leading-relaxed text-tx-tertiary">
                  Schedules, Google sync &amp; leads
                </p>
              </SmartLink>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
