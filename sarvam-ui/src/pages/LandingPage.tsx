import { useLayoutEffect } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { PublicFooter, PublicHeader } from '../components/PublicChrome';

const exampleCall = [
  { speaker: 'Caller', line: 'Can I book an appointment for Saturday?' },
  { speaker: 'Receptionist', line: 'Yes. I can offer 11:30 am or 2:00 pm IST. Which works for you?' },
  { speaker: 'Caller', line: '11:30 am, please. The name is Ananya Rao.' },
  { speaker: 'Receptionist', line: 'You’re booked for Saturday at 11:30 am IST, Ananya.' },
];

const capabilities = [
  ['Answer questions', 'Share your services, hours, and locations with callers.'],
  ['Book appointments', 'Offer available times and confirm the caller’s choice.'],
  ['Capture callbacks', 'Give your team the caller’s details and conversation history.'],
];

const faqs = [
  ['Can I use my business number?', 'Tell us who provides your phone service so we can confirm your routing options.'],
  ['Can I connect my calendar or send confirmations?', 'Calendar, WhatsApp, and SMS options depend on your workspace setup.'],
];

const sectionClass = 'site-container py-10 sm:py-14';
const sectionTitleClass = 'font-display text-3xl leading-tight tracking-tight sm:text-4xl';
const textLinkClass = 'inline-flex min-h-11 items-center font-semibold text-sr-indigo-800 underline underline-offset-4';

function ExampleCall() {
  return (
    <figure id="example-call" tabIndex={-1} aria-labelledby="example-call-title"
      className="min-w-0 rounded-2xl border border-white/70 bg-white p-4 shadow-[0_24px_64px_-24px_#11115b66] sm:p-6">
      <figcaption id="example-call-title" className="pb-4">
        <span className="block text-xs font-semibold text-sr-indigo-800">Example call</span>
        <span className="mt-1 block font-display text-[1.65rem] leading-tight tracking-tight text-sr-indigo-950">Booking an appointment</span>
      </figcaption>
      <ol role="list" className="divide-y divide-portal-border border-y border-portal-border">
        {exampleCall.map(({ speaker, line }) => (
          <li key={line} className="grid grid-cols-[5.35rem_minmax(0,1fr)] items-start gap-x-2.5 py-2.5 text-sm sm:grid-cols-[6.35rem_minmax(0,1fr)]">
            <p className={`justify-self-start rounded-md px-2 py-1 text-xs leading-tight font-semibold ${speaker === 'Caller' ? 'bg-portal-bg text-tx-secondary' : 'bg-sr-indigo-100 text-sr-indigo-950'}`}>{speaker}</p>
            <p className="leading-relaxed text-tx">{line}</p>
          </li>
        ))}
      </ol>
      <div className="mt-4 flex items-start gap-3 rounded-xl border border-sr-indigo-200 bg-sr-indigo-100 px-3 py-3 sm:px-4">
        <span aria-hidden="true" className="grid size-7 shrink-0 place-items-center rounded-full bg-sr-indigo-200 text-sm font-semibold text-sr-indigo-950">✓</span>
        <dl className="min-w-0 text-sm leading-relaxed">
          <dt className="sr-only">Example booking status</dt>
          <dd className="font-semibold text-sr-indigo-950">Appointment booked</dd>
          <dt className="sr-only">Time</dt>
          <dd className="font-medium text-tx">Saturday at 11:30 am IST</dd>
        </dl>
      </div>
    </figure>
  );
}

export function LandingPage() {
  const { hash, key } = useLocation();

  useLayoutEffect(() => {
    if (hash !== '#product' && hash !== '#how-it-works') return;
    const destination = document.getElementById(hash.slice(1));
    destination?.focus({ preventScroll: true });
    destination?.scrollIntoView();
  }, [hash, key]);

  return (
    <div className="min-h-screen bg-white text-tx font-matter">
      <PublicHeader />
      <main id="main-content" tabIndex={-1}>
        <section aria-labelledby="landing-title" className="relative isolate border-b border-portal-border bg-[#f7f8fc]">
          <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10 overflow-hidden">
            <img src="/assets/pages/home/hero-blue-ribbon.webp" alt="" fetchPriority="high"
              className="absolute inset-0 h-full w-full object-cover object-right" />
            <div className="absolute inset-0 bg-linear-to-b from-[#f7f8fc]/96 via-[#f7f8fc]/86 to-[#f7f8fc]/45 lg:bg-linear-to-r lg:from-[#f7f8fc] lg:from-15% lg:via-[#f7f8fc]/94 lg:via-45% lg:to-[#f7f8fc]/12" />
          </div>
          <div className={`${sectionClass} grid items-center gap-8 lg:grid-cols-[1.08fr_0.92fr] lg:gap-12`}>
            <div className="min-w-0">
              <p className="mb-3 font-semibold text-sr-indigo-900">Multilingual AI phone receptionist</p>
              <h1 id="landing-title" className="max-w-xl text-balance font-display text-[clamp(2.375rem,5.4vw,4.5rem)] leading-[1.04] tracking-tight">
                Answer enquiries and book appointments by phone
              </h1>
              <p className="mt-5 max-w-lg text-base leading-relaxed text-tx-secondary sm:text-lg">
                For clinics, real estate teams, and service businesses. Speak with callers in Indian English, Telugu, or Hindi.
              </p>
              <div className="mt-6 flex flex-wrap items-center gap-3">
                <Link to="/demo" className="action-link action-link-primary">Try the voice demo</Link>
                <a href="#example-call" className="action-link action-link-secondary">Read the example call</a>
              </div>
              <p className="mt-3 text-sm text-tx-secondary">Try a sample real-estate call or explore the text demo.</p>
            </div>
            <ExampleCall />
          </div>
        </section>

        <section id="product" tabIndex={-1} aria-labelledby="product-title" className={sectionClass}>
          <h2 id="product-title" className={sectionTitleClass}>What your receptionist handles</h2>
          <div className="mt-7 grid gap-7 md:grid-cols-3 md:gap-8">
            {capabilities.map(([title, description]) => (
              <div key={title} className="min-w-0 border-t-2 border-sr-indigo-200 pt-4">
                <h3 className="text-lg font-semibold">{title}</h3>
                <p className="mt-2 leading-relaxed text-tx-secondary">{description}</p>
              </div>
            ))}
          </div>

        </section>

        <section id="how-it-works" tabIndex={-1} aria-labelledby="workflow-title" className="border-y border-portal-border bg-portal-surface">
          <div className={`${sectionClass} grid gap-8 lg:grid-cols-2 lg:gap-12`}>
            <div>
              <h2 id="workflow-title" className={sectionTitleClass}>How it works</h2>
              <p className="mt-3 max-w-prose leading-relaxed text-tx-secondary">
                Add your services and hours, set booking rules, then try a sample call. When you’re ready, we can help you connect your business number.
              </p>
              <Link to="/contact" className={`mt-3 ${textLinkClass}`}>Get setup help</Link>
            </div>
            <div className="divide-y divide-portal-border border-y border-portal-border">
              {faqs.map(([question, answer]) => (
                <details key={question}>
                  <summary className="min-h-11 cursor-pointer py-3 font-semibold text-sr-indigo-950">{question}</summary>
                  <p className="pb-4 leading-relaxed text-tx-secondary">{answer}</p>
                </details>
              ))}
            </div>
          </div>
        </section>
      </main>
      <PublicFooter />
    </div>
  );
}
