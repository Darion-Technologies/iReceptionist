import React, { useEffect, useRef, useState } from 'react';
import { GlowButton, NavMenuIcon, SmartLink } from './SarvamPrimitives';

export function IndiaCanSection() {
  const [videoOpen, setVideoOpen] = useState(false);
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
                Every inbound call rings your dedicated business line, qualifies prospects in Indian English, Telugu, or Hindi, and confirms Google Calendar slots in under a minute.
              </p>
            </div>
            <a href="#playground">
              <GlowButton variant="primary">Explore Playground</GlowButton>
            </a>
          </div>

          <div className="relative w-full md:flex-1 md:pl-2">
            <div
              onClick={() => setVideoOpen(true)}
              className="relative overflow-hidden w-full rounded-xl border border-st-secondary group cursor-pointer bg-white"
              style={{ aspectRatio: '16/9' }}
            >
              <img
                src="/cdn-assets/Pages/home/india-can.mp4/ik-thumbnail.jpg"
                alt="India Can video preview"
                className="block w-full h-full object-cover transition-transform duration-500 group-hover:scale-[1.015]"
              />
              <button
                type="button"
                aria-label="Play video"
                className="z-10 absolute inset-0 flex justify-center items-center cursor-pointer"
              >
                <div className="flex justify-center items-center bg-black/25 backdrop-blur-xl border border-white/15 shadow-[0_8px_32px_rgba(0,0,0,0.3)] rounded-full px-5 py-3 hover:bg-black/35 hover:scale-105 transition-all duration-300">
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" className="ml-0.5 text-white">
                    <path
                      d="M5.25 5.79C5.25 4.42 6.75 3.58 7.92 4.3L18.01 10.51C19.12 11.19 19.12 12.81 18.01 13.49L7.92 19.7C6.75 20.42 5.25 19.58 5.25 18.21V5.79Z"
                      fill="currentColor"
                    />
                  </svg>
                </div>
              </button>
            </div>
          </div>
        </div>
      </div>

      {videoOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-md flex items-center justify-center p-4"
          onClick={() => setVideoOpen(false)}
        >
          <div
            className="relative w-full max-w-4xl aspect-video rounded-2xl overflow-hidden bg-black border border-white/15 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <video
              src="https://assets.sarvam.ai/Pages/home/india-can.mp4"
              poster="/cdn-assets/Pages/home/india-can.mp4/ik-thumbnail.jpg"
              controls
              autoPlay
              className="w-full h-full object-contain"
            />
            <button
              type="button"
              onClick={() => setVideoOpen(false)}
              aria-label="Close video"
              className="absolute top-3 right-3 w-9 h-9 rounded-full bg-black/60 text-white flex items-center justify-center hover:bg-black cursor-pointer"
            >
              ✕
            </button>
          </div>
        </div>
      )}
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

export function WhySarvamSection() {
  return (
    <section id="why-ireceptionist" className="relative mx-auto w-[88%] md:w-10/12 2xl:max-w-width-mx">
      <div className="flex flex-col gap-12 md:gap-16 lg:gap-20">
        <div className="flex flex-col items-center text-center gap-4">
          <h2 className="font-season-mix font-medium leading-[1.2] tracking-[-0.02em] text-tx text-[28px] md:text-[36px]">
            Built to capture every prospect
          </h2>
        </div>

        <div className="flex flex-col items-start gap-6 md:flex-row md:items-stretch md:justify-between md:gap-4">
          <div className="relative min-h-[260px] w-full md:w-[45%] overflow-hidden rounded-xl border border-st md:min-h-[380px] md:flex-none">
            <img
              src="/cdn-assets/logos/customers/home-section-2.webp"
              alt="iReceptionist Architecture"
              className="absolute inset-0 h-full w-full object-cover"
            />
            <div className="absolute inset-0 flex justify-center items-center mix-blend-overlay">
              <img
                src="/cdn-assets/brand/logos/sarvam-logo-white.svg"
                alt=""
                className="opacity-85 mb-12 md:mb-24 w-20 md:w-24 h-auto"
              />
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
