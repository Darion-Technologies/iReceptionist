import { ScrollableTable } from '../ui/ScrollableTable';
import { useCallback, useEffect, useState } from 'react';
import {
  ClientBiResponse,
  operationsApi,
  OpportunityItem,
  TenantUnitEconomics,
  WorkflowRunItem,
} from '../../lib/operationsApi';

interface Props {
  clientId: string;
  onNotify: (msg: string) => void;
}

export function RecoveryAndBiPanel({ clientId, onNotify }: Props) {
  const [bi, setBi] = useState<ClientBiResponse | null>(null);
  const [econ, setEcon] = useState<TenantUnitEconomics | null>(null);
  const [opps, setOpps] = useState<OpportunityItem[]>([]);
  const [workflows, setWorkflows] = useState<WorkflowRunItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [biRes, econRes, oppRes, wfRes] = await Promise.all([
        operationsApi.getBi(clientId),
        operationsApi.getUnitEconomics(clientId),
        operationsApi.listOpportunities(clientId),
        operationsApi.listWorkflows(clientId),
      ]);
      setBi(biRes);
      setEcon(econRes);
      setOpps(oppRes);
      setWorkflows(wfRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load Business Intelligence & Recovery data.');
    }
  }, [clientId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleScan = async () => {
    setBusy(true);
    try {
      const res = await operationsApi.scanOpportunities(clientId);
      onNotify(
        `Scanned ${clientId}: ${res.newly_detected} new opportunities, ${res.workflows_planned} workflows planned.`
      );
      await loadAll();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Opportunity scan failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleRunDue = async () => {
    setBusy(true);
    try {
      const res = await operationsApi.runDueWorkflows(clientId);
      onNotify(`Executed due workflows: ${res.completed} completed, ${res.retried} retried.`);
      await loadAll();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Workflow execution failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleWfAction = async (
    wfId: string,
    action: 'approve' | 'pause' | 'resume' | 'cancel'
  ) => {
    setBusy(true);
    try {
      await operationsApi.workflowAction(clientId, wfId, action);
      onNotify(`Workflow ${action} action applied.`);
      await loadAll();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : `Failed to ${action} workflow.`);
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyOutcome = async (opp: OpportunityItem) => {
    setBusy(true);
    try {
      await operationsApi.verifyOutcome(clientId, opp.id, opp.potential_value_inr || 0);
      onNotify('Outcome independently verified and attributed.');
      await loadAll();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Outcome verification failed.');
    } finally {
      setBusy(false);
    }
  };

  if (error) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-4 text-xs text-rose-800 flex items-center justify-between">
        <span>{error}</span>
        <button
          type="button"
          onClick={loadAll}
          className="px-3 py-1.5 rounded-lg bg-white border border-rose-200 font-medium cursor-pointer"
        >
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header Actions */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-matter font-semibold text-base text-tx">
            Business Intelligence, Opportunity Recovery &amp; Workflows
          </h2>
          <p className="text-xs text-tx-secondary mt-0.5">
            Estimated pipeline values are strictly separated from independently verified financial outcomes.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={handleScan}
            className="h-8 px-3.5 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f9] text-xs font-medium cursor-pointer disabled:opacity-60"
          >
            Scan Opportunities
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={handleRunDue}
            className="h-8 px-3.5 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white text-xs font-medium cursor-pointer disabled:opacity-60"
          >
            Run Due Workflows
          </button>
        </div>
      </div>

      {/* Phase 21 Outcome KPIs */}
      {bi && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <div className="rounded-xl border border-[#e4e6ef] bg-white p-4">
            <p className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
              Response Rate
            </p>
            <p className="font-matter font-semibold text-2xl text-tx mt-1 tabular-nums">
              {bi.metrics.call_response_rate_pct === null ? '—' : `${bi.metrics.call_response_rate_pct}%`}
            </p>
            <p className="text-[11px] text-tx-secondary mt-1">
              {bi.metrics.total_calls} calls · {bi.metrics.missed_calls} missed
            </p>
          </div>
          <div className="rounded-xl border border-[#e4e6ef] bg-white p-4">
            <p className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
              Recovered / Detected
            </p>
            <p className="font-matter font-semibold text-2xl text-emerald-700 mt-1 tabular-nums">
              {bi.funnel.opportunities_recovered} / {bi.funnel.opportunities_detected}
            </p>
            <p className="text-[11px] text-tx-secondary mt-1">
              {bi.metrics.pending_follow_ups} pending follow-up
            </p>
          </div>
          <div className="rounded-xl border border-[#e4e6ef] bg-white p-4">
            <p className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
              Estimated Pipeline (Unverified)
            </p>
            <p className="font-matter font-semibold text-2xl text-amber-700 mt-1 tabular-nums">
              ₹{bi.metrics.estimated_pipeline_value_inr.toLocaleString('en-IN')}
            </p>
            <p className="text-[11px] text-tx-secondary mt-1">
              {bi.metrics.nurture_leads} nurture · {bi.metrics.qualified_leads} qualified
            </p>
          </div>
          <div className="rounded-xl border border-[#e4e6ef] bg-white p-4">
            <p className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
              Verified Financial Impact
            </p>
            <p className="font-matter font-semibold text-2xl text-sr-indigo-700 mt-1 tabular-nums">
              ₹{bi.metrics.verified_financial_impact_inr.toLocaleString('en-IN')}
            </p>
            <p className="text-[11px] text-tx-secondary mt-1">
              Comm. spend: ₹{bi.metrics.communication_expenditure_inr.toLocaleString('en-IN')}
            </p>
          </div>
        </div>
      )}

      {/* Actionable Briefing + Tenant Unit Economics */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7 rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-3">
          <h3 className="font-matter font-semibold text-sm text-tx">Actionable Management Briefing</h3>
          {!bi || bi.briefing.length === 0 ? (
            <p className="text-xs text-tx-secondary">
              No unresolved operational bottlenecks detected in this workspace right now.
            </p>
          ) : (
            <div className="space-y-2.5">
              {bi.briefing.map((item, idx) => (
                <div
                  key={`${item.title}-${idx}`}
                  className="rounded-lg border border-[#e4e6ef] bg-[#fafbfe] p-3 text-xs space-y-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-tx">{item.title}</span>
                    <span className="font-matter-semi-mono text-[10px] uppercase px-2 py-0.5 rounded bg-white border border-[#dcdfe9]">
                      {item.severity}
                    </span>
                  </div>
                  <p className="text-tx-secondary">{item.recommendation}</p>
                  <p className="font-matter-semi-mono text-[10px] text-tx-tertiary truncate">
                    Evidence IDs: {item.evidence_ids.join(', ')}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-5 rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="font-matter font-semibold text-sm text-tx">Unit Economics</h3>
            {econ && (
              <span className="font-matter-semi-mono text-[10px] uppercase px-2 py-0.5 rounded bg-[#f4f5f9] text-tx-secondary">
                {econ.cost_basis}
              </span>
            )}
          </div>
          {econ ? (
            <div className="space-y-2 text-xs">
              <div className="flex justify-between py-1 border-b border-[#f0f1f6]">
                <span className="text-tx-secondary">Direct Gross Margin</span>
                <span className="font-semibold tabular-nums text-tx">
                  {econ.gross_margin_pct === null ? '—' : `${econ.gross_margin_pct}%`} (Target {econ.target_gross_margin_pct}%)
                </span>
              </div>
              <div className="flex justify-between py-1 border-b border-[#f0f1f6]">
                <span className="text-tx-secondary">Cost / Voice Minute</span>
                <span className="tabular-nums">
                  {econ.unit_costs.cost_per_minute_inr === null ? '—' : `₹${econ.unit_costs.cost_per_minute_inr}`}
                </span>
              </div>
              <div className="flex justify-between py-1 border-b border-[#f0f1f6]">
                <span className="text-tx-secondary">Cost / Qualified Lead</span>
                <span className="tabular-nums">
                  {econ.unit_costs.cost_per_qualified_lead_inr === null
                    ? '—'
                    : `₹${econ.unit_costs.cost_per_qualified_lead_inr}`}
                </span>
              </div>
              <div className="flex justify-between py-1 border-b border-[#f0f1f6]">
                <span className="text-tx-secondary">Cost / Verified Outcome</span>
                <span className="tabular-nums">
                  {econ.unit_costs.cost_per_verified_outcome_inr === null
                    ? '—'
                    : `₹${econ.unit_costs.cost_per_verified_outcome_inr}`}
                </span>
              </div>
              {econ.cost_alerts.length > 0 && (
                <div className="rounded-lg bg-amber-50 border border-amber-200 p-2.5 text-amber-900">
                  {econ.cost_alerts.join(' ')}
                </div>
              )}
            </div>
          ) : (
            <p className="text-xs text-tx-secondary">Loading economics…</p>
          )}
        </div>
      </div>

      {/* Opportunities Table */}
      <div className="rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-3">
        <h3 className="font-matter font-semibold text-sm text-tx">Opportunity Recovery Queue ({opps.length})</h3>
        {opps.length === 0 ? (
          <p className="text-xs text-tx-secondary">No opportunities queued. Click &ldquo;Scan Opportunities&rdquo; to evaluate recent calls, leads, bookings, and tickets.</p>
        ) : (
          <ScrollableTable label="Daily performance" className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-[#e4e6ef] text-tx-tertiary font-matter-semi-mono text-[10px] uppercase">
                  <th scope="col" className="py-2 pr-3">Event</th>
                  <th scope="col" className="py-2 pr-3">Customer</th>
                  <th scope="col" className="py-2 pr-3">Rule</th>
                  <th scope="col" className="py-2 pr-3">State</th>
                  <th scope="col" className="py-2 pr-3">Owner</th>
                  <th scope="col" className="py-2 text-right">Verify Outcome</th>
                </tr>
              </thead>
              <tbody>
                {opps.map((o) => (
                  <tr key={o.id} className="border-b border-[#f2f3f8]">
                    <td className="py-2.5 pr-3 font-medium text-tx">
                      {o.source_event_type} <span className="text-tx-tertiary">({o.priority})</span>
                    </td>
                    <td className="py-2.5 pr-3 tabular-nums text-tx-secondary">{o.customer_id}</td>
                    <td className="py-2.5 pr-3 font-matter-semi-mono text-[11px] text-tx-tertiary">{o.detection_rule}</td>
                    <td className="py-2.5 pr-3">
                      <span className="px-2 py-0.5 rounded bg-[#f4f5f9] text-tx-secondary font-medium">
                        {o.state}
                      </span>
                    </td>
                    <td className="py-2.5 pr-3 text-tx-secondary">{o.assigned_employee || 'Unassigned'}</td>
                    <td className="py-2.5 text-right">
                      {o.state !== 'recovered' && o.state !== 'closed' ? (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleVerifyOutcome(o)}
                          className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-800 text-white text-[11px] cursor-pointer"
                        >
                          Mark Verified
                        </button>
                      ) : (
                        <span className="text-emerald-700 font-medium">Verified</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
          </ScrollableTable>
        )}
      </div>

      {/* Durable Workflows Table */}
      <div className="rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-3">
        <h3 className="font-matter font-semibold text-sm text-tx">Durable Workflow Executions ({workflows.length})</h3>
        {workflows.length === 0 ? (
          <p className="text-xs text-tx-secondary">No workflow runs scheduled yet.</p>
        ) : (
          <ScrollableTable label="Lead conversion" className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-[#e4e6ef] text-tx-tertiary font-matter-semi-mono text-[10px] uppercase">
                  <th scope="col" className="py-2 pr-3">Workflow</th>
                  <th scope="col" className="py-2 pr-3">Tier</th>
                  <th scope="col" className="py-2 pr-3">State</th>
                  <th scope="col" className="py-2 pr-3">Attempts</th>
                  <th scope="col" className="py-2 text-right">Controls</th>
                </tr>
              </thead>
              <tbody>
                {workflows.map((w) => (
                  <tr key={w.id} className="border-b border-[#f2f3f8]">
                    <td className="py-2.5 pr-3 font-medium text-tx">
                      {w.workflow_type} <span className="text-tx-tertiary">v{w.definition_version}</span>
                    </td>
                    <td className="py-2.5 pr-3 tabular-nums">Tier {w.action_tier}</td>
                    <td className="py-2.5 pr-3">
                      <span className="px-2 py-0.5 rounded bg-[#f4f5f9] text-tx-secondary">{w.state}</span>
                    </td>
                    <td className="py-2.5 pr-3 tabular-nums text-tx-secondary">
                      {w.attempt_count}/{w.max_attempts}
                    </td>
                    <td className="py-2.5 text-right space-x-1.5">
                      {w.state === 'awaiting_approval' && (
                        <button
                          type="button"
                          onClick={() => handleWfAction(w.id, 'approve')}
                          className="px-2 py-1 rounded bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white text-[11px] cursor-pointer"
                        >
                          Approve
                        </button>
                      )}
                      {(w.state === 'scheduled' || w.state === 'awaiting_approval') && (
                        <button
                          type="button"
                          onClick={() => handleWfAction(w.id, 'pause')}
                          className="px-2 py-1 rounded border border-[#dcdfe9] text-[11px] cursor-pointer"
                        >
                          Pause
                        </button>
                      )}
                      {w.state === 'paused' && (
                        <button
                          type="button"
                          onClick={() => handleWfAction(w.id, 'resume')}
                          className="px-2 py-1 rounded border border-[#dcdfe9] text-[11px] cursor-pointer"
                        >
                          Resume
                        </button>
                      )}
                      {w.state !== 'completed' && w.state !== 'cancelled' && w.state !== 'dead_letter' && (
                        <button
                          type="button"
                          onClick={() => handleWfAction(w.id, 'cancel')}
                          className="px-2 py-1 rounded border border-rose-200 text-rose-700 text-[11px] cursor-pointer"
                        >
                          Cancel
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
          </ScrollableTable>
        )}
      </div>
    </div>
  );
}
