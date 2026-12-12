import { Link } from 'react-router-dom';
import type { BillingCycle, BillingPlan, BillingPlanCode, ClientUsageSummary } from '../../lib/api';

const formatCount = new Intl.NumberFormat('en-IN').format;
const formatPrice = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 2,
  minimumFractionDigits: 0,
}).format;
const plans = ['pilot', 'starter', 'growth', 'enterprise'] as const;
const recurring = ['starter', 'growth', 'enterprise'] as const;
const guidance = {
  starter: 'Start with one business line.',
  growth: 'Cover more daily calls and follow-ups.',
  enterprise: 'Give several teams or locations more capacity.',
};
const subscriptionStatus: Record<string, string> = {
  trialing: 'Trial',
  active: 'Active',
  past_due: 'Past due',
  paused: 'Paused',
  cancelled: 'Cancelled',
};

interface BillingPlansProps {
  summary: ClientUsageSummary | null;
  clientId: string;
  plan: BillingPlanCode;
  cycle: BillingCycle;
  onPlanChange: (value: BillingPlanCode) => void;
  onCycleChange: (value: BillingCycle) => void;
  canManageBilling: boolean;
  paymentMethod: 'cashfree' | 'upi' | null;
  busy: boolean;
  onCheckout: () => void;
}

function UsageMeter({ label, used, limit }: { label: string; used: number; limit: number }) {
  const available = Math.max(0, limit - used);
  const filled = limit > 0 ? Math.min(100, (used / limit) * 100) : 0;
  return (
    <div>
      <div className="flex flex-wrap justify-between gap-x-3 gap-y-1 text-sm">
        <span>{label}</span>
        <span className="tabular-nums text-indigo-100">{formatCount(used)} of {formatCount(limit)} used</span>
      </div>
      <div className="mt-2 h-1.5 overflow-hidden rounded bg-indigo-950/75" aria-hidden="true">
        <div className="h-full rounded bg-[#a5b4fc]" style={{ width: `${filled}%` }} />
      </div>
      <p className="mt-1.5 text-xs leading-relaxed text-indigo-100">
        {used > limit ? `${formatCount(used - limit)} above the included allowance` : `${formatCount(available)} included remaining`}
      </p>
    </div>
  );
}

function PlanChoice({
  id, spec, cycle, selected, current, next, onChange,
}: {
  id: Exclude<BillingPlanCode, 'pilot'>;
  spec: BillingPlan;
  cycle: BillingCycle;
  selected: boolean;
  current: boolean;
  next: boolean;
  onChange: () => void;
}) {
  const annual = cycle === 'annual';
  const monthlyRate = annual ? spec.annual_monthly_inr : spec.monthly_price_inr;
  const saving = (spec.monthly_price_inr - spec.annual_monthly_inr) * 12;

  return (
    <label className="relative block min-w-0">
      <input
        className="peer sr-only"
        type="radio"
        name="billing-plan-choice"
        value={id}
        aria-label={spec.name}
        aria-describedby={`billing-offer-${id} billing-allowance-${id}`}
        checked={selected}
        onChange={onChange}
      />
      <span className={`flex h-full cursor-pointer flex-col gap-4 rounded-xl border bg-white p-4 shadow-xs transition-colors hover:border-sr-indigo-400 peer-focus-visible:outline-2 peer-focus-visible:outline-offset-4 peer-focus-visible:outline-sr-indigo-700 sm:p-5 ${selected ? 'border-sr-indigo-700 ring-1 ring-sr-indigo-700' : 'border-portal-border-strong'}`}>
        <span className="flex min-h-7 flex-wrap items-center justify-between gap-2 text-sm">
          <span className="font-semibold text-tx">{spec.name}</span>
          {current && <span className="rounded bg-portal-bg px-2 py-1 text-xs text-tx-secondary">Current plan</span>}
          {next && <span className="rounded bg-sr-indigo-100 px-2 py-1 text-xs font-medium text-sr-indigo-900">Next tier</span>}
        </span>
        <span className="text-sm leading-relaxed text-tx-secondary">{guidance[id]}</span>
        <span id={`billing-offer-${id}`}>
          <span className="block">
            <strong className="text-[clamp(1.35rem,3vw,1.85rem)] leading-tight tracking-tight tabular-nums">{formatPrice(monthlyRate)}</strong>
            <span className="ml-1 text-sm text-tx-secondary">/ month</span>
          </span>
          <span className="mt-1 block text-xs text-tx-secondary">
            {annual ? `${formatPrice(monthlyRate * 12)} billed yearly` : 'Billed monthly'}
          </span>
          {annual && saving > 0 && (
            <span className="mt-1 block text-xs font-semibold text-emerald-800">Save {formatPrice(saving)} a year vs monthly</span>
          )}
        </span>
        <span id={`billing-allowance-${id}`} className="flex grow flex-col gap-2 border-t border-portal-border pt-4 text-sm text-tx-secondary">
          <span><strong className="font-semibold text-tx">{formatCount(spec.included_voice_minutes)}</strong> voice minutes</span>
          <span><strong className="font-semibold text-tx">{formatCount(spec.included_notifications)}</strong> WhatsApp or SMS confirmations</span>
          <span><strong className="font-semibold text-tx">{formatCount(spec.included_dids)}</strong> {spec.included_dids === 1 ? 'phone line' : 'phone lines'}</span>
          <span><strong className="font-semibold text-tx">{formatPrice(spec.overage_rate_inr)}</strong> per extra voice minute</span>
        </span>
        <span className={`flex min-h-11 items-center justify-center gap-2 rounded-lg border px-3 text-sm font-semibold ${selected ? 'border-sr-indigo-200 bg-sr-indigo-50 text-sr-indigo-900' : 'border-portal-border-strong text-tx'}`}>
          <span aria-hidden="true" className={`h-3.5 w-3.5 rounded-full border ${selected ? 'border-[4px] border-sr-indigo-700 bg-white' : 'border-slate-500'}`} />
          {selected ? `${spec.name} selected` : `Select ${spec.name}`}
        </span>
      </span>
    </label>
  );
}

