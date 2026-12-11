import React from 'react';
import { Link } from 'react-router-dom';
import { Footer } from '../components/FooterAndConsent';
import { BrandWordmark, GlowButton } from '../components/SarvamPrimitives';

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
    featured: true,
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

function ComplianceLayout({
  eyebrow,
  title,
  subtitle,
  children,
}: {
  eyebrow: string;
  title: string;
  subtitle: string;
  children: React.ReactNode;
}) {
  return (
    <div className="min-h-screen bg-[#fafbfe] text-tx font-sans flex flex-col">
      <header className="sticky top-0 z-40 border-b border-[#e4e6ef] bg-white/95 backdrop-blur-md">
        <div className="max-w-5xl mx-auto px-4 md:px-8 h-16 flex items-center justify-between gap-4">
          <Link to="/" className="shrink-0">
            <BrandWordmark />
          </Link>
          <nav className="hidden md:flex items-center gap-5 text-xs font-medium text-tx-secondary">
            <Link to="/pricing" className="hover:text-tx transition-colors">
              Pricing (INR)
            </Link>
            <Link to="/contact" className="hover:text-tx transition-colors">
              Contact Us
            </Link>
            <Link to="/terms" className="hover:text-tx transition-colors">
              Terms
            </Link>
            <Link to="/refunds" className="hover:text-tx transition-colors">
              Refunds
            </Link>
            <Link to="/privacy" className="hover:text-tx transition-colors">
              Privacy
            </Link>
          </nav>
          <div className="flex items-center gap-2">
            <Link
              to="/login"
              className="px-3 py-1.5 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-xs font-medium text-tx"
            >
              Sign in
            </Link>
            <Link to="/signup">
              <GlowButton variant="primary" className="px-3.5 py-1.5 text-xs">
                Get Started
              </GlowButton>
            </Link>
          </div>
        </div>
      </header>

      <main className="flex-1 max-w-5xl w-full mx-auto px-4 md:px-8 py-10 md:py-14">
        <div className="mb-8">
          <p className="font-matter-semi-mono text-[11px] uppercase tracking-widest text-sr-indigo-700 mb-2">
            {eyebrow}
          </p>
          <h1 className="font-season-mix text-3xl md:text-4xl text-tx mb-3">{title}</h1>
          <p className="text-sm md:text-base text-tx-secondary max-w-2xl">{subtitle}</p>
        </div>
        {children}
      </main>

      <Footer />
    </div>
  );
}

export function PricingPage() {
  return (
    <ComplianceLayout
      eyebrow="Transparent INR SaaS Plans"
      title="iReceptionist Plans & Pricing (INR)"
      subtitle="All plans are billed in Indian Rupees (INR) by Darion Technologies for 24/7 AI voice reception, appointment scheduling, and customer follow-up automation."
    >
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {PUBLIC_PLANS.map((plan) => (
          <div
            key={plan.code}
            className={`rounded-2xl border p-6 bg-white flex flex-col justify-between gap-5 ${
              plan.featured ? 'border-sr-indigo-400 shadow-md' : 'border-[#e4e6ef]'
            }`}
          >
            <div>
              <div className="flex items-center justify-between gap-2 mb-2">
                <h2 className="font-matter font-semibold text-lg text-tx">{plan.name}</h2>
                {plan.featured && (
                  <span className="px-2.5 py-0.5 rounded-full bg-sr-indigo-50 text-sr-indigo-700 border border-sr-indigo-200 text-[10.5px] font-matter-semi-mono uppercase">
                    Popular
                  </span>
                )}
              </div>
              <p className="text-xs text-tx-secondary mb-4 leading-relaxed">{plan.description}</p>
              <div className="flex items-baseline gap-2 mb-1">
                <span className="text-3xl font-semibold text-tx tabular-nums">
                  ₹{plan.monthlyInr.toLocaleString('en-IN')}
                </span>
                <span className="text-xs text-tx-tertiary">
                  {plan.code === 'pilot' ? 'one-time / 14 days' : '/ month'}
                </span>
              </div>
              {plan.code !== 'pilot' && (
                <p className="text-[11.5px] text-emerald-700 font-medium mb-4">
                  Annual billing: ₹{plan.annualInr.toLocaleString('en-IN')}/mo (20% savings)
                </p>
              )}
              <ul className="space-y-2 text-xs text-tx-secondary border-t border-[#eef0f6] pt-4 mt-3">
                <li>• {plan.minutes} included</li>
                <li>• {plan.notifications} included</li>
                <li>• Overages: {plan.overage} (or auto-transfer to staff at 100%)</li>
                <li>• Google Calendar real-time slot sync &amp; call transcripts</li>
              </ul>
            </div>
            <Link
              to="/signup"
              className="w-full h-10 rounded-xl bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white text-xs font-medium flex items-center justify-center transition-colors"
            >
              Start with {plan.name}
            </Link>
          </div>
        ))}
      </div>
      <div className="mt-6 rounded-xl border border-[#e4e6ef] bg-white p-5 text-xs text-tx-secondary">
        <strong className="text-tx">Payment Methods &amp; Invoicing:</strong> Subscriptions and overages are payable in INR via UPI, Debit/Credit Cards, and Netbanking through Cashfree Payment Gateway or Direct UPI. Applicable taxes (if registered under GST) are itemized on downloadable PDF receipts inside the Client Portal.
      </div>
    </ComplianceLayout>
  );
}

