import React from 'react';
import { Link } from 'react-router-dom';
import { PublicFooter, PublicHeader } from '../components/PublicChrome';

const PUBLIC_PLANS = [
  {
    code: 'pilot',
    name: '14-Day Guided Pilot',
    monthlyInr: 999,
    annualInr: 999,
    minutes: '100 voice minutes',
    notifications: '50 WhatsApp / SMS alerts',
    overage: '₹14 / extra min',
    description: 'Validate live inbound AI reception, Google Calendar booking, and call transcripts on your business number.',
  },
  {
    code: 'starter',
    name: 'Starter',
    monthlyInr: 4999,
    annualInr: 3999,
    minutes: '400 voice minutes / mo',
    notifications: '150 WhatsApp / SMS alerts',
    overage: '₹14 / extra min',
    description: 'Built for single-location clinics, boutique real estate desks, and independent service practices.',
  },
  {
    code: 'growth',
    name: 'Growth',
    monthlyInr: 12999,
    annualInr: 10399,
    minutes: '1,500 voice minutes / mo',
    notifications: '1,000 WhatsApp / SMS alerts',
    overage: '₹11 / extra min',
    description: 'Multilingual English, Telugu & Hindi reception with lead qualification, recovery workflows, and team roles.',
  },
  {
    code: 'enterprise',
    name: 'Enterprise',
    monthlyInr: 29999,
    annualInr: 23999,
    minutes: '4,500 voice minutes / mo',
    notifications: '5,000 WhatsApp / SMS alerts',
    overage: '₹9 / extra min',
    description: 'High-concurrency multi-branch reception with custom voice cloning, dedicated SLA, and priority engineering.',
  },
];

const ribbonHeadingBackground =
  'bg-portal-bg bg-cover bg-right [background-image:linear-gradient(90deg,var(--color-portal-bg),rgba(255,255,255,0.85)),url(/assets/pages/home/hero-blue-ribbon.webp)] lg:[background-image:linear-gradient(90deg,var(--color-portal-bg)_42%,rgba(255,255,255,0.9)_60%,rgba(255,255,255,0.15)),url(/assets/pages/home/hero-blue-ribbon.webp)]';

function ComplianceLayout({
  title,
  subtitle,
  children,
  article = false,
  headingBackground = article ? ribbonHeadingBackground : 'bg-portal-bg',
}: {
  title: string;
  subtitle: string;
  children: React.ReactNode;
  article?: boolean;
  headingBackground?: string;
}) {
  return (
    <div className="min-h-screen bg-white text-tx font-matter flex flex-col">
      <PublicHeader />
      <main id="main-content" tabIndex={-1} className="flex-1">
        <div className={`border-b border-portal-border ${headingBackground}`}>
          <div className="site-container py-10 sm:py-14">
            <h1 className="font-display text-4xl sm:text-5xl leading-tight">{title}</h1>
            <p className="mt-3 max-w-2xl leading-relaxed text-tx-secondary">{subtitle}</p>
          </div>
        </div>
        <div className={`site-container py-8 sm:py-12 ${article ? 'policy-content' : ''}`}>{children}</div>
      </main>
      <PublicFooter />
    </div>
  );
}

export function PricingPage() {
  return (
    <ComplianceLayout
      title="Pricing"
      subtitle="Compare voice minutes, booking alerts, and overage rates. Prices are in Indian rupees."
      headingBackground="bg-portal-bg bg-cover bg-right [background-image:linear-gradient(90deg,var(--color-portal-bg),rgba(255,255,255,0.85)),url(/assets/pages/home/pricing-iridescent.webp)] md:[background-image:linear-gradient(90deg,var(--color-portal-bg)_42%,rgba(255,255,255,0.9)_60%,rgba(255,255,255,0.15)),url(/assets/pages/home/pricing-iridescent.webp)]"
    >
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {PUBLIC_PLANS.map((plan) => (
          <section key={plan.code} className="app-panel flex flex-col gap-4 border-portal-border">
            <div>
              <h2 className="text-lg font-semibold">{plan.name}</h2>
              <p className="mt-2 text-sm leading-relaxed text-tx-secondary">{plan.description}</p>
            </div>
            <p className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
              <strong className="text-3xl tabular-nums">₹{plan.monthlyInr.toLocaleString('en-IN')}</strong>
              <span className="text-sm text-tx-secondary">{plan.code === 'pilot' ? 'for 14 days' : 'per month'}</span>
            </p>
            {plan.code !== 'pilot' && (
              <p className="text-sm text-tx-secondary">₹{plan.annualInr.toLocaleString('en-IN')} per month when billed annually</p>
            )}
            <ul className="list-disc space-y-2 border-t border-portal-border ps-5 pt-4 text-sm text-tx-secondary">
              <li>{plan.minutes}</li>
              <li>{plan.notifications}</li>
              <li>{plan.overage}</li>
            </ul>
          </section>
        ))}
      </div>
      <section className="app-panel mt-6 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold">Set up your workspace</h2>
          <p className="mt-1 text-sm text-tx-secondary">Create an account to set up your receptionist and review billing in your workspace.</p>
        </div>
        <Link to="/signup" className="action-link action-link-primary text-sm">Create account</Link>
      </section>
      <div className="mt-6 max-w-3xl space-y-3 text-sm leading-relaxed text-tx-secondary">
        <p>Plans include Google Calendar scheduling and call transcripts. At the allowance limit, your billing policy determines whether extra minutes are billed or calls are transferred to staff.</p>
        <p><strong>Payments and invoices.</strong> Pay by UPI, card, or net banking. Download receipts with applicable taxes from your workspace.</p>
      </div>
    </ComplianceLayout>
  );
}

