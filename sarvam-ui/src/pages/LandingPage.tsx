import { Link } from 'react-router-dom';
import { PublicFooter, PublicHeader } from '../components/PublicChrome';

const steps = [
  ['Answer the call', 'Greet callers in Indian English, Telugu, or Hindi, even when your team is busy.'],
  ['Find an available time', 'Check the business calendar and offer a time while the caller is on the line.'],
  ['Book the visit', 'Confirm the appointment and give your team the details they need to follow up.'],
];

export function LandingPage() {
  return (
    <div className="min-h-screen bg-white text-tx font-matter">
      <PublicHeader home />

      <main id="main-content" tabIndex={-1}>
        <section className="relative isolate bg-portal-bg border-b border-portal-border">
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 -z-10 bg-[url(/assets/pages/home/hero-blue-ribbon.webp)] bg-cover bg-center"
          >
            <div className="absolute inset-0 bg-white/75 lg:bg-transparent lg:bg-linear-to-r lg:from-white/95 lg:via-white/75 lg:to-white/20" />
          </div>
          <div className="mx-auto grid max-w-6xl items-center gap-10 px-5 py-12 sm:px-8 sm:py-16 lg:grid-cols-[1.1fr_0.9fr] lg:gap-16 lg:py-24">
            <div>
              <p className="mb-4 text-sm font-semibold text-sr-indigo-800">AI phone receptionist</p>
              <h1 className="max-w-xl text-balance font-display text-[clamp(2.5rem,6vw,4.625rem)] leading-[1.04] tracking-tight">
                Turn calls into bookings, 24/7
              </h1>
              <p className="mt-5 max-w-md text-base leading-relaxed text-tx-secondary sm:text-lg">
                Give callers a front desk that speaks their language. iReceptionist answers in Indian English, Telugu, and Hindi, checks your calendar, and books available times.
              </p>
              <div className="mt-7 flex flex-wrap items-center gap-3">
                <Link to="/demo" className="action-link action-link-primary">Try the voice demo</Link>
                <Link to="/signup" className="action-link action-link-secondary">Create account</Link>
              </div>
            </div>

            <figure id="playground" className="min-w-0 overflow-hidden rounded-2xl border border-portal-border-strong bg-white">
              <figcaption className="flex min-h-14 items-center gap-3 border-b border-portal-border px-5 py-3 text-sm font-semibold">
                <span aria-hidden="true" className="flex h-7 w-8 items-center justify-center gap-0.5 rounded-md bg-sr-indigo-100">
                  <span className="h-2 w-0.5 rounded-full bg-sr-indigo-700" />
                  <span className="h-4 w-0.5 rounded-full bg-sr-indigo-700" />
                  <span className="h-3 w-0.5 rounded-full bg-sr-indigo-700" />
                  <span className="h-1.5 w-0.5 rounded-full bg-sr-indigo-700" />
                </span>
                Example call
              </figcaption>
              <ol className="space-y-4 p-4 sm:p-5">
                <li className="mr-4 rounded-xl rounded-tl-none bg-portal-bg p-3 text-sm sm:mr-12">
                  <p className="font-semibold">Caller</p>
                  <p className="mt-1 leading-relaxed">Can I see the property on Saturday?</p>
                </li>
                <li className="ml-4 rounded-xl rounded-tr-none bg-sr-indigo-100 p-3 text-sm sm:ml-12">
                  <p className="font-semibold text-sr-indigo-900">Receptionist</p>
                  <p className="mt-1 leading-relaxed">Yes. I have 11:30 am and 2:00 pm available. Which works for you?</p>
                </li>
                <li className="mr-4 rounded-xl rounded-tl-none bg-portal-bg p-3 text-sm sm:mr-12">
                  <p className="font-semibold">Caller</p>
                  <p className="mt-1 leading-relaxed">11:30 am, please.</p>
                </li>
              </ol>
              <p className="flex items-center gap-2 border-t border-emerald-200 bg-emerald-50 px-5 py-3.5 text-sm font-medium text-emerald-900">
                <span aria-hidden="true">✓</span> Visit booked for Saturday at 11:30 am
              </p>
            </figure>
          </div>
        </section>

        <section id="how-it-works" aria-labelledby="workflow-title" className="mx-auto max-w-6xl px-5 py-12 sm:px-8 sm:py-16">
          <h2 id="workflow-title" className="font-display text-3xl sm:text-4xl">How it works</h2>
          <ol className="mt-6 list-decimal grid gap-6 ps-6 marker:font-semibold marker:text-sr-indigo-800 md:grid-cols-3 md:gap-10">
            {steps.map(([title, description]) => (
              <li key={title} className="border-t border-portal-border pt-4 ps-1">
                <h3 className="text-lg font-semibold">{title}</h3>
                <p className="mt-1 leading-relaxed text-tx-secondary">{description}</p>
              </li>
            ))}
          </ol>
        </section>
      </main>

      <PublicFooter />
    </div>
  );
}