export function ContactPage() {
  return (
    <ComplianceLayout
      eyebrow="Darion Technologies · Customer & Billing Desk"
      title="Contact Us"
      subtitle="Reach our engineering, onboarding, and billing support team for iReceptionist workspace assistance, GST invoices, or cancellation requests."
    >
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        <div className="rounded-2xl border border-[#e4e6ef] bg-white p-6 space-y-4 text-sm">
          <h2 className="font-matter font-semibold text-base text-tx">Merchant &amp; Support Details</h2>
          <div className="space-y-3 text-xs text-tx-secondary">
            <div>
              <span className="block font-matter-semi-mono uppercase text-[10.5px] text-tx-tertiary">
                Business / Legal Entity
              </span>
              <span className="font-medium text-tx">Darion Technologies (iReceptionist)</span>
            </div>
            <div>
              <span className="block font-matter-semi-mono uppercase text-[10.5px] text-tx-tertiary">
                Support Email
              </span>
              <a href="mailto:support@darion.in" className="font-medium text-sr-indigo-700 hover:underline">
                support@darion.in
              </a>
            </div>
            <div>
              <span className="block font-matter-semi-mono uppercase text-[10.5px] text-tx-tertiary">
                Phone / WhatsApp Desk
              </span>
              <a href="tel:+918332037023" className="font-medium text-tx hover:underline">
                +91 83320 37023
              </a>
            </div>
            <div>
              <span className="block font-matter-semi-mono uppercase text-[10.5px] text-tx-tertiary">
                Operating Location
              </span>
              <span className="font-medium text-tx">Hyderabad, Telangana, India</span>
            </div>
            <div>
              <span className="block font-matter-semi-mono uppercase text-[10.5px] text-tx-tertiary">
                Support Hours
              </span>
              <span className="font-medium text-tx">Monday – Sunday, 9:00 AM – 9:00 PM IST</span>
            </div>
          </div>
        </div>

        <div className="rounded-2xl border border-[#e4e6ef] bg-white p-6 space-y-4 text-xs text-tx-secondary leading-relaxed">
          <h2 className="font-matter font-semibold text-base text-tx">Billing, Refunds &amp; Escalations</h2>
          <p>
            Existing workspace owners can also raise P1/P2/P3 support tickets directly from the{' '}
            <Link to="/client" className="text-sr-indigo-700 hover:underline font-medium">
              Client Portal → Support Desk
            </Link>{' '}
            tab.
          </p>
          <p>
            For payment inquiries, failed mandate resolution, or refund requests, include your registered workspace email and invoice number (for example <code className="font-mono">IREC/2026-27/0001</code>) when writing to{' '}
            <a href="mailto:support@darion.in" className="text-sr-indigo-700 hover:underline">
              support@darion.in
            </a>
            . All billing queries receive an initial response within 1 business day.
          </p>
          <div className="pt-2 flex flex-wrap gap-3">
            <Link to="/pricing" className="text-sr-indigo-700 hover:underline font-medium">
              View INR Plans →
            </Link>
            <Link to="/refunds" className="text-sr-indigo-700 hover:underline font-medium">
              Refund &amp; Cancellation Policy →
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
      eyebrow="Legal & Service Agreement"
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
            <Link to="/pricing" className="text-sr-indigo-700 hover:underline">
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
            <a href="mailto:support@darion.in" className="text-sr-indigo-700 hover:underline">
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
      eyebrow="Billing & Subscription Policy"
      title="Refunds and Cancellations Policy"
      subtitle="Last updated: December 10, 2026. Clear rules for cancelling subscriptions, handling duplicate charges, and requesting refunds on iReceptionist."
    >
      <div className="rounded-2xl border border-[#e4e6ef] bg-white p-6 md:p-8 space-y-6 text-xs md:text-sm text-tx-secondary leading-relaxed">
        <section className="space-y-2">
          <h2 className="font-matter font-semibold text-base text-tx">1. Subscription Cancellation</h2>
          <p>
            You may cancel your monthly or annual iReceptionist subscription at any time before your next renewal date by emailing{' '}
            <a href="mailto:support@darion.in" className="text-sr-indigo-700 hover:underline">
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
            <a href="mailto:support@darion.in" className="text-sr-indigo-700 hover:underline">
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
      eyebrow="DPDP Act Compliance & Data Security"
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
            <a href="mailto:support@darion.in" className="text-sr-indigo-700 hover:underline">
              support@darion.in
            </a>
            .
          </p>
        </section>
      </div>
    </ComplianceLayout>
  );
}