export function ContactPage() {
  return (
    <ComplianceLayout
      title="Contact"
      subtitle="Reach our engineering, onboarding, and billing support team for iReceptionist workspace assistance, GST invoices, or cancellation requests."
      headingBackground={ribbonHeadingBackground}
    >
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        <div className="app-panel space-y-4 text-sm">
          <h2 className="font-matter font-semibold text-base text-tx">Contact details</h2>
          <div className="space-y-4 text-sm text-tx-secondary">
            <div>
              <span className="block text-sm font-semibold text-tx-secondary">
                Business
              </span>
              <span className="font-medium text-tx">Darion Technologies (iReceptionist)</span>
            </div>
            <div>
              <span className="block text-sm font-semibold text-tx-secondary">
                Support email
              </span>
              <a href="mailto:support@darion.in" className="font-medium text-sr-indigo-700 underline underline-offset-4">
                support@darion.in
              </a>
            </div>
            <div>
              <span className="block text-sm font-semibold text-tx-secondary">
                Phone and WhatsApp
              </span>
              <a href="tel:+918332037023" className="font-medium text-tx underline underline-offset-4">
                +91 83320 37023
              </a>
            </div>
            <div>
              <span className="block text-sm font-semibold text-tx-secondary">
                Location
              </span>
              <span className="font-medium text-tx">Hyderabad, Telangana, India</span>
            </div>
            <div>
              <span className="block text-sm font-semibold text-tx-secondary">
                Support hours
              </span>
              <span className="font-medium text-tx">Monday – Sunday, 9:00 AM – 9:00 PM IST</span>
            </div>
          </div>
        </div>

        <div className="app-panel space-y-4 text-sm text-tx-secondary leading-relaxed">
          <h2 className="font-matter font-semibold text-base text-tx">Billing and refunds</h2>
          <p>
            Existing workspace owners can also raise P1/P2/P3 support tickets directly from the{' '}
            <Link to="/client" className="text-sr-indigo-700 underline underline-offset-4 font-medium">
              Support in your workspace
            </Link>{' '}
            tab.
          </p>
          <p>
            For payment inquiries, failed mandate resolution, or refund requests, include your registered workspace email and invoice number (for example <code className="font-mono">IREC/2026-27/0001</code>) when writing to{' '}
            <a href="mailto:support@darion.in" className="text-sr-indigo-700 underline underline-offset-2">
              support@darion.in
            </a>
            . All billing queries receive an initial response within 1 business day.
          </p>
          <div className="pt-2 flex flex-wrap gap-3">
            <Link to="/pricing" className="text-sr-indigo-700 underline underline-offset-4 font-medium">
              View pricing
            </Link>
            <Link to="/refunds" className="text-sr-indigo-700 underline underline-offset-4 font-medium">
              Refund policy
            </Link>
          </div>
        </div>
      </div>
    </ComplianceLayout>
  );
}

export function TermsPage() {
  return (
    <ComplianceLayout
      article
      title="Terms and Conditions"
      subtitle="Last updated: December 10, 2026. These terms govern use of the iReceptionist platform operated by Darion Technologies at ireceptionist.darion.in."
    >
      <div className="rounded-2xl border border-[#e4e6ef] bg-white p-6 md:p-8 space-y-6 text-xs md:text-sm text-tx-secondary leading-relaxed">
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">1. Scope of Service</h2>
          <p>
            Darion Technologies provides iReceptionist, a cloud-based AI voice receptionist, lead qualification, and appointment scheduling SaaS platform for real estate agencies, clinics, and service firms.
          </p>
        </section>
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">2. Account Eligibility &amp; Acceptable Use</h2>
          <p>
            Business customers must provide accurate contact, phone verification, and billing details. You agree not to use outbound or inbound voice workflows for unsolicited spam, unlawful robocalls, deceptive impersonation, or violations of Indian telecom (TRAI / DND) and DPDP regulations.
          </p>
        </section>
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">3. Subscriptions, Pricing &amp; Taxes</h2>
          <p>
            All subscription fees and metered voice/notification overages are priced in Indian Rupees (INR) as published on our{' '}
            <Link to="/pricing" className="text-sr-indigo-700 underline underline-offset-4">
              Pricing page
            </Link>{' '}
            and inside your Client Portal. Invoices are issued electronically per billing cycle.
          </p>
        </section>
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">4. Payment Processing</h2>
          <p>
            Online payments are processed securely through Cashfree Payment Gateway (UPI, cards, netbanking) or Direct UPI transfer. Plan upgrades take effect once payment confirmation is verified by our backend.
          </p>
        </section>
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">5. Service Availability &amp; Liability</h2>
          <p>
            We target high availability with automatic human RM call-transfer fallback when quotas or third-party telephony/calendar providers experience disruption. To the maximum extent permitted by law, Darion Technologies&apos; aggregate liability for any claim is limited to the subscription fees paid by the customer in the preceding 3 months.
          </p>
        </section>
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">6. Governing Law &amp; Contact</h2>
          <p>
            These terms are governed by the laws of India, with exclusive jurisdiction in Hyderabad, Telangana. Questions may be sent to{' '}
            <a href="mailto:support@darion.in" className="text-sr-indigo-700 underline underline-offset-2">
              support@darion.in
            </a>
            .
          </p>
        </section>
      </div>
    </ComplianceLayout>
  );
}

