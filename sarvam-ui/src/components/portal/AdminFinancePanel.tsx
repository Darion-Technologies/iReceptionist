import { ScrollableTable } from '../ui/ScrollableTable';
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { localDateIso, localMonthIso } from '../../lib/navigation';
import {
  AdminFinanceResponse,
  ApiSubscriptionItem,
  operationsApi,
} from '../../lib/operationsApi';

interface Props {
  onNotify: (msg: string) => void;
}

const SERVICE_CATEGORIES = [
  'stt',
  'llm',
  'tts',
  'voice_cloning',
  'livekit',
  'inbound_voice',
  'outbound_voice',
  'whatsapp',
  'sms',
  'hosting',
  'database',
  'payment_processing',
  'support',
  'onboarding',
  'sales_cac',
  'other',
] as const;

const BUDGET_CATEGORIES = ['all', ...SERVICE_CATEGORIES] as const;

const COST_CATEGORIES = [
  'stt',
  'llm',
  'tts',
  'voice_cloning',
  'livekit',
  'inbound_voice',
  'outbound_voice',
  'whatsapp',
  'sms',
  'hosting',
  'database',
  'payment_processing',
  'support',
  'onboarding',
  'sales_cac',
  'telephony_did_rental',
] as const;

export function AdminFinancePanel({ onNotify }: Props) {
  const [month, setMonth] = useState(() => localMonthIso());
  const [data, setData] = useState<AdminFinanceResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  // API Subscription Form state
  const [editingSubId, setEditingSubId] = useState<string | null>(null);
  const [vendorName, setVendorName] = useState('');
  const [serviceCat, setServiceCat] = useState<string>('llm');
  const [planName, setPlanName] = useState('');
  const [billingCycle, setBillingCycle] = useState<ApiSubscriptionItem['billing_cycle']>('monthly');
  const [currency, setCurrency] = useState<'INR' | 'USD'>('INR');
  const [amountOriginal, setAmountOriginal] = useState('');
  const [fxRate, setFxRate] = useState('84.5');
  const [creditBalance, setCreditBalance] = useState('0');
  const [lowThreshold, setLowThreshold] = useState('0');
  const [renewalDate, setRenewalDate] = useState('');
  const [autoRenew, setAutoRenew] = useState(true);
  const [subStatus, setSubStatus] = useState<ApiSubscriptionItem['status']>('active');
  const [ownerEmail, setOwnerEmail] = useState('');
  const [subNotes, setSubNotes] = useState('');

  // Budget Form state
  const [budgetCat, setBudgetCat] = useState<string>('all');
  const [budgetAmount, setBudgetAmount] = useState('');
  const [warnPct, setWarnPct] = useState('80');
  const [budgetNotes, setBudgetNotes] = useState('');

  // Cost Ledger Form state
  const [costClient, setCostClient] = useState('*');
  const [costCat, setCostCat] = useState<string>('llm');
  const [costProvider, setCostProvider] = useState('');
  const [costAmount, setCostAmount] = useState('');
  const [costRef, setCostRef] = useState('');
  const [costFilter, setCostFilter] = useState('');

  const loadFinance = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await operationsApi.getAdminFinance(month);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load API subscriptions & finance ledger.');
    } finally {
      setLoading(false);
    }
  }, [month]);

  useEffect(() => {
    loadFinance();
  }, [loadFinance]);

  const resetSubForm = () => {
    setEditingSubId(null);
    setVendorName('');
    setServiceCat('llm');
    setPlanName('');
    setBillingCycle('monthly');
    setCurrency('INR');
    setAmountOriginal('');
    setFxRate('84.5');
    setCreditBalance('0');
    setLowThreshold('0');
    setRenewalDate('');
    setAutoRenew(true);
    setSubStatus('active');
    setOwnerEmail('');
    setSubNotes('');
  };

  const startEditSub = (s: ApiSubscriptionItem) => {
    setEditingSubId(s.id);
    setVendorName(s.vendor_name);
    setServiceCat(s.service_category);
    setPlanName(s.plan_name);
    setBillingCycle(s.billing_cycle);
    setCurrency(s.currency);
    setAmountOriginal(String(s.amount_original));
    setFxRate(String(s.fx_rate_to_inr));
    setCreditBalance(String(s.credit_balance_inr));
    setLowThreshold(String(s.low_credit_threshold_inr));
    setRenewalDate(s.next_renewal_date);
    setAutoRenew(s.auto_renew);
    setSubStatus(s.status);
    setOwnerEmail(s.owner_email);
    setSubNotes(s.notes);
  };

  const handleSaveSub = async (e: React.FormEvent) => {
    e.preventDefault();
    const payload = {
      vendor_name: vendorName.trim(),
      service_category: serviceCat,
      plan_name: planName.trim(),
      billing_cycle: billingCycle,
      currency,
      amount_original: Number(amountOriginal || 0),
      fx_rate_to_inr: currency === 'INR' ? 1 : Number(fxRate || 84.5),
      credit_balance_inr: Number(creditBalance || 0),
      low_credit_threshold_inr: Number(lowThreshold || 0),
      next_renewal_date: renewalDate.trim(),
      auto_renew: autoRenew,
      status: subStatus,
      owner_email: ownerEmail.trim(),
      notes: subNotes.trim(),
    };
    try {
      if (editingSubId) {
        await operationsApi.updateApiSubscription(editingSubId, payload);
        onNotify(`Updated ${payload.vendor_name} API subscription.`);
      } else {
        await operationsApi.createApiSubscription(payload);
        onNotify(`Added ${payload.vendor_name} API subscription.`);
      }
      resetSubForm();
      await loadFinance();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to save API subscription.');
    }
  };

  const handleDeleteSub = async (sub: ApiSubscriptionItem) => {
    if (!window.confirm(`Remove ${sub.vendor_name} subscription?`)) return;
    try {
      await operationsApi.deleteApiSubscription(sub.id);
      onNotify(`Removed ${sub.vendor_name}.`);
      await loadFinance();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to remove subscription.');
    }
  };

  const handleSaveBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await operationsApi.upsertBudget({
        budget_month: month,
        cost_category: budgetCat,
        budget_inr: Number(budgetAmount || 0),
        warn_threshold_pct: Number(warnPct || 80),
        notes: budgetNotes.trim(),
      });
      setBudgetAmount('');
      setBudgetNotes('');
      onNotify(`Saved ${month} budget for ${budgetCat}.`);
      await loadFinance();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to save budget.');
    }
  };

  const handleDeleteBudget = async (id: string) => {
    try {
      await operationsApi.deleteBudget(id);
      onNotify('Budget removed.');
      await loadFinance();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to remove budget.');
    }
  };

  const handleRecordCost = async (e: React.FormEvent) => {
    e.preventDefault();
    const today = localDateIso();
    const periodDate = today.startsWith(month) ? today : `${month}-01`;
    try {
      await operationsApi.recordCost({
        client_id: costClient.trim() || '*',
        cost_category: costCat,
        provider_name: costProvider.trim(),
        amount_inr: Number(costAmount),
        cost_source: 'invoice_reconciled',
        period_start: periodDate,
        period_end: periodDate,
        external_reference: costRef.trim(),
      });
      setCostProvider('');
      setCostAmount('');
      setCostRef('');
      onNotify('Expense entry recorded in ledger.');
      await loadFinance();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to record expense.');
    }
  };

  const handleDeleteCost = async (id: string) => {
    if (!window.confirm('Delete this expense entry from the finance ledger?')) return;
    try {
      await operationsApi.deleteCost(id);
      onNotify('Expense entry deleted.');
      await loadFinance();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to delete expense.');
    }
  };

  const filteredCosts = useMemo(() => {
    const rows = data?.recent_costs ?? [];
    const q = costFilter.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((c) =>
      `${c.client_id} ${c.cost_category} ${c.provider_name} ${c.external_reference}`
        .toLowerCase()
        .includes(q)
    );
  }, [data?.recent_costs, costFilter]);

  const exportLedgerCsv = () => {
    const rows = filteredCosts;
    const header = ['id', 'client_id', 'cost_category', 'provider_name', 'amount_inr', 'cost_source', 'period_start', 'period_end', 'external_reference'];
    const csv = [
      header.join(','),
      ...rows.map((r) =>
        [
          r.id,
          r.client_id,
          r.cost_category,
          `"${(r.provider_name || '').replace(/"/g, '""')}"`,
          r.amount_inr,
          r.cost_source,
          r.period_start,
          r.period_end,
          `"${(r.external_reference || '').replace(/"/g, '""')}"`,
        ].join(',')
      ),
    ].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `ireceptionist-finance-ledger-${month}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (error) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-4 text-xs text-rose-800 flex items-center justify-between">
        <span>{error}</span>
        <button type="button" onClick={loadFinance} className="underline cursor-pointer">
          Retry
        </button>
      </div>
    );
  }

  const s = data?.summary;

  return (
    <div className="space-y-6">
      {/* Month & Export Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#e4e6ef] bg-white px-4 py-3">
        <div>
          <h2 className="font-matter font-semibold text-sm text-tx">
            API Subscriptions, Budgets &amp; Finance Control
          </h2>
          <p className="text-[11px] text-tx-secondary">
            Manage upstream API vendors, prepaid credit balances, monthly category budgets, and P&amp;L cashflow.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <label className="text-tx-secondary" htmlFor="finance-month">
            Period:
          </label>
          <input
            id="finance-month"
            type="month"
            value={month}
            onChange={(e) => setMonth(e.target.value)}
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white text-xs"
          />
          <button
            type="button"
            onClick={exportLedgerCsv}
            className="h-8 px-3 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-xs font-medium text-tx cursor-pointer"
          >
            Export CSV ↓
          </button>
        </div>
      </div>

      {/* Finance KPI Cards */}
      {s && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
          <div className="rounded-xl border border-[#e4e6ef] bg-white px-4 py-3.5">
            <span className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
              Collected ({month}) / Receivables
            </span>
            <p className="font-semibold text-xl text-emerald-700 mt-1 tabular-nums">
              ₹{s.collected_month_inr.toLocaleString('en-IN')}
            </p>
            <p className="text-[11px] text-tx-secondary mt-1">
              All-time ₹{s.collected_all_time_inr.toLocaleString('en-IN')} · Due ₹{s.pending_receivables_inr.toLocaleString('en-IN')}
            </p>
          </div>
          <div className="rounded-xl border border-[#e4e6ef] bg-white px-4 py-3.5">
            <span className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
              API Subscriptions Run-Rate
            </span>
            <p className="font-semibold text-xl text-tx mt-1 tabular-nums">
              ₹{s.api_monthly_run_rate_inr.toLocaleString('en-IN')}/mo
            </p>
            <p className="text-[11px] text-tx-secondary mt-1">
              Credits ₹{s.total_api_credits_inr.toLocaleString('en-IN')} ·{' '}
              <span className={s.low_credit_alerts_count > 0 ? 'text-rose-700 font-medium' : ''}>
                {s.low_credit_alerts_count} low-credit alert(s)
              </span>
            </p>
          </div>
          <div className="rounded-xl border border-[#e4e6ef] bg-white px-4 py-3.5">
            <span className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
              Monthly Spend vs Budget
            </span>
            <p className="font-semibold text-xl text-tx mt-1 tabular-nums">
              ₹{s.month_recorded_spend_inr.toLocaleString('en-IN')}
              {s.total_budget_inr > 0 ? (
                <span className="text-xs font-normal text-tx-tertiary">
                  {' '}
                  / ₹{s.total_budget_inr.toLocaleString('en-IN')}
                </span>
              ) : null}
            </p>
            <p className="text-[11px] text-tx-secondary mt-1">
              {s.budget_utilization_pct === null
                ? 'No monthly budget cap set'
                : `${s.budget_utilization_pct}% used · ${s.over_budget_count} over · ${s.warn_budget_count} warn`}
            </p>
          </div>
          <div className="rounded-xl border border-[#e4e6ef] bg-white px-4 py-3.5">
            <span className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
              Net Operating Run-Rate
            </span>
            <p
              className={`font-semibold text-xl mt-1 tabular-nums ${
                s.net_operating_run_rate_inr >= 0 ? 'text-emerald-700' : 'text-rose-700'
              }`}
            >
              ₹{s.net_operating_run_rate_inr.toLocaleString('en-IN')}/mo
            </p>
            <p className="text-[11px] text-tx-secondary mt-1">
              MRR ₹{s.mrr_inr.toLocaleString('en-IN')} · Month Cashflow ₹{s.net_cashflow_month_inr.toLocaleString('en-IN')}
            </p>
          </div>
        </div>
      )}

      {/* 1. API & VENDOR SUBSCRIPTIONS */}
      <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
        <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex items-center justify-between">
          <div>
            <h3 className="font-matter font-semibold text-sm text-tx">
              API &amp; Infrastructure Subscriptions ({data?.api_subscriptions.length ?? 0})
            </h3>
            <p className="text-[11px] text-tx-tertiary">
              Track Sarvam AI, LiveKit, Deepgram, Groq, OpenAI, Plivo/Exotel, Twilio, Supabase, AWS &amp; SaaS renewals.
            </p>
          </div>
          {editingSubId && (
            <button
              type="button"
              onClick={resetSubForm}
              className="text-xs text-tx-secondary hover:underline cursor-pointer"
            >
              Cancel Edit
            </button>
          )}
        </div>

        <form onSubmit={handleSaveSub} className="p-4 border-b border-[#eef0f6] bg-[#fcfcfe] grid grid-cols-2 md:grid-cols-6 gap-2.5 text-xs">
          <input
            type="text"
            required
            value={vendorName}
            onChange={(e) => setVendorName(e.target.value)}
            placeholder="Vendor (e.g. Sarvam AI)"
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
          />
          <select
            aria-label="Service category"
            value={serviceCat}
            onChange={(e) => setServiceCat(e.target.value)}
            className="h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white"
          >
            {SERVICE_CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <input
            type="text"
            value={planName}
            onChange={(e) => setPlanName(e.target.value)}
            placeholder="Plan / Tier"
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
          />
          <select
            aria-label="Billing cycle"
            value={billingCycle}
            onChange={(e) => setBillingCycle(e.target.value as ApiSubscriptionItem['billing_cycle'])}
            className="h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white"
          >
            <option value="monthly">monthly</option>
            <option value="annual">annual</option>
            <option value="usage_prepaid">usage_prepaid</option>
            <option value="pay_as_you_go">pay_as_you_go</option>
          </select>
          <div className="flex gap-1.5">
            <select
              aria-label="API Subscription Currency"
              value={currency}
              onChange={(e) => setCurrency(e.target.value as 'INR' | 'USD')}
              className="h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white"
            >
              <option value="INR">INR</option>
              <option value="USD">USD</option>
            </select>
            <input
              type="number"
              min="0"
              step="0.01"
              required
              value={amountOriginal}
              onChange={(e) => setAmountOriginal(e.target.value)}
              placeholder="Amount"
              className="w-full h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white"
            />
          </div>
          {currency === 'USD' ? (
            <input
              type="number"
              min="1"
              step="0.01"
              value={fxRate}
              onChange={(e) => setFxRate(e.target.value)}
              placeholder="FX to INR (84.5)"
              className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
            />
          ) : (
            <input
              type="date"
              value={renewalDate}
              onChange={(e) => setRenewalDate(e.target.value)}
              title="Next renewal date"
              className="h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white"
            />
          )}

          <input
            type="number"
            min="0"
            step="0.01"
            value={creditBalance}
            onChange={(e) => setCreditBalance(e.target.value)}
            placeholder="Prepaid Credit (INR)"
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
          />
          <input
            type="number"
            min="0"
            step="0.01"
            value={lowThreshold}
            onChange={(e) => setLowThreshold(e.target.value)}
            placeholder="Low Credit Alert (INR)"
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
          />
          <select
            aria-label="Subscription status"
            value={subStatus}
            onChange={(e) => setSubStatus(e.target.value as ApiSubscriptionItem['status'])}
            className="h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white"
          >
            <option value="active">active</option>
            <option value="trial">trial</option>
            <option value="paused">paused</option>
            <option value="cancelled">cancelled</option>
          </select>
          <input
            type="email"
            value={ownerEmail}
            onChange={(e) => setOwnerEmail(e.target.value)}
            placeholder="Account owner email"
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
          />
          <label className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white flex items-center gap-2 text-tx-secondary cursor-pointer">
            <input
              type="checkbox"
              checked={autoRenew}
              onChange={(e) => setAutoRenew(e.target.checked)}
            />
            <span>Auto-renew</span>
          </label>
          <button
            type="submit"
            className="h-8 px-3 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white font-medium cursor-pointer"
          >
            {editingSubId ? 'Update API Sub' : '+ Add API Sub'}
          </button>
        </form>

        <ScrollableTable label="Provider budgets" className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b border-[#e4e6ef] text-xs text-tx-secondary bg-[#fafbfe]">
                <th scope="col" className="py-2.5 px-4">Vendor &amp; Plan</th>
                <th scope="col" className="py-2.5 px-3">Category</th>
                <th scope="col" className="py-2.5 px-3">Billing</th>
                <th scope="col" className="py-2.5 px-3">Monthly Equiv.</th>
                <th scope="col" className="py-2.5 px-3">Credits</th>
                <th scope="col" className="py-2.5 px-3">Renewal</th>
                <th scope="col" className="py-2.5 px-3">Status</th>
                <th scope="col" className="py-2.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#eef0f6]">
              {(data?.api_subscriptions ?? []).map((sub) => (
                <tr key={sub.id} className="hover:bg-[#fafbfe]">
                  <td className="py-2.5 px-4">
                    <div className="font-medium text-tx">{sub.vendor_name}</div>
                    <div className="text-[11px] text-tx-tertiary">
                      {sub.plan_name || 'Standard'}{sub.owner_email ? ` · ${sub.owner_email}` : ''}
                    </div>
                  </td>
                  <td className="py-2.5 px-3 font-mono text-[11px] text-tx-secondary">{sub.service_category}</td>
                  <td className="py-2.5 px-3 text-tx-secondary">
                    {sub.currency} {sub.amount_original.toLocaleString('en-IN')} / {sub.billing_cycle}
                  </td>
                  <td className="py-2.5 px-3 tabular-nums font-medium text-tx">
                    ₹{sub.monthly_equivalent_inr.toLocaleString('en-IN')}/mo
                  </td>
                  <td className="py-2.5 px-3 tabular-nums">
                    <span>₹{sub.credit_balance_inr.toLocaleString('en-IN')}</span>
                    {sub.low_credit_alert && (
                      <span className="ml-1.5 px-1.5 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 text-[10px] font-matter-semi-mono uppercase">
                        Low
                      </span>
                    )}
                  </td>
                  <td className="py-2.5 px-3 text-tx-tertiary tabular-nums">
                    {sub.next_renewal_date || '—'} {sub.auto_renew ? '· Auto' : ''}
                  </td>
                  <td className="py-2.5 px-3">
                    <span
                      className={`px-2 py-0.5 rounded text-[10px] font-matter-semi-mono uppercase border ${
                        sub.status === 'active'
                          ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                          : sub.status === 'paused'
                          ? 'bg-amber-50 text-amber-800 border-amber-200'
                          : 'bg-[#f4f5f8] text-tx-secondary border-[#dcdfe9]'
                      }`}
                    >
                      {sub.status}
                    </span>
                  </td>
                  <td className="py-2.5 px-4 text-right whitespace-nowrap space-x-1.5">
                    <button
                      type="button"
                      onClick={() => startEditSub(sub)}
                      className="px-2 py-1 rounded border border-[#dcdfe9] hover:bg-[#f4f5f8] text-[11px] text-tx cursor-pointer"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteSub(sub)}
                      className="px-2 py-1 rounded border border-red-200 hover:bg-red-50 text-[11px] text-red-700 cursor-pointer"
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
              {!loading && (data?.api_subscriptions ?? []).length === 0 && (
                <tr>
                  <td colSpan={8} className="py-6 text-center text-xs text-tx-tertiary">
                    No API subscriptions registered yet. Add Sarvam AI, LiveKit, Plivo, Deepgram, or cloud hosts above.
                  </td>
                </tr>
              )}
            </tbody>
        </ScrollableTable>
      </div>

      {/* 2. MONTHLY BUDGETS & SPEND ALERTS */}
      <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
        <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe]">
          <h3 className="font-matter font-semibold text-sm text-tx">
            Monthly Budgets &amp; Spend Thresholds ({month})
          </h3>
        </div>
        <form onSubmit={handleSaveBudget} className="p-4 border-b border-[#eef0f6] bg-[#fcfcfe] grid grid-cols-2 md:grid-cols-5 gap-2.5 text-xs">
          <select
            aria-label="Budget category"
            value={budgetCat}
            onChange={(e) => setBudgetCat(e.target.value)}
            className="h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white"
          >
            {BUDGET_CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c === 'all' ? 'all (overall cap)' : c}
              </option>
            ))}
          </select>
          <input
            type="number"
            min="0"
            step="0.01"
            required
            value={budgetAmount}
            onChange={(e) => setBudgetAmount(e.target.value)}
            placeholder="Monthly Budget (INR)"
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
          />
          <input
            type="number"
            min="1"
            max="100"
            value={warnPct}
            onChange={(e) => setWarnPct(e.target.value)}
            placeholder="Alert % (80)"
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
          />
          <input
            type="text"
            value={budgetNotes}
            onChange={(e) => setBudgetNotes(e.target.value)}
            placeholder="Notes / owner"
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
          />
          <button
            type="submit"
            className="h-8 px-3 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white font-medium cursor-pointer"
          >
            Set / Update Budget
          </button>
        </form>

        <div className="p-4 space-y-3">
          {(data?.budgets ?? []).map((b) => {
            const barWidth = Math.min(100, Math.max(0, b.utilization_pct));
            const barColor =
              b.status === 'over_budget'
                ? 'bg-rose-600'
                : b.status === 'warning'
                ? 'bg-amber-500'
                : 'bg-emerald-600';
            return (
              <div key={b.id} className="rounded-lg border border-[#eef0f6] p-3 space-y-2 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-semibold text-tx">{b.cost_category}</span>
                    <span
                      className={`px-2 py-0.5 rounded text-[10px] font-matter-semi-mono uppercase border ${
                        b.status === 'over_budget'
                          ? 'bg-rose-50 text-rose-700 border-rose-200'
                          : b.status === 'warning'
                          ? 'bg-amber-50 text-amber-800 border-amber-200'
                          : 'bg-emerald-50 text-emerald-700 border-emerald-200'
                      }`}
                    >
                      {b.status.replace('_', ' ')} ({b.utilization_pct}%)
                    </span>
                    {b.notes && <span className="text-tx-tertiary">· {b.notes}</span>}
                  </div>
                  <div className="flex items-center gap-3 tabular-nums">
                    <span className="text-tx-secondary">
                      Spend: <strong className="text-tx">₹{b.actual_spend_inr.toLocaleString('en-IN')}</strong> / ₹
                      {b.budget_inr.toLocaleString('en-IN')}
                    </span>
                    <span className="text-tx-tertiary">
                      Committed Subs: ₹{b.committed_api_mrr_inr.toLocaleString('en-IN')}/mo
                    </span>
                    <button
                      type="button"
                      onClick={() => handleDeleteBudget(b.id)}
                      className="text-[11px] text-red-700 hover:underline cursor-pointer"
                    >
                      Remove
                    </button>
                  </div>
                </div>
                <div className="h-2 w-full rounded-full bg-[#eef0f6] overflow-hidden">
                  <div className={`h-full rounded-full ${barColor}`} style={{ width: `${barWidth}%` }} />
                </div>
              </div>
            );
          })}
          {!loading && (data?.budgets ?? []).length === 0 && (
            <p className="text-center text-xs text-tx-tertiary py-3">
              No monthly budgets configured for {month}. Set an overall or per-category cap above.
            </p>
          )}
        </div>
      </div>

      {/* 3. EXPENSE & FINANCE LEDGER */}
      <div className="rounded-xl border border-[#e4e6ef] bg-white overflow-hidden">
        <div className="px-4 py-3 border-b border-[#e4e6ef] bg-[#fafbfe] flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-matter font-semibold text-sm text-tx">
            Finance &amp; Provider Expense Ledger ({filteredCosts.length})
          </h3>
          <input
            type="text"
            value={costFilter}
            onChange={(e) => setCostFilter(e.target.value)}
            placeholder="Filter vendor, category, tenant, ref..."
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white text-xs w-64"
          />
        </div>

        <form onSubmit={handleRecordCost} className="p-4 border-b border-[#eef0f6] bg-[#fcfcfe] grid grid-cols-2 md:grid-cols-6 gap-2 text-xs">
          <input
            type="text"
            value={costClient}
            onChange={(e) => setCostClient(e.target.value)}
            placeholder="client_id or *"
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
          />
          <select
            aria-label="Cost category"
            value={costCat}
            onChange={(e) => setCostCat(e.target.value)}
            className="h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white"
          >
            {COST_CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <input
            type="text"
            required
            value={costProvider}
            onChange={(e) => setCostProvider(e.target.value)}
            placeholder="Vendor / Provider"
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
          />
          <input
            type="number"
            required
            min="0"
            step="0.01"
            value={costAmount}
            onChange={(e) => setCostAmount(e.target.value)}
            placeholder="Amount (INR)"
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
          />
          <input
            type="text"
            value={costRef}
            onChange={(e) => setCostRef(e.target.value)}
            placeholder="Invoice / UTR Ref"
            className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
          />
          <button
            type="submit"
            className="h-8 px-3 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white font-medium cursor-pointer"
          >
            + Record Expense
          </button>
        </form>

        <ScrollableTable label="Financial records" className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b border-[#e4e6ef] text-xs text-tx-secondary bg-[#fafbfe]">
                <th scope="col" className="py-2.5 px-4">Provider</th>
                <th scope="col" className="py-2.5 px-3">Category</th>
                <th scope="col" className="py-2.5 px-3">Scope</th>
                <th scope="col" className="py-2.5 px-3">Period</th>
                <th scope="col" className="py-2.5 px-3">Reference</th>
                <th scope="col" className="py-2.5 px-3">Amount (INR)</th>
                <th scope="col" className="py-2.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#eef0f6]">
              {filteredCosts.map((c) => (
                <tr key={c.id} className="hover:bg-[#fafbfe]">
                  <td className="py-2.5 px-4 font-medium text-tx">{c.provider_name || '—'}</td>
                  <td className="py-2.5 px-3 font-mono text-[11px] text-tx-secondary">{c.cost_category}</td>
                  <td className="py-2.5 px-3 font-mono text-[11px] text-sr-indigo-800">{c.client_id}</td>
                  <td className="py-2.5 px-3 text-tx-tertiary tabular-nums">
                    {c.period_start === c.period_end ? c.period_end : `${c.period_start} → ${c.period_end}`}
                  </td>
                  <td className="py-2.5 px-3 font-mono text-[11px] text-tx-tertiary">{c.external_reference || '—'}</td>
                  <td className="py-2.5 px-3 tabular-nums font-semibold text-tx">
                    ₹{Number(c.amount_inr).toLocaleString('en-IN')}
                  </td>
                  <td className="py-2.5 px-4 text-right">
                    <button
                      type="button"
                      onClick={() => handleDeleteCost(c.id)}
                      className="px-2 py-1 rounded border border-red-200 hover:bg-red-50 text-[11px] text-red-700 cursor-pointer"
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
              {!loading && filteredCosts.length === 0 && (
                <tr>
                  <td colSpan={7} className="py-6 text-center text-xs text-tx-tertiary">
                    No vendor expenses recorded yet.
                  </td>
                </tr>
              )}
            </tbody>
        </ScrollableTable>
      </div>
    </div>
  );
}
