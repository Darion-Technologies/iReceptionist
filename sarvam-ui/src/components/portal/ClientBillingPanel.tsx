import React from 'react';
import { ClientUsageSummary, formatSlotTime, InvoiceItem, safeHref } from '../../lib/api';

interface Props {
  timezone: string;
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
  onSaveSubscription: (e: React.FormEvent) => void;
}

export function ClientBillingPanel({
  timezone,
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
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      <div className="lg:col-span-7 space-y-4">
        <div className="rounded-xl border border-portal-border bg-white p-5 space-y-4 text-xs">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="font-matter font-semibold text-sm text-tx">
                Current Plan: {usageSummary?.subscription.plan_name ?? 'Growth'} (
                {usageSummary?.subscription.billing_cycle ?? 'monthly'})
              </h2>
              <p className="text-[11px] text-tx-tertiary">
                ₹{(usageSummary?.subscription.monthly_price_inr ?? 12999).toLocaleString('en-IN')}/mo · Overage ₹
                {usageSummary?.subscription.overage_rate_inr ?? 11}/min
              </p>
            </div>
            <span className="px-2 py-0.5 rounded-md bg-sr-indigo-50 text-sr-indigo-800 border border-sr-indigo-200 text-[10.5px] font-matter-semi-mono uppercase">
              {usageSummary?.subscription.status ?? 'trialing'}
            </span>
          </div>

          <div className="space-y-3">
            <div>
              <div className="flex justify-between mb-1">
                <span className="font-medium text-tx">Answered Voice Minutes</span>
                <span className="tabular-nums text-tx-secondary">
                  {usageSummary?.usage.voice_minutes_used ?? 0} /{' '}
                  {usageSummary?.subscription.included_voice_minutes ?? 1500} mins (
                  {usageSummary?.usage.minutes_pct ?? 0}%)
                </span>
              </div>
              <div className="h-2 rounded-full bg-portal-subtle overflow-hidden">
                <div
                  className="h-full bg-sr-indigo-700 rounded-full transition-all"
                  style={{ width: `${Math.min(100, usageSummary?.usage.minutes_pct ?? 0)}%` }}
                />
              </div>
            </div>

            <div>
              <div className="flex justify-between mb-1">
                <span className="font-medium text-tx">WhatsApp &amp; SMS Confirmations</span>
                <span className="tabular-nums text-tx-secondary">
                  {usageSummary?.usage.notifications_used ?? 0} /{' '}
                  {usageSummary?.subscription.included_notifications ?? 1000} alerts (
                  {usageSummary?.usage.notifications_pct ?? 0}%)
                </span>
              </div>
              <div className="h-2 rounded-full bg-portal-subtle overflow-hidden">
                <div
                  className="h-full bg-emerald-700 rounded-full transition-all"
                  style={{ width: `${Math.min(100, usageSummary?.usage.notifications_pct ?? 0)}%` }}
                />
              </div>
            </div>
          </div>

          <div className="rounded-lg bg-portal-surface border border-portal-border p-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="text-tx-secondary block">Accrued Cycle Overage Charges</span>
              <span className="font-semibold text-sm text-tx tabular-nums">
                ₹{(usageSummary?.usage.overage_inr ?? 0).toFixed(2)}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={checkoutBusy}
                onClick={onCheckout}
                className="h-8 px-3 rounded-lg bg-emerald-700 hover:bg-emerald-800 disabled:opacity-60 text-white text-xs font-medium cursor-pointer"
              >
                {checkoutBusy
                  ? 'Connecting…'
                  : !cashfreeConfigured && directUpiConfigured
                  ? 'Pay via UPI QR (0% Fee)'
                  : usageSummary?.subscription.cashfree_order_id
                  ? 'Pay / Upgrade via Cashfree'
                  : 'Pay with Cashfree (UPI / Cards)'}
              </button>
              <button
                type="button"
                disabled={checkoutBusy}
                onClick={onGenerateInvoice}
                className="h-8 px-3 rounded-lg border border-portal-border-strong bg-white hover:bg-portal-bg disabled:opacity-60 text-xs font-medium text-tx cursor-pointer"
              >
                + Generate GST Invoice
              </button>
            </div>
          </div>

          {activeUpiInvoice && activeUpiInvoice.qr_data_uri && activeUpiInvoice.status !== 'paid' && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4 space-y-3">
              <div className="flex flex-wrap items-start gap-4">
                <img
                  src={activeUpiInvoice.qr_data_uri}
                  alt="Direct UPI Payment QR"
                  className="w-32 h-32 rounded-lg border border-portal-border bg-white p-1 shrink-0"
                />
                <div className="flex-1 min-w-[200px] space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[10.5px] font-matter-semi-mono uppercase text-emerald-800">
                      Direct UPI Pay · {activeUpiInvoice.invoice_number}
                    </span>
                    <button
                      type="button"
                      onClick={() => onSelectUpiInvoice(null)}
                      className="text-[11px] text-tx-tertiary hover:text-tx cursor-pointer"
                    >
                      Dismiss
                    </button>
                  </div>
                  <p className="text-sm font-semibold text-tx">
                    Pay ₹{activeUpiInvoice.total_inr.toFixed(2)} to{' '}
                    <span className="font-mono">{merchantUpiId}</span>
                  </p>
                  <p className="text-[11px] text-tx-secondary">
                    Scan with GPay, PhonePe, Paytm, or BHIM. After paying, submit your 12-digit UTR below so our desk confirms and activates your plan.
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
                <input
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
        </div>

        {/* GST Tax Invoices Table */}
        <div className="rounded-xl border border-portal-border bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-portal-border bg-portal-surface flex items-center justify-between">
            <h3 className="font-matter font-semibold text-sm text-tx">GST Tax Invoices ({invoices.length})</h3>
            <span className="text-[11px] text-tx-tertiary font-matter-semi-mono">SAC 998314 · 18% GST</span>
          </div>
          {invoices.length === 0 ? (
            <div className="p-6 text-center text-xs text-tx-tertiary">
              No invoices issued yet. Click &quot;Pay with Cashfree (UPI / Cards)&quot; or &quot;+ Generate GST Invoice&quot;.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-portal-border text-[10.5px] font-matter-semi-mono uppercase text-tx-tertiary bg-portal-surface">
                    <th className="py-2 px-4">Invoice #</th>
                    <th className="py-2 px-3">Total (incl. GST)</th>
                    <th className="py-2 px-3">Status</th>
                    <th className="py-2 px-4 text-right">Receipt</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-portal-subtle">
                  {invoices.map((inv) => (
                    <tr key={inv.id}>
                      <td className="py-2.5 px-4 font-mono font-medium text-tx">
                        {inv.invoice_number}
                        {inv.plan_code && (
                          <span className="ml-1.5 text-[10px] font-sans uppercase text-tx-tertiary">
                            ({inv.plan_code})
                          </span>
                        )}
                      </td>
                      <td className="py-2.5 px-3 tabular-nums font-medium text-tx">₹{inv.total_inr.toFixed(2)}</td>
                      <td className="py-2.5 px-3">
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-matter-semi-mono uppercase border ${
                            inv.status === 'paid'
                              ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                              : 'bg-amber-50 text-amber-800 border-amber-200'
                          }`}
                        >
                          {inv.status}
                        </span>
                        {inv.upi_utr && inv.status !== 'paid' && (
                          <span className="block mt-0.5 text-[10px] font-mono text-emerald-700">
                            UTR: {inv.upi_utr}
                          </span>
                        )}
                      </td>
                      <td className="py-2.5 px-4 text-right space-x-2 whitespace-nowrap">
                        {inv.status !== 'paid' && inv.qr_data_uri && (
                          <button
                            type="button"
                            onClick={() => {
                              onSelectUpiInvoice(inv);
                              onUtrInputChange(inv.upi_utr || '');
                            }}
                            className="text-emerald-700 hover:underline font-medium cursor-pointer"
                          >
                            Pay UPI
                          </button>
                        )}
                        <a
                          href={safeHref(inv.pdf_url)}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-sr-indigo-700 hover:underline font-medium"
                        >
                          View ↗
                        </a>
                        <a
                          href={safeHref(`${inv.pdf_url}?format=pdf`)}
                          className="text-tx-secondary hover:text-tx underline font-medium"
                        >
                          PDF ↓
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-portal-border bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-portal-border bg-portal-surface">
            <h3 className="font-matter font-semibold text-sm text-tx">Recent Usage Ledger</h3>
          </div>
          {!usageSummary?.recent_events.length ? (
            <div className="p-6 text-center text-xs text-tx-tertiary">
              No metered calls or messages recorded yet in this billing cycle.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-portal-border text-[10.5px] font-matter-semi-mono uppercase text-tx-tertiary bg-portal-surface">
                    <th className="py-2 px-4">Metric</th>
                    <th className="py-2 px-3">Qty</th>
                    <th className="py-2 px-3">Overage</th>
                    <th className="py-2 px-4 text-right">Time</th>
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
              </table>
            </div>
          )}
        </div>
      </div>

      <form
        onSubmit={onSaveSubscription}
        className="lg:col-span-5 rounded-xl border border-portal-border bg-white overflow-hidden h-fit"
      >
        <div className="px-4 py-3 border-b border-portal-border bg-portal-surface">
          <h2 className="font-matter font-semibold text-sm text-tx">Plan, Overages &amp; GST Details</h2>
        </div>
        <div className="p-4 space-y-3 text-xs">
          <div>
            <label className="block font-medium text-tx mb-1">SaaS Plan Tier</label>
            <select
              value={subPlan}
              onChange={(e) => onSubPlanChange(e.target.value as typeof subPlan)}
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong bg-white"
            >
              <option value="pilot">14-Day Pilot (₹999 · 100 mins)</option>
              <option value="starter">Starter (₹4,999/mo · 400 mins)</option>
              <option value="growth">Growth (₹12,999/mo · 1,500 mins)</option>
              <option value="enterprise">Enterprise (₹29,999/mo · 4,500 mins)</option>
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-tx mb-1">Billing Cycle</label>
              <select
                value={subCycle}
                onChange={(e) => onSubCycleChange(e.target.value as typeof subCycle)}
                className="w-full h-9 px-3 rounded-lg border border-portal-border-strong bg-white"
              >
                <option value="monthly">Monthly</option>
                <option value="annual">Annual (20% Off)</option>
              </select>
            </div>
            <div>
              <label className="block font-medium text-tx mb-1">At 100% Quota</label>
              <select
                value={subPolicy}
                onChange={(e) => onSubPolicyChange(e.target.value as typeof subPolicy)}
                className="w-full h-9 px-3 rounded-lg border border-portal-border-strong bg-white"
              >
                <option value="auto_overage">Allow Overage</option>
                <option value="failover_cap">Transfer to RM</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block font-medium text-tx mb-1">Billing Email</label>
            <input
              type="email"
              value={subEmail}
              onChange={(e) => onSubEmailChange(e.target.value)}
              placeholder="accounts@company.in"
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong"
            />
          </div>
          <div>
            <label className="block font-medium text-tx mb-1">Company GSTIN (Optional)</label>
            <input
              type="text"
              value={subGstin}
              onChange={(e) => onSubGstinChange(e.target.value)}
              placeholder="36AABCU9603R1ZM"
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong uppercase font-mono"
            />
          </div>
          {(cashfreeConfigured || directUpiConfigured) && !isSuperadmin && (
            <p className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-2.5 py-2">
              Plan tier and cycle upgrades activate once payment is confirmed via{' '}
              {cashfreeConfigured ? 'Cashfree checkout' : 'Direct UPI QR & UTR'} on the left.
            </p>
          )}
          <button
            type="submit"
            disabled={subSaving}
            className="w-full h-9 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white font-medium cursor-pointer"
          >
            {subSaving
              ? 'Saving…'
              : (cashfreeConfigured || directUpiConfigured) && !isSuperadmin
              ? 'Save Overage & GST Settings'
              : 'Update Plan & Quotas'}
          </button>
        </div>
      </form>
    </div>
  );
}
