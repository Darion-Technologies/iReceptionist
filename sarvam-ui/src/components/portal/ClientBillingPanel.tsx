import { ScrollableTable } from '../ui/ScrollableTable';
import React, { useEffect, useRef } from 'react';
import { BillingPlans } from './BillingPlans';
import { ClientUsageSummary, formatSlotTime, InvoiceItem, safeHref } from '../../lib/api';

const invoiceAmount = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });
const invoiceStatus = {
  draft: 'Draft',
  issued: 'Payment due',
  paid: 'Paid',
  void: 'Void',
};

interface Props {
  timezone: string;
  clientId: string;
  canManageBilling: boolean;
  usageSummary: ClientUsageSummary | null;
  invoices: InvoiceItem[];
  cashfreeConfigured: boolean;
  directUpiConfigured: boolean;
  merchantUpiId: string;
  activeUpiInvoice: InvoiceItem | null;
  onSelectUpiInvoice: (inv: InvoiceItem | null) => void;
  utrInput: string;
  onUtrInputChange: (v: string) => void;
  utrSubmitting: boolean;
  checkoutBusy: boolean;
  isSuperadmin: boolean;
  subPlan: 'pilot' | 'starter' | 'growth' | 'enterprise';
  onSubPlanChange: (v: 'pilot' | 'starter' | 'growth' | 'enterprise') => void;
  subCycle: 'monthly' | 'annual';
  onSubCycleChange: (v: 'monthly' | 'annual') => void;
  subPolicy: 'auto_overage' | 'failover_cap';
  onSubPolicyChange: (v: 'auto_overage' | 'failover_cap') => void;
  subEmail: string;
  onSubEmailChange: (v: string) => void;
  subGstin: string;
  onSubGstinChange: (v: string) => void;
  subSaving: boolean;
  onCheckout: () => void;
  onGenerateInvoice: () => void;
  onSubmitUtr: (e: React.FormEvent) => void;
  onSaveSubscription: (e: React.FormEvent, applyPlan?: boolean) => void;
}

