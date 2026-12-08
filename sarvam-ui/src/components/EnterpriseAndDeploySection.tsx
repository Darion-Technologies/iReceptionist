import React from 'react';
import { GlowButton, SmartLink } from './SarvamPrimitives';

interface EnterpriseProps {
  onOpenModal?: (mode: 'login' | 'contact') => void;
}

const ENTERPRISE_CARDS = [
  {
    title: 'Multi-branch reception control',
    description:
      'Manage offices, update project or doctor availability anytime, and monitor schedules across every location from one portal.',
    bullets: [
      'Separate hours, greetings & pricing guardrails per location',
      'Instant phone routing directly to each branch receptionist',
      'Full searchable call history, transcripts & lead outcomes',
      'Clean role-separated Client Portal & Admin workspace',
    ],
  },
  {
    title: 'Google Calendar & instant alerts',
    description:
      'Sign in with Google once per location so every confirmed visit, reschedule, or cancellation stays automatically updated.',
    bullets: [
      'One-click Sign in with Google Calendar sync',
      'Live busy checks prevent overlapping appointments',
      'Instant WhatsApp & SMS receipts with self-serve reschedule links',
      'Priority escalation alerts for your relationship managers',
    ],
  },
];

const SECURITY_BADGES = [
  {
    label: 'DPDP Act aligned',
    cls: 'text-sr-indigo-600 bg-sr-indigo-50/70 border-sr-indigo-100',
  },
  {
    label: 'Per-tenant isolation',
    cls: 'text-sr-green-700 bg-sr-green-50/70 border-sr-green-100',
  },
  {
    label: 'Call disclosure',
    cls: 'text-sr-orange-600 bg-sr-orange-50/70 border-sr-orange-100',
  },
  {
    label: 'Role-scoped portals',
    cls: 'text-sr-pink-600 bg-sr-pink-50/70 border-sr-pink-100',
  },
  {
    label: 'Audit transcripts',
    cls: 'text-sr-yellow-700 bg-sr-yellow-50/70 border-sr-yellow-100',
  },
  {
    label: 'Warm RM failover',
    cls: 'text-sr-red-400 bg-sr-red-50/50 border-sr-red-100',
  },
];

function CheckBadgeIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" className="text-sr-indigo-600 mt-0.5 shrink-0">
      <path
        d="M12 2L14.6 4.1L17.9 3.9L19.1 7L22 8.7L21.3 12L22 15.3L19.1 17L17.9 20.1L14.6 19.9L12 22L9.4 19.9L6.1 20.1L4.9 17L2 15.3L2.7 12L2 8.7L4.9 7L6.1 3.9L9.4 4.1L12 2Z"
        fill="currentColor"
      />
      <path d="M9 12.2L11 14.2L15.2 9.8" stroke="#ffffff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function EnterpriseSection(_props: EnterpriseProps) {
  return (
    <section id="enterprise" className="relative flex flex-col items-center gap-8 md:gap-12 mx-auto w-[88%] md:w-10/12 2xl:max-w-width-mx">
      <div className="flex flex-col items-center text-center gap-4">
        <h2 className="font-season-mix font-medium leading-[1.2] tracking-[-0.02em] text-tx text-[28px] md:text-[36px]">
          Built for growing teams. Ready out of the box.
        </h2>
        <p className="text-base md:text-lg font-matter font-normal leading-[1.65] max-w-2xl text-tx-tertiary">
          Per-branch data separation, verified call summaries, and conflict-free calendar scheduling.
        </p>
      </div>

      <div className="flex flex-col gap-2 w-full">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
          {ENTERPRISE_CARDS.map((card) => (
            <div key={card.title} className="rounded-xl border border-st-secondary bg-white p-8 md:p-10 flex flex-col">
              <h3 className="type-body-lg md:type-heading-5 font-matter font-medium leading-[1.3] tracking-[-0.015em] text-tx">
                {card.title}
              </h3>
              <p className="type-body font-matter font-normal leading-[1.6] mt-2 text-tx-tertiary">
                {card.description}
              </p>
              <ul className="flex flex-col gap-3 mt-6">
                {card.bullets.map((b) => (
                  <li key={b} className="flex items-start gap-3">
                    <CheckBadgeIcon />
                    <span className="font-matter text-[15px] text-tx-secondary">{b}</span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        {/* Security and Governance */}
        <div className="rounded-xl border border-st-secondary bg-white p-8 md:p-10 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-8">
          <div className="max-w-lg flex flex-col gap-2">
            <h3 className="type-body-lg md:type-heading-5 font-matter font-medium leading-[1.3] tracking-[-0.015em] text-tx">
              Compliance &amp; call governance
            </h3>
            <p className="type-body font-matter font-normal leading-[1.6] text-tx-tertiary">
              Every inbound session, qualification tool call, and calendar confirmation is logged cleanly per tenant
              with consent disclosure and human callback auditability.
            </p>
          </div>

          <div className="flex flex-wrap gap-2.5 lg:max-w-[480px] lg:justify-end">
            {SECURITY_BADGES.map((badge) => (
              <span
                key={badge.label}
                className={`inline-flex h-fit w-fit items-center gap-2 font-matter font-semibold text-sm border px-3.5 py-2 rounded-xl cursor-default hover:animate-wiggle ${badge.cls}`}
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                  <path d="M12 2L4 5.5V11.5C4 16.9 7.4 21.8 12 23C16.6 21.8 20 16.9 20 11.5V5.5L12 2ZM10.5 15.5L7.5 12.5L8.9 11.1L10.5 12.7L15.1 8.1L16.5 9.5L10.5 15.5Z" />
                </svg>
                {badge.label}
              </span>
            ))}
          </div>
        </div>
      </div>

      <SmartLink href="/signup">
        <GlowButton variant="primary">Create Workspace Account</GlowButton>
      </SmartLink>
    </section>
  );
}

const DEPLOY_FEATURES = [
  {
    id: 'ireceptionist-cloud',
    title: '24/7 Cloud Reception',
    description: 'Always-on voice answering with instant scaling for peak weekends',
    glyph: 'cloud',
  },
  {
    id: 'private-cloud',
    title: 'Private Data Isolation',
    description: 'Each client keeps isolated schedules, caller logs, and calendar access',
    glyph: 'shield',
  },
  {
    id: 'on-premises',
    title: 'Dedicated Line Setup',
    description: 'Forward your existing helpline number or launch a new one in minutes',
    glyph: 'phone',
  },
];

function DeployGlyph({ glyph }: { glyph: string }) {
  if (glyph === 'shield') {
    return (
      <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
        <path d="M12 2L4 5.5V11.5C4 16.9 7.4 21.8 12 23C16.6 21.8 20 16.9 20 11.5V5.5L12 2Z" />
        <path d="M9 12l2 2 4-4" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    );
  }
  if (glyph === 'phone') {
    return (
      <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
        <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6A19.79 19.79 0 0 1 2.12 4.18 2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.127.96.361 1.903.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.907.339 1.85.573 2.81.7A2 2 0 0 1 22 16.92z" />
      </svg>
    );
  }
  return (
    <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z" />
    </svg>
  );
}

export function DeployAnywhereSection() {
  return (
    <section id="deploy" className="relative mx-auto w-[88%] md:w-10/12 2xl:max-w-width-mx">
      <div className="flex flex-col items-center gap-12">
        <div className="flex flex-col items-center text-center gap-4">
          <h2 className="font-season-mix font-medium leading-[1.2] tracking-[-0.02em] text-tx text-[28px] md:text-[36px]">
            Ready wherever
            <br />
            your team works
          </h2>
        </div>

        <div className="gap-4 lg:gap-6 grid grid-cols-1 lg:grid-cols-3 w-full">
          {DEPLOY_FEATURES.map((feat) => (
            <div
              key={feat.id}
              className="flex flex-row items-center gap-5 bg-white p-3 md:p-4 border border-st-secondary rounded-[26px] w-full overflow-hidden hover:border-st transition-colors"
            >
              <div className="flex justify-center items-center w-16 h-16 shrink-0 rounded-2xl bg-sr-indigo-50 text-sr-indigo-700 border border-sr-indigo-100">
                <DeployGlyph glyph={feat.glyph} />
              </div>
              <div className="flex flex-col gap-1.5 w-full">
                <h3 className="font-matter font-medium text-tx-secondary text-[18px] leading-[1.3]">
                  {feat.title}
                </h3>
                <p className="font-matter text-tx-tertiary text-[15px] leading-normal">
                  {feat.description}
                </p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
