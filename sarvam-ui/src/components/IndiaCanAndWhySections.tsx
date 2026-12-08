import React, { useEffect, useRef } from 'react';
import { GlowButton, NavMenuIcon, SmartLink } from './SarvamPrimitives';

export function IndiaCanSection() {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    let raf = 0;
    let t = 0;
    const resize = () => {
      canvas.width = canvas.offsetWidth;
      canvas.height = canvas.offsetHeight;
    };
    resize();
    window.addEventListener('resize', resize);

    const draw = () => {
      const w = canvas.width;
      const h = canvas.height;
      ctx.clearRect(0, 0, w, h);
      ctx.strokeStyle = 'rgba(106, 136, 226, 0.14)';
      ctx.lineWidth = 1;
      for (let i = 0; i < 6; i++) {
        ctx.beginPath();
        for (let x = 0; x <= w; x += 18) {
          const y = h / 2 + Math.sin(x * 0.004 + t + i * 0.6) * (24 + i * 10);
          if (x === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }
      t += 0.015;
      raf = requestAnimationFrame(draw);
    };
    draw();

    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('resize', resize);
    };
  }, []);

  const stages = [
    { step: '01', title: 'Dedicated DID Routing', detail: 'Every inbound ring maps strictly to its tenant configuration—never crossing business boundaries.' },
    { step: '02', title: 'Multilingual Voice Turn', detail: 'Responds naturally in Indian English, Telugu, or Hindi with barge-in and returning-caller memory.' },
    { step: '03', title: 'Deterministic Qualification', detail: 'Scores budget, micro-location, and timeline against approved business rules before booking.' },
    { step: '04', title: 'Atomic Slot Reservation', detail: 'Locks the slot transactionally, syncs Google Calendar, and dispatches WhatsApp & SMS receipts.' },
  ];

  return (
    <section id="how-it-works" className="relative mx-auto w-[88%] md:w-10/12 2xl:max-w-width-mx">
      <div className="relative w-full">
        <div className="pointer-events-none absolute left-1/2 top-1/2 w-screen -translate-x-1/2 -translate-y-1/2">
          <div className="relative overflow-hidden">
            <canvas ref={canvasRef} className="h-[240px] w-full md:h-[420px]" aria-hidden="true" />
          </div>
        </div>

        <div className="relative z-10 flex w-full flex-col md:flex-row gap-2 md:gap-0">
          <div className="flex flex-col justify-between gap-6 w-full md:w-[30%] shrink-0 bg-sf rounded-xl border border-st-secondary p-6 md:p-8">
            <div className="flex flex-col gap-4">
              <h2 className="font-season-mix font-medium text-tx text-[28px] md:text-[36px] leading-tight tracking-[-0.02em]">
                How Calls Convert
              </h2>
              <p className="font-matter font-normal leading-[1.65] text-tx-tertiary text-[14px] md:text-[16px]">
                Every inbound call rings your dedicated business line, qualifies prospects in Indian English, Telugu, or Hindi, and confirms calendar slots reliably.
              </p>
            </div>
            <a href="#playground">
              <GlowButton variant="primary">Explore Playground</GlowButton>
            </a>
          </div>

          <div className="relative w-full md:flex-1 md:pl-2">
            <div className="w-full h-full rounded-xl border border-st-secondary bg-white p-6 md:p-8 grid grid-cols-1 sm:grid-cols-2 gap-4">
              {stages.map((stage) => (
                <div
                  key={stage.step}
                  className="rounded-xl border border-[#e9ebf2] bg-[#fafbfe] p-5 flex flex-col justify-between gap-3"
                >
                  <span className="font-matter-semi-mono text-xs text-sr-indigo-700 bg-sr-indigo-50 border border-sr-indigo-100 rounded-full px-2.5 py-0.5 w-fit">
                    STAGE {stage.step}
                  </span>
                  <div>
                    <h3 className="font-matter font-semibold text-base text-tx mb-1">{stage.title}</h3>
                    <p className="font-matter text-sm text-tx-tertiary leading-relaxed">{stage.detail}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

const WHY_FEATURES = [
  {
    id: 'answered',
    title: 'Zero missed calls, 24/7',
    description: 'Every late-night, weekend, and peak-hour inquiry is answered on the first ring with live slot booking.',
  },
  {
    id: 'multilingual',
    title: 'True Indian language fluidity',
    description: 'Natural switching mid-call between en-IN, te-IN, and hi-IN tuned with domain keyterms per tenant.',
  },
  {
    id: 'failover',
    title: 'Warm human escalation',
    description: 'Discount negotiations, out-of-band budgets, or direct requests log callbacks and alert your RM.',
  },
];

function GreenStarIcon({ id }: { id: string }) {
  return (
    <svg className="md:mt-1 shrink-0 scale-75 md:scale-90" width="24" height="24" viewBox="0 0 24 24" fill="none">
      <defs>
        <linearGradient id={`why-grad-${id}`} x1="12" y1="24" x2="12" y2="-3.6" gradientUnits="userSpaceOnUse">
          <stop stopColor="#E3F1D8" />
          <stop offset="0.33" stopColor="#C8E4B0" />
          <stop offset="0.66" stopColor="#83C040" />
          <stop offset="1" stopColor="#496D21" />
        </linearGradient>
      </defs>
      <path
        fillRule="evenodd"
        clipRule="evenodd"
        d="M12.0035 0C13.927 1.92336 14.7378 4.55104 14.4269 7.06239C15.3696 6.39209 16.5224 5.99794 17.7672 5.99791H17.9981C17.998 7.2792 17.5948 8.4699 16.9085 9.4474C19.3436 9.12122 21.8977 9.89379 23.7691 11.7651L24 11.996C22.0413 13.9546 19.3522 14.7596 16.7993 14.4011C17.5521 15.4058 17.9984 16.6535 17.9983 18.0015C16.6523 18.0015 15.4063 17.5566 14.4024 16.8059C14.7587 19.3568 13.9535 22.0429 11.9964 23.9999C10.0408 22.0444 9.23528 19.3609 9.58954 16.8117C8.58701 17.5588 7.34402 18.0014 6.00159 18.0014V17.7706C6.00162 16.5237 6.39701 15.3691 7.06934 14.4255C4.55586 14.7387 1.92515 13.9283 0 12.0032L0.230859 11.7723C2.10358 9.89968 4.65997 9.12739 7.09662 9.45536C6.407 8.47643 6.00174 7.28284 6.00176 5.99816C7.3476 5.99814 8.5935 6.44286 9.59732 7.19339C9.24126 4.64272 10.0466 1.95683 12.0035 0Z"
        fill={`url(#why-grad-${id})`}
      />
    </svg>
  );
}

export function WhyIReceptionistSection() {
  return (
    <section id="why-ireceptionist" className="relative mx-auto w-[88%] md:w-10/12 2xl:max-w-width-mx">
      <div className="flex flex-col gap-12 md:gap-16 lg:gap-20">
        <div className="flex flex-col items-center text-center gap-4">
          <h2 className="font-season-mix font-medium leading-[1.2] tracking-[-0.02em] text-tx text-[28px] md:text-[36px]">
            Built to capture every prospect
          </h2>
        </div>

        <div className="flex flex-col items-start gap-6 md:flex-row md:items-stretch md:justify-between md:gap-4">
          <div
            className="relative min-h-[260px] w-full md:w-[45%] overflow-hidden rounded-xl border border-st md:min-h-[380px] md:flex-none p-7 flex flex-col justify-between text-white"
            style={{ background: 'linear-gradient(145deg, #121528 0%, #2b388f 55%, #5162f6 100%)' }}
          >
            <div className="flex items-center justify-between">
              <span className="font-matter-semi-mono text-[11px] uppercase tracking-wider px-3 py-1 rounded-full bg-white/10 border border-white/20">
                Darion Technologies
              </span>
              <span className="font-matter-semi-mono text-[11px] text-white/75">
                en-IN · te-IN · hi-IN
              </span>
            </div>
            <div className="space-y-2.5 my-auto py-6">
              <p className="font-season-mix text-2xl md:text-[28px] leading-tight">
                Every enquiry captured. Every outcome accounted for.
              </p>
              <p className="font-matter text-sm text-white/80 leading-relaxed">
                Tenant-isolated telephony, deterministic qualification, atomic calendar locking, and verified notification receipts.
              </p>
            </div>
            <div className="grid grid-cols-3 gap-2 pt-3 border-t border-white/15 text-xs">
              <div>
                <p className="text-white/60">Isolation</p>
                <p className="font-medium">Strict DID</p>
              </div>
              <div>
                <p className="text-white/60">Booking</p>
                <p className="font-medium">Overlap Guard</p>
              </div>
              <div>
                <p className="text-white/60">Escalation</p>
                <p className="font-medium">Human Queue</p>
              </div>
            </div>
          </div>

          <div className="flex min-w-0 w-full md:w-[55%] flex-col justify-between gap-8 md:gap-14 pt-4 px-2 md:px-10 lg:px-12">
            <div className="flex flex-col gap-7">
              {WHY_FEATURES.map((f) => (
                <div key={f.id} className="flex min-w-0 items-start gap-3 md:gap-5">
                  <GreenStarIcon id={f.id} />
                  <div className="flex min-w-0 flex-1 flex-col gap-1">
                    <h3 className="font-matter font-medium text-tx text-lg sm:text-xl md:text-[21px] leading-snug">
                      {f.title}
                    </h3>
                    <p className="font-matter text-tx-tertiary text-[15px] sm:text-base leading-[160%]">
                      {f.description}
                    </p>
                  </div>
                </div>
              ))}
            </div>

            <a href="#playground" className="block w-full">
              <GlowButton variant="primary" className="w-full !py-3">
                Try Interactive Playground
              </GlowButton>
            </a>
          </div>
        </div>
      </div>
    </section>
  );
}

const STACK_LAYERS = [
  {
    id: 'real-estate',
    image: '/assets/pages/home/home-fstack-01.png',
    title: 'Real Estate & Townships',
    description:
      'Maps caller budgets in Lakhs & Crores, matches local inventory across plots, villas, and apartments, and books RM-led site visits.',
    links: [
      { label: 'Site Visits Calendar', href: '#playground', icon: 'calendar', hoverColor: 'group-hover:text-indigo-500' },
      { label: 'Projects & Properties', href: '#indus-cowork', icon: 'building', hoverColor: 'group-hover:text-green-600' },
      { label: 'Budget & Locality Rules', href: '#playground', icon: 'shield', hoverColor: 'group-hover:text-orange-600' },
      { label: 'Relationship Manager Queue', href: '#enterprise', icon: 'phone', hoverColor: 'group-hover:text-green-600' },
    ],
  },
  {
    id: 'clinics',
    image: '/assets/pages/home/home-fstack-02.png',
    title: 'Clinics & Care Centers',
    description:
      'Handles multi-branch doctor availability, answers treatment & fee FAQs cleanly, and routes urgent cases to Care Coordinators.',
    links: [
      { label: 'Doctor Appointments', href: '#playground', icon: 'calendar', hoverColor: 'group-hover:text-orange-600' },
      { label: 'Branch Routing', href: '#indus-cowork', icon: 'medical', hoverColor: 'group-hover:text-indigo-500' },
      { label: 'Care Coordinator Alerts', href: '#enterprise', icon: 'phone', hoverColor: 'group-hover:text-green-600' },
      { label: 'WhatsApp Reminders', href: '#developers', icon: 'plug', hoverColor: 'group-hover:text-red-600' },
    ],
  },
  {
    id: 'service-firms',
    image: '/assets/pages/home/home-fstack-03.png',
    title: 'Service Firms & Advisory',
    description:
      'Standardizes inbound client consultations, engagement budgets, service areas, and instant calendar links across partner teams.',
    stats: [
      { label: 'supported languages', value: 'en · te · hi' },
      { label: 'visit duration', value: '15–180m' },
      { label: 'answer availability', value: '24/7' },
    ],
  },
];

export function FullStackSection() {
  return (
    <section id="full-stack" className="relative mx-auto w-[88%] md:w-10/12 2xl:max-w-width-mx">
      <div className="flex flex-col gap-10 md:gap-14">
        <div className="flex flex-col items-center text-center gap-4">
          <h2 className="font-season-mix font-medium leading-[1.2] tracking-[-0.02em] text-tx text-[28px] md:text-[36px]">
            Tailored for Every Appointment-Driven Business
          </h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-x-0 md:gap-x-12 gap-y-10 md:gap-y-16">
          {STACK_LAYERS.map((layer) => (
            <div key={layer.id} className="flex flex-col gap-6">
              <img src={layer.image} alt="" aria-hidden="true" className="w-full h-auto rounded-lg" />
              <div className="flex flex-col gap-3.5">
                <h3 className="type-heading-5 font-matter font-medium leading-[1.3] tracking-[-0.3px] text-tx">
                  {layer.title}
                </h3>
                <p className="type-body font-matter font-normal leading-[1.6] text-tx-tertiary">
                  {layer.description}
                </p>
              </div>

              {layer.links && (
                <div className="flex flex-col -mt-2 md:mt-0">
                  {layer.links.map((l) => (
                    <a
                      key={l.label}
                      href={l.href}
                      className="group text-[16px] font-matter font-normal leading-[1.55] tracking-[-0.14px] inline-flex items-center justify-between py-3 border-b border-st last:border-b-0 text-tx-secondary transition-colors duration-200 hover:text-tx hover:border-tx-tertiary/50"
                    >
                      <span className="flex items-center gap-3">
                        <NavMenuIcon
                          iconKey={l.icon}
                          className={`w-5 h-5 text-tx-tertiary transition-colors ${l.hoverColor}`}
                        />
                        <span>{l.label}</span>
                      </span>
                      <svg
                        width="18"
                        height="18"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="1.75"
                        className="text-st group-hover:text-tx group-hover:translate-x-0.5 transition-all"
                      >
                        <path d="M18.5 12H5" strokeLinecap="round" strokeLinejoin="round" />
                        <path d="M13 18C13 18 19 13.58 19 12C19 10.42 13 6 13 6" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    </a>
                  ))}
                </div>
              )}

              {layer.stats && (
                <div className="flex flex-col -mt-2 md:mt-0">
                  {layer.stats.map((st) => (
                    <a
                      key={st.label}
                      href="#enterprise"
                      className="group flex items-baseline justify-between py-3 border-b border-st last:border-b-0 transition-colors duration-200 hover:border-tx-tertiary/50"
                    >
                      <span className="text-[16px] font-matter font-normal leading-[1.55] text-tx-tertiary group-hover:text-tx">
                        {st.label}
                      </span>
                      <span
                        className="type-heading-5 font-matter font-medium leading-[1.3] tracking-[-0.5px] text-tx"
                        style={{ fontVariantNumeric: 'tabular-nums' }}
                      >
                        {st.value}
                      </span>
                    </a>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>

        <div className="flex justify-center">
          <SmartLink href="/client/darion_demo_realty">
            <GlowButton variant="primary">Launch Client Portal</GlowButton>
          </SmartLink>
        </div>
      </div>
    </section>
  );
}
