import { useState } from 'react';
import { FOOTER_COLUMNS } from '../data/sarvamData';
import { BrandWordmark, SmartLink } from './SarvamPrimitives';

export function Footer() {
  return (
    <footer className="bg-gradient-to-b from-white to-sf-secondary border-t border-st-secondary pt-12 md:pt-20 overflow-hidden">
      <div className="max-w-width-mx mx-auto px-4 md:px-10 2xl:px-0">
        <div className="flex flex-col md:flex-row justify-between gap-12 md:gap-8">
          <div className="w-full md:w-[220px] flex flex-col gap-6">
            <div className="flex flex-col gap-3">
              <a href="#top" className="block w-fit">
                <BrandWordmark />
              </a>
              <p className="text-tx-tertiary text-lg font-medium leading-[1.3] tracking-[-0.01em]">
                Every call answered, in every language
              </p>
            </div>

            <div className="flex items-center gap-3">
              <div className="w-16 h-16 rounded-xl bg-sr-grey-50 flex items-center justify-center p-2">
                <img
                  src="/cdn-assets/misc/sec-iso.png"
                  alt="Security & Audit Ready"
                  className="w-full h-full object-contain"
                />
              </div>
              <div className="w-16 h-16 rounded-xl bg-sr-grey-50 flex items-center justify-center p-2">
                <img
                  src="/cdn-assets/pages/content-agents/security-soc2.png"
                  alt="DPDP & Tenant Isolation"
                  className="w-full h-full object-contain"
                />
              </div>
            </div>

            <div className="border border-st p-3.5 flex flex-col gap-2.5 rounded-lg">
              <p className="text-tx-tertiary text-xs leading-[1.45]">
                © 2026 Darion Group. All rights reserved.
              </p>
              <p className="text-tx-tertiary text-xs leading-[1.45]">
                24/7 AI Voice Receptionist built on LiveKit Agents, FastAPI, Plivo/Exotel &amp; Sarvam AI.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 md:flex md:flex-1 md:justify-end gap-8 md:gap-12 lg:gap-16">
            {FOOTER_COLUMNS.map((column) => (
              <div key={column.title} className="flex flex-col gap-4 md:gap-6">
                <h3 className="font-matter-semi-mono text-xs text-tx uppercase tracking-normal">
                  {column.title}
                </h3>
                <ul className="flex flex-col gap-2.5 md:gap-3">
                  {column.links.map((link) => (
                    <li key={link.label}>
                      <SmartLink
                        href={link.href}
                        className="font-sans text-xs font-medium text-tx-tertiary hover:text-tx transition-colors tracking-tight"
                      >
                        {link.label}
                      </SmartLink>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Masked brand art footer wordmark */}
      <div className="mt-14 md:mt-20 w-full flex justify-center">
        <svg
          viewBox="0 0 1200 165"
          className="w-full max-w-width-mx h-auto block select-none"
          role="img"
          aria-label="iReceptionist"
        >
          <defs>
            <mask id="ireceptionist-footer-mask">
              <rect width="1200" height="165" fill="#000" />
              <text
                x="600"
                y="148"
                textAnchor="middle"
                fill="#fff"
                fontFamily="Matter, Inter, sans-serif"
                fontWeight="600"
                fontSize="154"
                letterSpacing="-5"
              >
                ireceptionist
              </text>
            </mask>
          </defs>
          <image
            href="/cdn-assets/solutions/indian-art-mask.mp4/ik-thumbnail.jpg"
            width="1200"
            height="165"
            preserveAspectRatio="xMidYMid slice"
            mask="url(#ireceptionist-footer-mask)"
          />
        </svg>
      </div>
    </footer>
  );
}

export function CookieConsent() {
  const [dismissed, setDismissed] = useState(false);
  const [manageOpen, setManageOpen] = useState(false);
  const [analyticsEnabled, setAnalyticsEnabled] = useState(true);
  const [transcriptsEnabled, setTranscriptsEnabled] = useState(true);

  if (dismissed) return null;

  return (
    <>
      <div
        role="region"
        aria-label="Privacy and call disclosure preferences"
        className="fixed bottom-6 left-4 right-4 z-[99999] md:left-auto md:right-6 md:max-w-[420px] rounded-2xl border border-[#e2e2ea]/80 bg-white/95 backdrop-blur-xl shadow-lg p-5 font-sans"
      >
        <p className="text-sm font-semibold text-tx mb-1">Privacy &amp; Call Preferences</p>
        <p className="text-xs text-tx-secondary leading-relaxed mb-4">
          Essential cookies keep portal sessions and live slot bookings reliable. Voice demo transcripts are logged per
          tenant notice.
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setManageOpen(true)}
            className="px-3.5 py-2 text-xs font-medium rounded-full border border-st text-tx bg-white hover:bg-sf-secondary transition-colors cursor-pointer"
          >
            Manage
          </button>
          <button
            type="button"
            onClick={() => setDismissed(true)}
            className="px-3.5 py-2 text-xs font-medium rounded-full border border-st text-tx bg-white hover:bg-sf-secondary transition-colors cursor-pointer"
          >
            Essential only
          </button>
          <button
            type="button"
            onClick={() => setDismissed(true)}
            className="ml-auto px-4 py-2 text-xs font-medium rounded-full bg-sr-indigo-600 text-white hover:bg-sr-indigo-500 transition-colors cursor-pointer"
          >
            Accept all
          </button>
        </div>
      </div>

      {manageOpen && (
        <div
          className="fixed inset-0 z-[100000] bg-black/40 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={() => setManageOpen(false)}
        >
          <div
            className="w-full max-w-md rounded-2xl bg-white border border-st-secondary shadow-2xl p-6"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-4">
              <h3 className="font-display text-lg font-medium text-tx">Privacy preferences</h3>
              <button
                type="button"
                onClick={() => setManageOpen(false)}
                className="p-1.5 rounded-lg text-tx-tertiary hover:text-tx hover:bg-sf-secondary cursor-pointer"
                aria-label="Close privacy preferences"
              >
                <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M18 6 6 18M6 6l12 12" />
                </svg>
              </button>
            </div>

            <div className="space-y-3 mb-6">
              <div className="flex items-center justify-between p-3 rounded-xl bg-sf-secondary border border-st-secondary">
                <div>
                  <p className="text-sm font-medium text-tx">Session &amp; CSRF security</p>
                  <p className="text-xs text-tx-secondary">Required for Client Portal and Booking forms.</p>
                </div>
                <span className="text-[11px] font-matter-semi-mono uppercase text-sr-indigo-600">Always on</span>
              </div>

              <label className="flex items-center justify-between p-3 rounded-xl bg-white border border-st-secondary cursor-pointer">
                <div>
                  <p className="text-sm font-medium text-tx">Conversion funnel telemetry</p>
                  <p className="text-xs text-tx-secondary">Aggregates playground &amp; slot booking latency.</p>
                </div>
                <input
                  type="checkbox"
                  checked={analyticsEnabled}
                  onChange={(e) => setAnalyticsEnabled(e.target.checked)}
                  className="accent-sr-indigo-600 w-4 h-4 cursor-pointer"
                />
              </label>

              <label className="flex items-center justify-between p-3 rounded-xl bg-white border border-st-secondary cursor-pointer">
                <div>
                  <p className="text-sm font-medium text-tx">Voice demo transcripts</p>
                  <p className="text-xs text-tx-secondary">Retains browser sandbox call transcripts for QA review.</p>
                </div>
                <input
                  type="checkbox"
                  checked={transcriptsEnabled}
                  onChange={(e) => setTranscriptsEnabled(e.target.checked)}
                  className="accent-sr-indigo-600 w-4 h-4 cursor-pointer"
                />
              </label>
            </div>

            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setManageOpen(false)}
                className="px-4 py-2 text-xs font-medium rounded-full border border-st text-tx hover:bg-sf-secondary cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => {
                  setManageOpen(false);
                  setDismissed(true);
                }}
                className="px-4 py-2 text-xs font-medium rounded-full bg-sr-indigo-600 text-white hover:bg-sr-indigo-500 cursor-pointer"
              >
                Save preferences
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
