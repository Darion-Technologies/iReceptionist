import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { PortalShell } from '../components/PortalShell';
import { EmptyState, ErrorBanner } from '../components/ui/StateViews';
import { useAuth } from '../context/AuthContext';
import { formatInr } from '../lib/api';
import {
  agentBuilderApi,
  PromptToAgentRunRecord,
} from '../lib/agentBuilderApi';

const SAMPLE_PROMPTS = [
  {
    label: 'Dental Clinic (Bengaluru)',
    prompt:
      'Build an autonomous 24/7 receptionist named Maya for Horizon Dental Studio in Bengaluru, open 9am-8pm weekdays and 10am-4pm weekends. Lead doctor is Dr. Meera Nair ([your coordinator’s number]). Services: Dental Implants (₹28,000 - ₹45,000), Root Canal (₹5,500 - ₹9,000), Smile Aligners (₹65,000+). Use warm voice Simran, 30 min slots, mention 0% EMI and strict no-discount policy.',
  },
  {
    label: 'Luxury Real Estate (Hyderabad)',
    prompt:
      'Create an AI receptionist for Crestline Realty in Hyderabad, open 9:30am-7:30pm weekdays and 10am-6pm weekends. Escalation manager Arjun Reddy ([your coordinator’s number]). Minimum budget ₹75 Lakhs. Projects: Crestline Meadows (₹75L - ₹1.2 Cr), Crestline Villas (₹2.2 Cr - ₹3.1 Cr). Support English and Telugu, 45 min site visits, RERA approved.',
  },
  {
    label: 'CA & Tax Advisory (Mumbai)',
    prompt:
      'Launch a professional front-desk receptionist for Meridian Tax & Legal Advisory in Mumbai, open 10am-7pm weekdays. Escalation partner Rohan Kulkarni ([your coordinator’s number]). Services: Startup Incorporation (₹15,000), GST Compliance Retainer (₹8,000/mo), Tax Audit Consultation (₹12,000). 45 min discovery slots, WhatsApp confirmations.',
  },
];

const STEP_BADGE: Record<string, string> = {
  completed: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  repaired: 'bg-amber-50 text-amber-800 border-amber-200',
  planned: 'bg-slate-50 text-slate-700 border-slate-200',
  failed: 'bg-red-50 text-red-700 border-red-200',
};