export function RefundPolicyPage() {
  return (
    <ComplianceLayout
      article
      title="Refunds and Cancellations Policy"
      subtitle="Last updated: December 10, 2026. Clear rules for cancelling subscriptions, handling duplicate charges, and requesting refunds on iReceptionist."
    >
      <div className="rounded-2xl border border-[#e4e6ef] bg-white p-6 md:p-8 space-y-6 text-xs md:text-sm text-tx-secondary leading-relaxed">
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">1. Subscription Cancellation</h2>
          <p>
            You may cancel your monthly or annual iReceptionist subscription at any time before your next renewal date by emailing{' '}
            <a href="mailto:support@darion.in" className="text-sr-indigo-700 underline underline-offset-2">
              support@darion.in
            </a>{' '}
            or submitting a billing ticket from your Client Portal. Upon cancellation, your workspace remains active until the end of the current paid billing cycle and will not be billed for subsequent periods.
          </p>
        </section>
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">2. Refund Eligibility</h2>
          <ul className="list-disc pl-5 space-y-1.5">
            <li>
              <strong>Duplicate or Failed Charges:</strong> If your account is debited more than once for the same invoice, or debited without plan activation, a 100% refund is issued automatically upon verification.
            </li>
            <li>
              <strong>New Subscriptions (7-Day Review):</strong> First-time Starter, Growth, or Enterprise plan purchases are eligible for a full refund within 7 calendar days of payment if fewer than 25 voice minutes have been consumed.
            </li>
            <li>
              <strong>14-Day Pilot &amp; Metered Usage:</strong> The ₹999 14-Day Guided Pilot fee and consumed metered voice/WhatsApp/SMS overage charges are non-refundable once provisioned, except in the event of verified platform outage or billing error.
            </li>
            <li>
              <strong>Annual Plans:</strong> Annual subscriptions cancelled after the 7-day window remain active through the paid term; pro-rata refunds are provided only if Darion Technologies discontinues the service.
            </li>
          </ul>
        </section>
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">3. Refund Processing Timeline</h2>
          <p>
            Approved refunds are initiated within <strong>2 business days</strong> and credited back to the original payment method (UPI, card, or bank account via Cashfree) within <strong>5–7 business days</strong>, depending on your bank or card issuer.
          </p>
        </section>
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">4. How to Request a Refund</h2>
          <p>
            Email{' '}
            <a href="mailto:support@darion.in" className="text-sr-indigo-700 underline underline-offset-2">
              support@darion.in
            </a>{' '}
            or call <a href="tel:+918332037023" className="text-tx font-medium">+91 83320 37023</a> with your workspace ID, invoice number, and Cashfree payment reference.
          </p>
        </section>
      </div>
    </ComplianceLayout>
  );
}

export function PrivacyPolicyPage() {
  return (
    <ComplianceLayout
      article
      title="Privacy Policy"
      subtitle="Last updated: December 10, 2026. How Darion Technologies collects, secures, and lets you erase workspace and caller data."
    >
      <div className="rounded-2xl border border-[#e4e6ef] bg-white p-6 md:p-8 space-y-6 text-xs md:text-sm text-tx-secondary leading-relaxed">
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">1. Data We Collect</h2>
          <p>
            We process business account credentials (name, email, verified phone number), tenant configuration, call session metadata and transcripts, lead qualification fields, calendar booking references, and GST billing records. We do not store raw card numbers, CVVs, or UPI PINs—all payment instrument data is handled directly by Cashfree Payments.
          </p>
        </section>
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">2. Multi-Tenant Isolation &amp; Security</h2>
          <p>
            Tenant data is isolated in PostgreSQL using enforced Row-Level Security (RLS) policies, encrypted in transit over TLS 1.2+, and protected by role-based access control and signed webhook verification.
          </p>
        </section>
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">3. DPDP Caller Export &amp; Erasure</h2>
          <p>
            Under the Digital Personal Data Protection (DPDP) Act, tenant administrators can export or redact caller records and transcripts by phone number directly in the Client Portal&apos;s Security &amp; DPDP tab, or request deletion by writing to{' '}
            <a href="mailto:support@darion.in" className="text-sr-indigo-700 underline underline-offset-2">
              support@darion.in
            </a>
            .
          </p>
        </section>
      </div>
    </ComplianceLayout>
  );
}