export function ClientBillingPanel({
  timezone,
  clientId,
  canManageBilling,
  usageSummary,
  invoices,
  cashfreeConfigured,
  directUpiConfigured,
  merchantUpiId,
  activeUpiInvoice,
  onSelectUpiInvoice,
  utrInput,
  onUtrInputChange,
  utrSubmitting,
  checkoutBusy,
  isSuperadmin,
  subPlan,
  onSubPlanChange,
  subCycle,
  onSubCycleChange,
  subPolicy,
  onSubPolicyChange,
  subEmail,
  onSubEmailChange,
  subGstin,
  onSubGstinChange,
  subSaving,
  onCheckout,
  onGenerateInvoice,
  onSubmitUtr,
  onSaveSubscription,
}: Props) {
  const invoiceDate = new Intl.DateTimeFormat('en-IN', { dateStyle: 'medium', timeZone: 'UTC' });
  const paymentHeading = useRef<HTMLHeadingElement>(null);
  const paymentInvoiceId = activeUpiInvoice?.id;

  useEffect(() => {
    if (paymentInvoiceId) paymentHeading.current?.focus();
  }, [paymentInvoiceId]);

  return (
    <div className="space-y-7">
      <BillingPlans
        summary={usageSummary}
        clientId={clientId}
        plan={subPlan}
        cycle={subCycle}
        onPlanChange={onSubPlanChange}
        onCycleChange={onSubCycleChange}
        canManageBilling={canManageBilling}
        paymentMethod={cashfreeConfigured ? 'cashfree' : directUpiConfigured ? 'upi' : null}
        busy={checkoutBusy}
        onCheckout={onCheckout}
      />

      {canManageBilling && activeUpiInvoice?.qr_data_uri && activeUpiInvoice.status === 'issued' && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4 space-y-3">
          <div className="flex flex-wrap items-start gap-4">
            <img
              src={activeUpiInvoice.qr_data_uri}
              alt="Direct UPI Payment QR"
              className="w-32 h-32 rounded-lg border border-portal-border bg-white p-1 shrink-0"
            />
            <div className="flex-1 min-w-[200px] space-y-2">
              <div className="flex items-center justify-between gap-2">
                <h2 ref={paymentHeading} tabIndex={-1} className="scroll-mt-20 font-semibold text-emerald-900">
                  Pay with UPI
                </h2>
                <button
                  type="button"
                  onClick={() => onSelectUpiInvoice(null)}
                  className="text-[11px] text-tx-tertiary hover:text-tx cursor-pointer"
                >
                  Dismiss
                </button>
              </div>
              <p className="text-sm font-semibold text-tx">
                Pay {invoiceAmount.format(activeUpiInvoice.total_inr)} to{' '}
                <span className="font-mono">{merchantUpiId}</span>
              </p>
              <p className="text-[11px] text-tx-secondary">
                Scan the QR code with your UPI app, then submit the transaction reference so payment can be confirmed.
              </p>
              {activeUpiInvoice.upi_uri && safeHref(activeUpiInvoice.upi_uri) !== '#' && (
                <a
                  href={safeHref(activeUpiInvoice.upi_uri)}
                  className="inline-flex h-8 px-3 items-center rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-medium"
                >
                  Open UPI App ↗
                </a>
              )}
            </div>
          </div>

          <form
            onSubmit={onSubmitUtr}
            className="flex flex-wrap gap-2 pt-2 border-t border-emerald-200/70"
          >
            <label htmlFor="client-billing-utr" className="w-full text-sm font-medium">UPI transaction reference (UTR)</label>
            <input
              id="client-billing-utr"
              type="text"
              required
              minLength={6}
              maxLength={32}
              value={utrInput}
              onChange={(e) => onUtrInputChange(e.target.value)}
              placeholder="Enter 12-digit UPI UTR / Ref #"
              className="flex-1 min-w-[180px] h-9 px-3 rounded-lg border border-portal-border-strong bg-white font-mono uppercase text-xs"
            />
            <button
              type="submit"
              disabled={utrSubmitting}
              className="h-9 px-4 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white text-xs font-medium cursor-pointer"
            >
              {utrSubmitting ? 'Submitting…' : 'Submit UTR'}
            </button>
          </form>
        </div>
      )}

      <div className="grid min-w-0 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(290px,0.52fr)]">
        <div className="min-w-0 space-y-4">
          <section className="overflow-hidden rounded-xl border border-portal-border bg-white" aria-labelledby="billing-invoices">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-portal-border px-4 py-3">
              <h2 id="billing-invoices" className="font-semibold text-tx">Invoices <span className="ml-1 text-sm font-normal text-tx-secondary">({invoices.length})</span></h2>
              {canManageBilling && (
                <button type="button" disabled={checkoutBusy} onClick={onGenerateInvoice} className="action-link action-link-secondary">Generate invoice</button>
              )}
            </div>
            {invoices.length === 0 ? (
              <div className="p-6 text-center text-xs text-tx-tertiary">
                No invoices issued yet.
              </div>
            ) : (
              <ScrollableTable label="Invoices" className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-portal-border text-xs text-tx-secondary bg-portal-surface">
                      <th scope="col" className="py-2 px-4">Invoice</th>
                      <th scope="col" className="py-2 px-3">Total</th>
                      <th scope="col" className="py-2 px-3">Status</th>
                      <th scope="col" className="py-2 px-4 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-portal-subtle">
                    {invoices.map((inv) => (
                      <tr key={inv.id}>
                        <td className="py-3 px-4 font-medium text-tx whitespace-nowrap">
                          {inv.invoice_number}
                          <span className="block text-xs font-normal text-tx-secondary">
                            {Number.isFinite(Date.parse(inv.created_at)) ? invoiceDate.format(new Date(inv.created_at)) : '—'}
                          </span>
                        </td>
                        <td className="py-2.5 px-3 tabular-nums font-medium text-tx">{invoiceAmount.format(inv.total_inr)}</td>
                        <td className="py-2.5 px-3">
                          <span
                            className={`px-2 py-1 rounded text-xs font-medium whitespace-nowrap border ${
                              inv.status === 'paid'
                                ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                                : inv.status === 'issued'
                                  ? 'bg-amber-50 text-amber-900 border-amber-200'
                                  : 'bg-portal-surface text-tx-secondary border-portal-border'
                            }`}
                          >
                            {inv.status === 'issued' && inv.upi_utr ? 'Payment under review' : invoiceStatus[inv.status]}
                          </span>
                          {inv.upi_utr && inv.status !== 'paid' && (
                            <span className="block mt-0.5 text-[10px] font-mono text-emerald-700">
                              UTR: {inv.upi_utr}
                            </span>
                          )}
                        </td>
                        <td className="py-2.5 px-4 text-right space-x-2 whitespace-nowrap">
                          {canManageBilling && inv.status === 'issued' && inv.qr_data_uri && (
                            <button
                              type="button"
                              onClick={() => {
                                onSelectUpiInvoice(inv);
                                onUtrInputChange(inv.upi_utr || '');
                              }}
                              className="text-emerald-700 hover:underline font-medium cursor-pointer"
                            >
                              {inv.upi_utr ? 'Manage UPI' : 'Pay UPI'}
                            </button>
                          )}
                          <a
                            href={safeHref(inv.pdf_url)}
                            target="_blank"
                            rel="noopener noreferrer"
                            aria-label={`View invoice ${inv.invoice_number} (opens in a new tab)`}
                            className="inline-flex min-h-11 items-center text-sr-indigo-700 underline underline-offset-4 font-medium"
                          >
                            View invoice
                          </a>
                          <a
                            href={safeHref(`${inv.pdf_url}?format=pdf`)}
                            aria-label={`Download PDF for invoice ${inv.invoice_number}`}
                            className="inline-flex min-h-11 items-center text-tx-secondary hover:text-tx underline underline-offset-4 font-medium"
                          >
                            Download PDF
                          </a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
              </ScrollableTable>
            )}
          </section>

          <details className="overflow-hidden rounded-xl border border-portal-border bg-white">
            <summary className="cursor-pointer px-4 py-3 text-sm font-semibold text-tx">Recent usage</summary>
            {!usageSummary?.recent_events.length ? (
              <div className="p-6 text-center text-xs text-tx-tertiary">
                No metered calls or messages recorded yet in this billing cycle.
              </div>
            ) : (
              <ScrollableTable label="Usage by service" className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-portal-border text-xs text-tx-secondary bg-portal-surface">
                      <th scope="col" className="py-2 px-4">Metric</th>
                      <th scope="col" className="py-2 px-3">Qty</th>
                      <th scope="col" className="py-2 px-3">Overage</th>
                      <th scope="col" className="py-2 px-4 text-right">Time</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-portal-subtle">
                    {usageSummary.recent_events.map((ev) => (
                      <tr key={ev.id}>
                        <td className="py-2.5 px-4 font-medium text-tx">{ev.metric_type}</td>
                        <td className="py-2.5 px-3 tabular-nums">{ev.quantity}</td>
                        <td className="py-2.5 px-3 tabular-nums">₹{ev.amount_inr.toFixed(2)}</td>
                        <td className="py-2.5 px-4 text-right text-tx-tertiary tabular-nums">
                          {formatSlotTime(ev.recorded_at, timezone)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
              </ScrollableTable>
            )}
          </details>
        </div>

        {canManageBilling && (
          <form
            onSubmit={(event) => onSaveSubscription(event, (event.nativeEvent as SubmitEvent).submitter?.getAttribute('value') === 'apply-plan')}
            className="min-w-0 overflow-hidden rounded-xl border border-portal-border bg-white"
          >
            <div className="border-b border-portal-border px-4 py-3">
              <h2 className="font-semibold text-tx">Billing preferences</h2>
            </div>
            <div className="space-y-4 p-4 text-sm">
              <label className="block font-medium" htmlFor="client-billing-panel-subPolicy">
                When the voice allowance runs out
                <select id="client-billing-panel-subPolicy" value={subPolicy} onChange={(e) => onSubPolicyChange(e.target.value as typeof subPolicy)} className="app-field mt-1 block">
                  <option value="auto_overage">Keep answering at the overage rate</option>
                  <option value="failover_cap">Transfer calls to your coordinator</option>
                </select>
              </label>
              <label className="block font-medium" htmlFor="client-billing-panel-subEmail">
                Billing email
                <input type="email" id="client-billing-panel-subEmail" value={subEmail} onChange={(e) => onSubEmailChange(e.target.value)} className="app-field mt-1 block" />
              </label>
              <label className="block font-medium" htmlFor="client-billing-panel-subGstin">
                Company GSTIN <span className="font-normal text-tx-secondary">(optional)</span>
                <input type="text" id="client-billing-panel-subGstin" value={subGstin} onChange={(e) => onSubGstinChange(e.target.value)} className="app-field mt-1 block uppercase" />
              </label>
              <div className="flex flex-wrap gap-2">
                <button type="submit" disabled={subSaving} className="action-link action-link-secondary">
                  {subSaving ? 'Saving…' : 'Save preferences'}
                </button>
                {isSuperadmin && usageSummary?.plan_catalog && (
                  <button type="submit" value="apply-plan" disabled={subSaving || (subPlan === usageSummary.subscription.plan_code && subCycle === usageSummary.subscription.billing_cycle)} className="action-link action-link-secondary">
                    Apply selected plan as admin
                  </button>
                )}
              </div>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