export function AgentBuilderPage() {
  const { clientId: routeClientId } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const location = useLocation();
  const { authMe, loading: authLoading } = useAuth();

  const initialClientId = routeClientId || searchParams.get('client_id') || '';
  const [targetClientId, setTargetClientId] = useState<string>(initialClientId);
  const [prompt, setPrompt] = useState('');
  const [autoExecute, setAutoExecute] = useState(false);
  const [running, setRunning] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [activeRun, setActiveRun] = useState<PromptToAgentRunRecord | null>(null);
  const [history, setHistory] = useState<PromptToAgentRunRecord[]>([]);
  const [showInstructions, setShowInstructions] = useState(false);

  const loadHistory = async (cid?: string) => {
    try {
      const items = await agentBuilderApi.listRuns(cid || undefined);
      setHistory(items);
    } catch {
      // Ignore if unauthenticated or open preview
    }
  };

  useEffect(() => {
    if (authLoading) return;
    const nextEncoded = encodeURIComponent(`${location.pathname}${location.search}`);
    if (authMe?.auth_mode === 'enforced' && !authMe.authenticated) {
      navigate(`/login?next=${nextEncoded}`);
      return;
    }
    if (
      authMe?.auth_mode === 'enforced' &&
      authMe.user &&
      authMe.user.global_role !== 'superadmin' &&
      !authMe.user.phone_verified
    ) {
      navigate(`/verify-mobile?next=${nextEncoded}`);
      return;
    }
    void loadHistory(initialClientId || undefined);
  }, [authLoading, authMe, initialClientId, location.pathname, location.search, navigate]);

  const handleRunAutonomous = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (running) return;
    if (prompt.trim().length < 10) {
      setErrorMsg('Please enter at least 10 characters describing the agent to build.');
      return;
    }
    setRunning(true);
    setErrorMsg(null);
    try {
      const result = await agentBuilderApi.createAutonomousRun({
        prompt: prompt.trim(),
        client_id: targetClientId.trim() || null,
        auto_execute: autoExecute,
      });
      setActiveRun(result);
      await loadHistory();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Autonomous Prompt-to-Agent build failed.');
    } finally {
      setRunning(false);
    }
  };

  const handleExecutePlanned = async () => {
    if (!activeRun || running) return;
    setRunning(true);
    setErrorMsg(null);
    try {
      const result = await agentBuilderApi.executePlannedRun(activeRun.run_id);
      setActiveRun(result);
      await loadHistory();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to execute planned build.');
    } finally {
      setRunning(false);
    }
  };

  const workspaces = authMe?.user?.memberships.map((m) => m.client_id) || [];

  return (
    <PortalShell
      title="Agent Studio"
      subtitle="Describe the calls your receptionist should handle. Review the plan before applying it to a workspace."
      rightSlot={
        <Link
          to={targetClientId ? `/onboarding?client_id=${encodeURIComponent(targetClientId)}` : '/onboarding'}
          className="action-link action-link-secondary text-sm"
        >
          Guided setup
        </Link>
      }
    >
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Left Column: Prompt Composer + History */}
        <div className="lg:col-span-5 space-y-5">
          <form
            onSubmit={handleRunAutonomous}
            className="app-panel space-y-4 text-sm"
          >
            <h2 className="text-lg font-semibold">Describe your receptionist</h2>

            <details>
              <summary className="min-h-11 cursor-pointer py-3 text-sm font-medium text-sr-indigo-800">Use an example</summary>
              <div className="flex flex-wrap gap-2">
              {SAMPLE_PROMPTS.map((sample) => (
                <button
                  key={sample.label}
                  type="button"
                  onClick={() => setPrompt(sample.prompt)}
                  className="action-link action-link-secondary text-sm"
                >
                  {sample.label}
                </button>
              ))}
              </div>
            </details>

            <div>
              <label htmlFor="agent-prompt-input" className="block font-medium text-tx mb-1.5">
                Business, hours, services, and call rules
              </label>
              <textarea
                id="agent-prompt-input"
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                rows={7}
                placeholder="Example: Answer appointment questions for my dental clinic and offer 30-minute visits."
                className="app-field leading-relaxed"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
              <div>
                <label htmlFor="target-workspace-select" className="block font-medium text-tx mb-1">
                  Workspace
                </label>
                {workspaces.length > 0 ? (
                  <select
                    id="target-workspace-select"
                    value={targetClientId}
                    onChange={(e) => setTargetClientId(e.target.value)}
                    className="w-full h-9 px-2.5 rounded-lg border border-[#dcdfe9] bg-white text-xs"
                  >
                    <option value="">Create a workspace when applied</option>
                    {workspaces.map((cid) => (
                      <option key={cid} value={cid}>
                        {cid}
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    id="target-workspace-select"
                    value={targetClientId}
                    onChange={(e) => setTargetClientId(e.target.value)}
                    placeholder="Leave blank for a new workspace"
                    className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
                  />
                )}
              </div>

              <div className="flex items-end pb-1.5">
                <label className="inline-flex items-center gap-2 cursor-pointer text-xs text-tx">
                  <input
                    type="checkbox"
                    checked={autoExecute}
                    onChange={(e) => setAutoExecute(e.target.checked)}
                  />
                  <span>Apply immediately after planning</span>
                </label>
              </div>
            </div>

            {errorMsg && <ErrorBanner message={errorMsg} />}
            <button type="submit" disabled={running} className="action-link action-link-primary w-full text-sm">
              {running ? 'Working…' : autoExecute ? 'Generate and apply' : 'Generate plan'}
            </button>
          </form>

          {/* Recent Runs */}
          <div className="app-panel space-y-3 text-sm">
            <div className="flex items-center justify-between">
              <h3 className="font-matter font-semibold text-sm text-tx">Recent runs</h3>
            </div>
            {history.length === 0 ? (
              <p className="text-tx-secondary text-xs">
                No runs yet.
              </p>
            ) : (
              <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                {history.map((item) => (
                  <button
                    key={item.run_id}
                    type="button"
                    onClick={() => setActiveRun(item)}
                    className={`w-full text-left p-3 rounded-xl border transition-colors cursor-pointer ${
                      activeRun?.run_id === item.run_id
                        ? 'border-sr-indigo-500 bg-sr-indigo-50/60'
                        : 'border-[#e4e6ef] hover:bg-[#fafbfe]'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-tx truncate">
                        {item.blueprint.agency_name}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-md border text-[10px] font-matter-semi-mono uppercase ${
                          item.status === 'live'
                            ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                            : item.status === 'planned'
                            ? 'bg-slate-50 text-slate-700 border-slate-200'
                            : 'bg-red-50 text-red-700 border-red-200'
                        }`}
                      >
                        {item.status}
                      </span>
                    </div>
                    <div className="text-[11px] text-tx-secondary truncate mt-1">
                      {item.client_id} · {item.blueprint.vertical} · {item.planner_mode}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Right Column: Live Execution Plan & Blueprint Verification */}
        <div className="lg:col-span-7 space-y-5">
          {/* 7-Step Autonomous Execution Plan */}
          <div className="app-panel space-y-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-matter font-semibold text-base text-tx">
                  Plan and results
                </h2>
              </div>
              {activeRun && !running && (
                <div className="flex items-center gap-2">
                  {activeRun.status === 'planned' && (
                    <button
                      type="button"
                      disabled={running}
                      onClick={handleExecutePlanned}
                      className="action-link action-link-primary text-sm"
                    >
                      Apply plan
                    </button>
                  )}
                </div>
              )}
            </div>

            {running ? (
              <p role="status" className="py-6 text-sm text-tx-secondary">Working on your request. Results will appear here when ready.</p>
            ) : activeRun ? (
              <div className="space-y-2">
                {activeRun.steps.map((step, idx) => (
                  <div
                    key={step.step_id}
                    className="p-3 rounded-xl border border-[#e4e6ef] bg-[#fcfcfd] flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                  >
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-2">
                        <span className="font-matter-semi-mono text-[10px] text-tx-secondary">
                          0{idx + 1}
                        </span>
                        <span className="font-semibold text-tx">{step.title}</span>
                      </div>
                      <p className="text-[11px] text-tx-secondary">
                        {step.output_summary || step.description}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      {step.duration_ms > 0 && (
                        <span className="text-[10px] font-matter-semi-mono text-tx-secondary">
                          {step.duration_ms.toFixed(0)}ms
                        </span>
                      )}
                      <span
                        className={`px-2 py-0.5 rounded-md border text-[10px] font-matter-semi-mono uppercase ${
                          STEP_BADGE[step.status] || STEP_BADGE.planned
                        }`}
                      >
                        {step.status === 'repaired' ? 'Auto-Repaired' : step.status}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState title="No plan yet" description="Describe your receptionist and generate a plan to review." />
            )}
          </div>

          {/* Blueprint & Launch Summary */}
          {activeRun && !running && (
            <div className="app-panel space-y-4 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[#eef0f6]">
                <div>
                  <div className="text-[10px] font-matter-semi-mono uppercase text-sr-indigo-700">
                    {activeRun.blueprint.vertical} · {activeRun.client_id}
                  </div>
                  <h3 className="font-matter font-semibold text-lg text-tx">
                    {activeRun.blueprint.agency_name}
                  </h3>
                  <p className="text-[11px] text-tx-secondary">
                    Persona: <strong>{activeRun.blueprint.agent_persona_name}</strong> · Voice:{' '}
                    <strong>{activeRun.blueprint.tts_voice}</strong> ({activeRun.blueprint.stt_language}) ·
                    City: <strong>{activeRun.blueprint.city}</strong>
                  </p>
                </div>

                {activeRun.evaluation && (
                  <div className="text-right">
                    <span
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md border text-[11px] font-matter-semi-mono uppercase ${
                        activeRun.evaluation.deployment_allowed
                          ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                          : 'bg-red-50 text-red-700 border-red-200'
                      }`}
                    >
                      Digital Twin: {activeRun.evaluation.passed_scenarios}/
                      {activeRun.evaluation.total_scenarios} Passed
                    </span>
                    <div className="text-[10px] font-matter-semi-mono text-tx-secondary mt-1">
                      {activeRun.agent_version}
                    </div>
                  </div>
                )}
              </div>

              {/* Action Launch Buttons */}
              {activeRun.status === 'live' && (
                <div className="flex flex-wrap gap-2">
                  {activeRun.links.voice_demo && (
                    <Link
                      to={activeRun.links.voice_demo}
                      className="action-link action-link-primary text-sm"
                    >
                      Try the voice demo
                    </Link>
                  )}
                  {activeRun.links.portal && (
                    <Link
                      to={activeRun.links.portal}
                      className="action-link action-link-secondary text-sm"
                    >
                      Open workspace
                    </Link>
                  )}
                  {activeRun.links.public_booking && (
                    <Link
                      to={activeRun.links.public_booking}
                      className="action-link action-link-secondary text-sm"
                    >
                      Public booking page
                    </Link>
                  )}
                </div>
              )}

              {/* Planning Notes */}
              {activeRun.blueprint.planning_notes.length > 0 && (
                <div className="rounded-xl bg-[#fafbfe] border border-[#e4e6ef] p-3 space-y-1">
                  <div className="font-semibold text-tx">Planner Decisions</div>
                  <ul className="list-disc pl-4 space-y-0.5 text-tx-secondary">
                    {activeRun.blueprint.planning_notes.map((note, idx) => (
                      <li key={idx}>{note}</li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Offerings & Hours Grid */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="rounded-xl border border-[#e4e6ef] p-3 space-y-2">
                  <div className="font-semibold text-tx">
                    Configured Offerings ({activeRun.blueprint.inventory.length})
                  </div>
                  <div className="space-y-1.5">
                    {activeRun.blueprint.inventory.map((item) => (
                      <div key={item.project_id} className="p-2 rounded-lg bg-[#fafbfe] border border-[#eef0f6]">
                        <div className="font-medium text-tx">{item.name}</div>
                        <div className="text-[11px] text-tx-secondary">
                          {item.locality} · {item.price_band_inr} · {item.area_range_sqft}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="rounded-xl border border-[#e4e6ef] p-3 space-y-2">
                  <div className="font-semibold text-tx">Operations &amp; Guardrails</div>
                  <div className="space-y-1 text-[11px] text-tx-secondary">
                    <p>
                      <strong>Hours:</strong> Weekdays {activeRun.blueprint.weekdays} · Weekends{' '}
                      {activeRun.blueprint.weekends}
                    </p>
                    <p>
                      <strong>Slots:</strong> {activeRun.blueprint.visit_duration_minutes} mins (
                      {activeRun.blueprint.slot_window_start_hour}:00 –{' '}
                      {activeRun.blueprint.slot_window_end_hour}:00)
                    </p>
                    <p>
                      <strong>Escalation:</strong> {activeRun.blueprint.failover_agent_name} (
                      {activeRun.blueprint.failover_agent_phone})
                    </p>
                    <p>
                      <strong>Min Qualification Budget:</strong>{' '}
                      {activeRun.blueprint.min_budget_inr > 0
                        ? formatInr(activeRun.blueprint.min_budget_inr)
                        : 'Any'}
                    </p>
                    <p>
                      <strong>Autonomous Policies:</strong>{' '}
                      {activeRun.blueprint.autonomous_workflows.join(', ')}
                    </p>
                  </div>
                </div>
              </div>

              {/* FAQs & Knowledge Docs */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="rounded-xl border border-[#e4e6ef] p-3 space-y-1.5">
                  <div className="font-semibold text-tx">
                    Grounded FAQs ({activeRun.blueprint.faqs.length})
                  </div>
                  {activeRun.blueprint.faqs.map((f, idx) => (
                    <div key={idx} className="text-[11px]">
                      <div className="font-medium text-tx">Q: {f.question}</div>
                      <div className="text-tx-secondary">A: {f.answer}</div>
                    </div>
                  ))}
                </div>
                <div className="rounded-xl border border-[#e4e6ef] p-3 space-y-1.5">
                  <div className="font-semibold text-tx">
                    Knowledge Base Docs ({activeRun.blueprint.knowledge_docs.length})
                  </div>
                  {activeRun.blueprint.knowledge_docs.map((d, idx) => (
                    <div key={idx} className="text-[11px] p-2 rounded-lg bg-[#fafbfe] border border-[#eef0f6]">
                      <div className="font-medium text-tx">
                        {d.title}{' '}
                        <span className="text-[10px] font-matter-semi-mono uppercase text-emerald-700">
                          [{d.source_type}]
                        </span>
                      </div>
                      <div className="text-tx-secondary line-clamp-2 mt-0.5">{d.content_text}</div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Rendered Instructions Toggle */}
              {activeRun.instructions_preview && (
                <div className="pt-1">
                  <button
                    type="button"
                    onClick={() => setShowInstructions((v) => !v)}
                    className="text-xs font-medium text-sr-indigo-700 hover:underline cursor-pointer"
                  >
                    {showInstructions
                      ? 'Hide Compiled Voice System Prompt ▲'
                      : 'Inspect Compiled Voice System Prompt ▼'}
                  </button>
                  {showInstructions && (
                    <pre className="mt-2 p-3 rounded-xl bg-[#0f172a] text-slate-100 text-[11px] overflow-x-auto whitespace-pre-wrap leading-relaxed max-h-72">
                      {activeRun.instructions_preview}
                    </pre>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </PortalShell>
  );
}