export function BillingPlans({
  summary, clientId, plan, cycle, onPlanChange, onCycleChange, canManageBilling, paymentMethod, busy, onCheckout,
}: BillingPlansProps) {
  const subscription = summary?.subscription;
  const catalog = summary?.plan_catalog;
  const next = subscription ? plans[plans.indexOf(subscription.plan_code) + 1] : undefined;
  const nextPlan = next && catalog ? catalog[next] : null;
  const moreMinutes = nextPlan && subscription ? nextPlan.included_voice_minutes - subscription.included_voice_minutes : 0;
  const moreMessages = nextPlan && subscription ? nextPlan.included_notifications - subscription.included_notifications : 0;
  const selected = catalog?.[plan];
  const annual = cycle === 'annual' && plan !== 'pilot';
  const charge = selected ? (annual ? selected.annual_monthly_inr * 12 : selected.monthly_price_inr) : 0;
  const stayOnPlan = plan === subscription?.plan_code && cycle === subscription.billing_cycle;

  return (
    <>
      <section className="grid min-w-0 gap-6 overflow-hidden rounded-2xl bg-[#171942] p-5 text-white md:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)] md:p-7" aria-labelledby="billing-overview">
        <div className="flex min-w-0 flex-col justify-between gap-6">
          <div>
            <div className="mb-4 flex items-center gap-1.5" aria-hidden="true">
              {[8, 17, 27, 15, 7].map((height) => (
                <span key={height} className="w-1.5 rounded-full bg-[#a5b4fc]" style={{ height }} />
              ))}
            </div>
            <h2 id="billing-overview" className="max-w-lg text-3xl font-semibold leading-[1.1] tracking-tight sm:text-4xl">
              More room to answer.<br />More chances to book.
            </h2>
            <p className="mt-3 max-w-lg text-sm leading-relaxed text-indigo-100 sm:text-base">
              {nextPlan && moreMinutes > 0 && moreMessages > 0
                ? `Move to ${nextPlan.name} for ${formatCount(moreMinutes)} more included voice minutes and ${formatCount(moreMessages)} more confirmations per cycle.`
                : 'See how much of your allowance you use and choose the capacity your workspace needs.'}
            </p>
          </div>
          {catalog && <a href="#compare-billing-plans" className="inline-flex min-h-11 w-fit items-center rounded-lg bg-white px-4 text-sm font-semibold text-[#171942] hover:bg-indigo-100">Compare plans <span aria-hidden="true" className="ml-3">↓</span></a>}
        </div>
        {summary && subscription ? (
          <div className="min-w-0 space-y-4 rounded-xl border border-indigo-300/30 bg-white/10 p-4 sm:p-5">
            <div className="flex flex-wrap justify-between gap-2">
              <div>
                <p className="text-xs text-indigo-100">Your current plan</p>
                <p className="mt-1 text-xl font-semibold">{subscription.plan_name}</p>
              </div>
              <p className="h-fit rounded-lg bg-indigo-200/15 px-2.5 py-1 text-xs font-medium text-indigo-50">{subscriptionStatus[subscription.status] ?? subscription.status}</p>
            </div>
            <UsageMeter label="Voice minutes" used={summary.usage.voice_minutes_used} limit={subscription.included_voice_minutes} />
            <UsageMeter label="WhatsApp and SMS confirmations" used={summary.usage.notifications_used} limit={subscription.included_notifications} />
            <p className="flex flex-wrap justify-between gap-2 border-t border-indigo-300/30 pt-3 text-sm text-indigo-100">
              <span>Overage this cycle</span><strong className="text-white">{formatPrice(summary.usage.overage_inr)}</strong>
            </p>
          </div>
        ) : <p role="status" className="text-sm text-indigo-100">Current billing details are unavailable.</p>}
      </section>

      {catalog && selected && (
        <section id="compare-billing-plans" aria-labelledby="billing-comparison" className="scroll-mt-20 space-y-4">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <h2 id="billing-comparison" className="text-2xl font-semibold tracking-tight">Make room for your next busy month</h2>
              <p className="mt-1 text-sm leading-relaxed text-tx-secondary">Compare included capacity. Choose annual billing to see the exact savings and yearly charge.</p>
            </div>
            <fieldset className="shrink-0">
              <legend className="sr-only">Billing cycle</legend>
              <div className="flex rounded-lg border border-portal-border-strong bg-white p-1">
                {(['monthly', 'annual'] as const).map((option) => (
                  <label key={option} className="cursor-pointer">
                    <input
                      className="peer sr-only"
                      type="radio"
                      name="billing-cycle-choice"
                      value={option}
                      checked={cycle === option}
                      disabled={option === 'annual' && plan === 'pilot'}
                      onChange={() => onCycleChange(option)}
                    />
                    <span className="flex min-h-10 items-center rounded-md px-3 text-sm font-semibold capitalize text-tx-secondary peer-checked:bg-sr-indigo-700 peer-checked:text-white peer-disabled:cursor-default peer-disabled:opacity-55 peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-sr-indigo-700">{option}</span>
                  </label>
                ))}
              </div>
              {plan === 'pilot' && <p className="mt-1 text-xs text-tx-secondary">Annual billing applies to recurring plans.</p>}
            </fieldset>
          </div>

          <fieldset className="min-w-0">
            <legend className="sr-only">Choose a plan</legend>
            <div className="grid items-stretch gap-3 md:grid-cols-3">
              {recurring.map((id) => (
                <PlanChoice key={id} id={id} spec={catalog[id]} cycle={cycle} selected={plan === id} current={subscription?.plan_code === id} next={next === id} onChange={() => onPlanChange(id)} />
              ))}
            </div>
            <label className="mt-3 flex min-h-12 cursor-pointer flex-wrap items-center gap-x-3 gap-y-1 rounded-lg border border-portal-border bg-white px-3 py-2 text-sm leading-relaxed">
              <input
                type="radio"
                name="billing-plan-choice"
                value="pilot"
                aria-label={catalog.pilot.name}
                aria-describedby="billing-offer-pilot"
                checked={plan === 'pilot'}
                onChange={() => {
                  onPlanChange('pilot');
                  onCycleChange('monthly');
                }}
                className="h-4 w-4 shrink-0 accent-sr-indigo-700"
              />
              <span className="font-semibold">{catalog.pilot.name}</span>
              <span id="billing-offer-pilot" className="text-tx-secondary">{formatPrice(catalog.pilot.monthly_price_inr)} · {formatCount(catalog.pilot.included_voice_minutes)} voice minutes · {formatCount(catalog.pilot.included_notifications)} confirmations</span>
            </label>
          </fieldset>

          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-sr-indigo-200 bg-sr-indigo-50 p-4 sm:p-5">
            <div aria-live="polite">
              <p className="text-sm font-semibold text-sr-indigo-900">{selected.name} · {plan === 'pilot' ? 'Pilot' : annual ? 'Annual billing' : 'Monthly billing'}</p>
              <p className="mt-1 text-xl font-semibold tabular-nums text-tx">{formatPrice(charge)} <span className="text-sm font-normal text-tx-secondary">{plan === 'pilot' ? 'for the pilot' : annual ? 'per year' : 'per month'}</span></p>
              <p className="mt-1 text-xs text-tx-secondary">Before applicable GST.</p>
            </div>
            <div className="space-y-1.5">
              {canManageBilling && paymentMethod ? (
                <>
                  <button type="button" onClick={onCheckout} disabled={busy} className="action-link action-link-primary">
                    {busy ? 'Preparing payment…' : paymentMethod === 'upi' ? 'Create UPI payment invoice' : stayOnPlan ? 'Continue to checkout' : 'Continue with ' + selected.name}
                  </button>
                  <p className="text-xs text-tx-secondary">Plan changes take effect after payment is confirmed.</p>
                </>
              ) : (
                <>
                  <p className="text-sm font-medium text-tx">
                    {canManageBilling ? 'Online payment is unavailable for this workspace.' : 'A workspace admin can change the plan.'}
                  </p>
                  {canManageBilling && <Link className="text-sm font-semibold text-sr-indigo-800 underline underline-offset-4" to={`/client/${encodeURIComponent(clientId)}?section=support`}>Contact billing support</Link>}
                </>
              )}
            </div>
          </div>
        </section>
      )}
    </>
  );
}
