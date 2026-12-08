import React, { useCallback, useEffect, useState } from 'react';
import {
  AdminUnitEconomicsResponse,
  operationsApi,
  ReleaseGatesResponse,
  SecurityAuditItem,
} from '../../lib/operationsApi';

interface Props {
  mode: 'economics' | 'audit';
  onNotify: (msg: string) => void;
}

export function AdminUnitEconomicsPanel({ mode, onNotify }: Props) {
  const [econ, setEcon] = useState<AdminUnitEconomicsResponse | null>(null);
  const [auditLogs, setAuditLogs] = useState<SecurityAuditItem[]>([]);
  const [gates, setGates] = useState<ReleaseGatesResponse | null>(null);
  const [gatesUnavailable, setGatesUnavailable] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [costClient, setCostClient] = useState('*');
  const [costCat, setCostCat] = useState('stt');
  const [costProvider, setCostProvider] = useState('Sarvam AI');
  const [costAmount, setCostAmount] = useState('');
  const [costRef, setCostRef] = useState('');

  const loadData = useCallback(async () => {
    setError(null);
    try {
      if (mode === 'economics') {
        const res = await operationsApi.getAdminUnitEconomics();
        setEcon(res);
      } else {
        setGates(null);
        setGatesUnavailable(false);
        const [logs, gatesRes] = await Promise.all([
          operationsApi.listAdminAuditLogs(),
          operationsApi.getReleaseGates().catch(() => null),
        ]);
        setAuditLogs(logs);
        setGates(gatesRes);
        setGatesUnavailable(gatesRes === null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load admin telemetry.');
    }
  }, [mode]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleRecordCost = async (e: React.FormEvent) => {
    e.preventDefault();
    const today = new Date().toISOString().slice(0, 10);
    try {
      await operationsApi.recordCost({
        client_id: costClient.trim() || '*',
        cost_category: costCat,
        provider_name: costProvider,
        amount_inr: Number(costAmount),
        cost_source: 'invoice_reconciled',
        period_start: today,
        period_end: today,
        external_reference: costRef,
      });
      setCostAmount('');
      setCostRef('');
      onNotify('Reconciled vendor cost recorded.');
      await loadData();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Failed recording cost entry.');
    }
  };

  const handleGlobalSweep = async () => {
    try {
      const res = await operationsApi.runAdminSweep();
      onNotify(`Global sweep ran: ${res.execution.completed} due workflows completed.`);
      await loadData();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Sweep failed.');
    }
  };

  if (error) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-4 text-xs text-rose-800">
        {error}
      </div>
    );
  }

  if (mode === 'audit') {
    return (
      <div className="space-y-5">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="font-matter font-semibold text-base text-tx">Platform Audit Logs &amp; Operations Sweep</h2>
            <p className="text-xs text-tx-secondary">Cross-tenant security events and manual recovery sweep trigger.</p>
          </div>
          <button
            type="button"
            onClick={handleGlobalSweep}
            className="h-8 px-3.5 rounded-lg bg-sr-indigo-600 hover:bg-sr-indigo-500 text-white text-xs font-medium cursor-pointer"
          >
            Run Global Recovery Sweep
          </button>
        </div>
        <section aria-labelledby="release-gates-heading" className="space-y-3">
          <h3 id="release-gates-heading" className="font-semibold text-tx">Release readiness</h3>
          {gatesUnavailable && <p role="alert" className="text-sm text-red-800">Release evidence could not be loaded.</p>}
          {!gates && !gatesUnavailable && <p role="status" className="text-sm">Loading release evidence…</p>}
          {gates && (
            <>
              <p className="text-xs text-tx-secondary break-all">
                Release commit {gates.release_commit || 'unassigned'}
              </p>
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                {(['A', 'B', 'C', 'D'] as const).map((key) => {
                  const gate = gates.gates[key];
                  return (
                    <div key={key} className="rounded-xl border border-[#e4e6ef] bg-white p-4 space-y-2 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <h4 className="font-semibold text-tx">{gate.name}</h4>
                        <span className={`px-2 py-0.5 rounded font-medium ${
                          gate.status === 'PASS' ? 'bg-emerald-50 text-emerald-800' : 'bg-amber-50 text-amber-900'
                        }`}>
                          {gate.status}
                        </span>
                      </div>
                      <dl className="space-y-1 text-tx-secondary">
                        {Object.entries(gate.evidence).map(([check, evidence]) => (
                          <div key={check} className="flex flex-wrap justify-between gap-x-2">
                            <dt>{check.replaceAll('_', ' ')}</dt>
                            <dd className="font-mono">{evidence.status}</dd>
                            {evidence.timestamp && evidence.environment && (
                              <dd className="w-full text-tx-secondary">{evidence.timestamp} · {evidence.environment}</dd>
                            )}
                          </div>
                        ))}
                      </dl>
                      {gate.blocking_reasons.length > 0 && (
                        <details className="text-tx-secondary">
                          <summary className="cursor-pointer font-medium">Blocking reasons</summary>
                          <ul className="list-disc pl-4">
                            {gate.blocking_reasons.map((reason) => <li key={reason}>{reason}</li>)}
                          </ul>
                        </details>
                      )}
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </section>
        <div className="rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-2 text-xs">
          {auditLogs.map((ev) => (
            <div key={ev.id} className="flex flex-wrap justify-between py-2 border-b border-[#f2f3f8]">
              <div>
                <span className="font-matter-semi-mono font-medium text-tx">{ev.event_type}</span>
                <span className="text-tx-secondary ml-2">[{ev.client_id}]</span>
                <span className="text-tx-tertiary ml-2">{ev.ip_address}</span>
              </div>
              <span className="font-matter-semi-mono text-[10px] text-tx-tertiary">{ev.created_at}</span>
            </div>
          ))}
          {auditLogs.length === 0 && <p className="text-tx-secondary">No platform security audit events logged yet.</p>}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {econ && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="rounded-xl border border-[#e4e6ef] bg-white p-4">
              <p className="font-matter-semi-mono text-[10px] uppercase text-tx-tertiary">Weekly Run-Rate vs ₹50k</p>
              <p className="font-matter font-semibold text-2xl text-tx mt-1 tabular-nums">
                ₹{econ.totals.weekly_revenue_run_rate_inr.toLocaleString('en-IN')}
              </p>
              <p className="text-[11px] text-tx-secondary mt-1">{econ.totals.target_attainment_pct}% of ₹50,000/wk</p>
            </div>
            <div className="rounded-xl border border-[#e4e6ef] bg-white p-4">
              <p className="font-matter-semi-mono text-[10px] uppercase text-tx-tertiary">MRR / ARR</p>
              <p className="font-matter font-semibold text-2xl text-tx mt-1 tabular-nums">
                ₹{econ.totals.mrr_inr.toLocaleString('en-IN')}
              </p>
              <p className="text-[11px] text-tx-secondary mt-1">ARR ₹{econ.totals.arr_inr.toLocaleString('en-IN')}</p>
            </div>
            <div className="rounded-xl border border-[#e4e6ef] bg-white p-4">
              <p className="font-matter-semi-mono text-[10px] uppercase text-tx-tertiary">Portfolio Gross Margin</p>
              <p className="font-matter font-semibold text-2xl text-emerald-700 mt-1 tabular-nums">
                {econ.totals.portfolio_gross_margin_pct === null ? '—' : `${econ.totals.portfolio_gross_margin_pct}%`}
              </p>
              <p className="text-[11px] text-tx-secondary mt-1">
                COGS ₹{econ.totals.total_cogs_inr.toLocaleString('en-IN')}
              </p>
            </div>
            <div className="rounded-xl border border-[#e4e6ef] bg-white p-4">
              <p className="font-matter-semi-mono text-[10px] uppercase text-tx-tertiary">Margin Alerts</p>
              <p className="font-matter font-semibold text-2xl text-amber-700 mt-1 tabular-nums">
                {econ.totals.tenants_with_cost_alerts}
              </p>
              <p className="text-[11px] text-tx-secondary mt-1">Tenants below 65% target</p>
            </div>
          </div>

          <div className="rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-3">
            <h3 className="font-matter font-semibold text-sm text-tx">Record Reconciled Provider Cost</h3>
            <form onSubmit={handleRecordCost} className="grid grid-cols-2 md:grid-cols-6 gap-2 text-xs">
              <input
                type="text"
                value={costClient}
                onChange={(e) => setCostClient(e.target.value)}
                placeholder="client_id or *"
                className="h-8 px-2.5 rounded-lg border border-[#dcdfe9]"
              />
              <select
                value={costCat}
                onChange={(e) => setCostCat(e.target.value)}
                className="h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white"
              >
                <option value="stt">stt</option>
                <option value="llm">llm</option>
                <option value="tts">tts</option>
                <option value="voice_cloning">voice_cloning</option>
                <option value="livekit">livekit</option>
                <option value="inbound_voice">inbound_voice</option>
                <option value="whatsapp">whatsapp</option>
                <option value="sms">sms</option>
                <option value="hosting">hosting</option>
                <option value="database">database</option>
                <option value="sales_cac">sales_cac</option>
                <option value="onboarding">onboarding</option>
              </select>
              <input
                type="text"
                required
                value={costProvider}
                onChange={(e) => setCostProvider(e.target.value)}
                placeholder="Provider"
                className="h-8 px-2.5 rounded-lg border border-[#dcdfe9]"
              />
              <input
                type="number"
                required
                min="0"
                step="0.01"
                value={costAmount}
                onChange={(e) => setCostAmount(e.target.value)}
                placeholder="Amount (INR)"
                className="h-8 px-2.5 rounded-lg border border-[#dcdfe9]"
              />
              <input
                type="text"
                value={costRef}
                onChange={(e) => setCostRef(e.target.value)}
                placeholder="Invoice Ref"
                className="h-8 px-2.5 rounded-lg border border-[#dcdfe9]"
              />
              <button
                type="submit"
                className="h-8 px-3 rounded-lg bg-sr-indigo-600 text-white font-medium cursor-pointer"
              >
                Record Cost
              </button>
            </form>
          </div>

          <div className="rounded-xl border border-[#e4e6ef] bg-white p-5">
            <h3 className="font-matter font-semibold text-sm text-tx mb-3">Tenant Profitability Matrix</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-[#e4e6ef] text-tx-tertiary font-matter-semi-mono text-[10px] uppercase">
                    <th className="py-2 pr-3">Tenant</th>
                    <th className="py-2 pr-3">Plan</th>
                    <th className="py-2 pr-3">Cost Basis</th>
                    <th className="py-2 pr-3">Revenue</th>
                    <th className="py-2 pr-3">COGS</th>
                    <th className="py-2 pr-3">Margin %</th>
                    <th className="py-2">Alerts</th>
                  </tr>
                </thead>
                <tbody>
                  {econ.tenants.map((t) => (
                    <tr key={t.client_id} className="border-b border-[#f2f3f8]">
                      <td className="py-2 pr-3 font-medium text-tx">{t.client_id}</td>
                      <td className="py-2 pr-3">{t.plan_code}</td>
                      <td className="py-2 pr-3 font-matter-semi-mono text-[11px]">{t.cost_basis}</td>
                      <td className="py-2 pr-3 tabular-nums">₹{t.total_revenue_inr.toLocaleString('en-IN')}</td>
                      <td className="py-2 pr-3 tabular-nums">₹{t.authoritative_operating_cogs_inr.toLocaleString('en-IN')}</td>
                      <td className="py-2 pr-3 tabular-nums">{t.gross_margin_pct === null ? '—' : `${t.gross_margin_pct}%`}</td>
                      <td className="py-2 text-amber-700">{t.cost_alerts.join(' ') || 'OK'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
