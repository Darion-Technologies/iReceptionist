import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { PortalShell } from '../components/PortalShell';
import { ErrorBanner } from '../components/ui/StateViews';
import { useAuth } from '../context/AuthContext';
import { apiFetch, ClientConfig, VerticalType } from '../lib/api';
import { ClientTelephonyState, ClientWhatsAppState, integrationsApi } from '../lib/integrationsApi';
import { sanitizeNextPath } from '../lib/navigation';

const STEP_TITLES = [
  'Business & Hours',
  'Voice & Languages',
  'Projects & FAQs',
  'Calendar & Alerts',
  'Launch Checklist',
];

export function OnboardingWizardPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { authMe, loading: authLoading } = useAuth();
  const [searchParams] = useSearchParams();
  const [clientId, setClientId] = useState(searchParams.get('client_id') || '');
  const [step, setStep] = useState(0);
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Step 1
  const [agencyName, setAgencyName] = useState('');
  const [city, setCity] = useState('Hyderabad');
  const [vertical, setVertical] = useState<VerticalType>('real_estate');
  const [weekdays, setWeekdays] = useState('09:00-20:00');
  const [weekends, setWeekends] = useState('09:30-19:00');
  const [rmName, setRmName] = useState('');
  const [rmPhone, setRmPhone] = useState('+91');

  // Step 2
  const [language, setLanguage] = useState('en-IN');
  const [voice, setVoice] = useState('priya');

  // Step 3
  const [itemName, setItemName] = useState('');
  const [itemLocality, setItemLocality] = useState('');
  const [itemPrice, setItemPrice] = useState('');
  const [faqQuestion, setFaqQuestion] = useState('');
  const [faqAnswer, setFaqAnswer] = useState('');

  // Step 4
  const [minBudget, setMinBudget] = useState(1000000);
  const [localitiesCsv, setLocalitiesCsv] = useState('Mokila, Tellapur, Kokapet');
  const [durationMins, setDurationMins] = useState(45);
  const [startHour, setStartHour] = useState(10);
  const [endHour, setEndHour] = useState(18);
  const [whatsappEnabled, setWhatsappEnabled] = useState(true);
  const [smsEnabled, setSmsEnabled] = useState(true);

  // Step 5 (Launch Checklist): instant telephony & WhatsApp setup
  const [telephonyState, setTelephonyState] = useState<ClientTelephonyState | null>(null);
  const [waState, setWaState] = useState<ClientWhatsAppState | null>(null);
  const [selectedDid, setSelectedDid] = useState('');
  const [channelBusy, setChannelBusy] = useState(false);
  const [channelNotice, setChannelNotice] = useState<string | null>(null);

  useEffect(() => {
    if (authLoading || !authMe) return;
    const nextEncoded = encodeURIComponent(`${location.pathname}${location.search}`);
    if (authMe.auth_mode === 'enforced' && !authMe.authenticated) {
      navigate(`/login?next=${nextEncoded}`);
      return;
    }
    if (authMe.user && authMe.user.global_role !== 'superadmin' && !authMe.user.phone_verified) {
      navigate(`/verify-mobile?next=${nextEncoded}`);
      return;
    }
    const targetId = searchParams.get('client_id') || authMe.user?.default_client_id || '';
    if (!targetId) {
      setErrorMsg('No workspace found yet. Please create an account to initialize your workspace.');
      return;
    }
    setClientId(targetId);
    apiFetch<ClientConfig>(`/api/v1/clients/${encodeURIComponent(targetId)}/config`)
      .then((cfg) => {
        setAgencyName(cfg.agency.name);
        setCity(cfg.agency.city);
        setVertical(cfg.vertical);
        setWeekdays(cfg.agency.operating_hours.weekdays);
        setWeekends(cfg.agency.operating_hours.weekends);
        setRmName(cfg.agency.failover_agent_name);
        setRmPhone(cfg.agency.failover_agent_phone);
        setLanguage(cfg.voice_pipeline.stt_language);
        setVoice(cfg.voice_pipeline.tts_voice);
        setMinBudget(cfg.qualification.min_budget_inr);
        setLocalitiesCsv(cfg.qualification.target_localities.join(', '));
        setDurationMins(cfg.integrations.visit_duration_minutes);
        setStartHour(cfg.integrations.slot_window_start_hour);
        setEndHour(cfg.integrations.slot_window_end_hour);
        setWhatsappEnabled(cfg.integrations.whatsapp_enabled);
        setSmsEnabled(cfg.integrations.sms_enabled);
        if (cfg.inventory[0]) {
          setItemName(cfg.inventory[0].name);
          setItemLocality(cfg.inventory[0].locality);
          setItemPrice(cfg.inventory[0].price_band_inr);
        }
        if (cfg.faqs[0]) {
          setFaqQuestion(cfg.faqs[0].question);
          setFaqAnswer(cfg.faqs[0].answer);
        }
        Promise.all([
          integrationsApi.getClientTelephony(targetId).catch(() => null),
          integrationsApi.getClientWhatsApp(targetId).catch(() => null),
        ]).then(([telRes, waRes]) => {
          if (telRes) {
            setTelephonyState(telRes);
            if (telRes.available_pool[0]) {
              setSelectedDid(telRes.available_pool[0].e164_number);
            }
          }
          if (waRes) setWaState(waRes);
        });
      })
      .catch((err) => {
        setErrorMsg(err instanceof Error ? err.message : 'Unable to load workspace settings.');
      });
  }, [authLoading, authMe, location.pathname, location.search, navigate, searchParams]);

  const handleComplete = async () => {
    setSaving(true);
    setErrorMsg(null);
    try {
      const payload = {
        agency_name: agencyName,
        city,
        vertical,
        weekdays,
        weekends,
        failover_agent_name: rmName,
        failover_agent_phone: rmPhone,
        stt_language: language,
        tts_voice: voice,
        min_budget_inr: Number(minBudget) || 0,
        target_localities: localitiesCsv
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
        visit_duration_minutes: Number(durationMins) || 45,
        slot_window_start_hour: Number(startHour),
        slot_window_end_hour: Number(endHour),
        whatsapp_enabled: whatsappEnabled,
        sms_enabled: smsEnabled,
        inventory: itemName.trim()
          ? [
              {
                project_id: `${clientId}-primary`,
                name: itemName.trim(),
                asset_category: vertical === 'clinic' ? 'consultation' : 'open_plots',
                locality: itemLocality.trim() || city,
                area_range_sqft: vertical === 'clinic' ? '30 min slot' : '1800 - 3200 sq ft',
                price_band_inr: itemPrice.trim() || 'On request',
                highlights: ['Verified listing', 'Instant calendar booking'],
              },
            ]
          : [],
        faqs: faqQuestion.trim() && faqAnswer.trim()
          ? [{ question: faqQuestion.trim(), answer: faqAnswer.trim() }]
          : [],
      };
      const res = await apiFetch<{ redirect_to: string }>(
        `/api/v1/clients/${encodeURIComponent(clientId)}/onboarding/complete`,
        {
          method: 'POST',
          body: JSON.stringify(payload),
        }
      );
      navigate(sanitizeNextPath(res.redirect_to, `/client/${encodeURIComponent(clientId)}`));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to save workspace setup.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <PortalShell
      badge={`Guided Workspace Setup · ${clientId}`}
      title={`Set up ${agencyName}`}
      subtitle="Configure your greeting, catalog, hours, and calendar rules in five quick steps."
      rightSlot={
        <div className="flex flex-wrap items-center gap-2">
          <Link
            to={clientId ? `/agent-builder/${encodeURIComponent(clientId)}` : '/agent-builder'}
            className="h-9 px-4 rounded-xl bg-sr-indigo-700 hover:bg-sr-indigo-800 flex items-center text-xs font-medium text-white"
          >
            Prompt-to-Agent Studio →
          </Link>
          <Link
            to={`/client/${clientId}`}
            className="h-9 px-4 rounded-xl border border-[#dcdfe9] bg-white flex items-center text-xs font-medium text-tx hover:bg-[#f4f5f8]"
          >
            Skip to Portal →
          </Link>
        </div>
      }
    >
      <div className="max-w-3xl mx-auto space-y-5">
        <div className="rounded-2xl border border-sr-indigo-200 bg-sr-indigo-50/60 px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
          <div>
            <span className="font-semibold text-sr-indigo-950">Want fully autonomous 1-prompt setup?</span>
            <span className="text-sr-indigo-900/80 ml-1.5">
              Describe your business once and let AI plan, configure, verify, and launch your agent automatically.
            </span>
          </div>
          <Link
            to={clientId ? `/agent-builder/${encodeURIComponent(clientId)}` : '/agent-builder'}
            className="shrink-0 font-semibold text-sr-indigo-800 hover:underline"
          >
            Open Prompt-to-Agent →
          </Link>
        </div>
        {/* Progress Stepper */}
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
          {STEP_TITLES.map((label, idx) => (
            <button
              key={label}
              type="button"
              onClick={() => setStep(idx)}
              className={`p-2.5 rounded-xl border text-left text-xs transition-all cursor-pointer ${
                step === idx
                  ? 'border-sr-indigo-500 bg-sr-indigo-50/70 text-sr-indigo-900 font-semibold'
                  : idx < step
                  ? 'border-emerald-200 bg-emerald-50/50 text-emerald-800'
                  : 'border-[#e4e6ef] bg-white text-tx-secondary'
              }`}
            >
              <div className="text-[10px] font-matter-semi-mono uppercase">Step {idx + 1}</div>
              <div className="truncate">{label}</div>
            </button>
          ))}
        </div>

        {errorMsg && <ErrorBanner message={errorMsg} onDismiss={() => setErrorMsg(null)} />}

        <div className="rounded-2xl border border-[#e4e6ef] bg-white p-6 space-y-4 text-xs">
          {step === 0 && (
            <div className="space-y-4">
              <h2 className="font-matter font-semibold text-base text-tx">Business Details &amp; Coordinator</h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-tx mb-1">Business Name</label>
                  <input value={agencyName} onChange={(e) => setAgencyName(e.target.value)} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">City</label>
                  <input value={city} onChange={(e) => setCity(e.target.value)} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">Weekday Hours</label>
                  <input value={weekdays} onChange={(e) => setWeekdays(e.target.value)} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">Weekend Hours</label>
                  <input value={weekends} onChange={(e) => setWeekends(e.target.value)} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">Escalation Contact Name</label>
                  <input value={rmName} onChange={(e) => setRmName(e.target.value)} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">Escalation Contact Phone</label>
                  <input value={rmPhone} onChange={(e) => setRmPhone(e.target.value)} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
              </div>
            </div>
          )}

          {step === 1 && (
            <div className="space-y-4">
              <h2 className="font-matter font-semibold text-base text-tx">Receptionist Voice &amp; Language</h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-tx mb-1">Primary Language</label>
                  <select value={language} onChange={(e) => setLanguage(e.target.value)} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white">
                    <option value="en-IN">Indian English (en-IN) — with Telugu &amp; Hindi switch</option>
                    <option value="te-IN">Telugu Primary (te-IN)</option>
                    <option value="hi-IN">Hindi Primary (hi-IN)</option>
                  </select>
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">Voice Persona</label>
                  <select value={voice} onChange={(e) => setVoice(e.target.value)} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white">
                    <option value="priya">Kavya / Priya (Warm &amp; Clear)</option>
                    <option value="simran">Simran (Professional Desk)</option>
                  </select>
                </div>
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-4">
              <h2 className="font-matter font-semibold text-base text-tx">Featured Listing / Service &amp; Top FAQ</h2>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block font-medium text-tx mb-1">Primary Project / Service</label>
                  <input value={itemName} onChange={(e) => setItemName(e.target.value)} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">Locality / Branch</label>
                  <input value={itemLocality} onChange={(e) => setItemLocality(e.target.value)} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">Price / Fee Band</label>
                  <input value={itemPrice} onChange={(e) => setItemPrice(e.target.value)} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
              </div>
              <div className="space-y-2 pt-2 border-t border-[#eef0f6]">
                <div>
                  <label className="block font-medium text-tx mb-1">Top Caller Question</label>
                  <input value={faqQuestion} onChange={(e) => setFaqQuestion(e.target.value)} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">Approved Receptionist Answer</label>
                  <textarea value={faqAnswer} onChange={(e) => setFaqAnswer(e.target.value)} rows={2} className="w-full p-2.5 rounded-lg border border-[#dcdfe9]" />
                </div>
              </div>
            </div>
          )}

          {step === 3 && (
            <div className="space-y-4">
              <h2 className="font-matter font-semibold text-base text-tx">Qualification, Visit Hours &amp; Notifications</h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block font-medium text-tx mb-1">Minimum Budget (₹ INR, 0 for any)</label>
                  <input type="number" min={0} value={minBudget} onChange={(e) => setMinBudget(Number(e.target.value))} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">Target Localities (comma-separated)</label>
                  <input value={localitiesCsv} onChange={(e) => setLocalitiesCsv(e.target.value)} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block font-medium text-tx mb-1">Visit Duration (mins)</label>
                  <input type="number" min={15} max={180} step={15} value={durationMins} onChange={(e) => setDurationMins(Number(e.target.value))} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">Opening Hour (0–23)</label>
                  <input type="number" min={0} max={22} value={startHour} onChange={(e) => setStartHour(Number(e.target.value))} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
                <div>
                  <label className="block font-medium text-tx mb-1">Closing Hour (1–24)</label>
                  <input type="number" min={1} max={24} value={endHour} onChange={(e) => setEndHour(Number(e.target.value))} className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]" />
                </div>
              </div>
              <div className="flex flex-wrap gap-4 pt-1">
                <label className="inline-flex items-center gap-2 cursor-pointer">
                  <input type="checkbox" checked={whatsappEnabled} onChange={(e) => setWhatsappEnabled(e.target.checked)} />
                  <span>Send WhatsApp confirmations</span>
                </label>
                <label className="inline-flex items-center gap-2 cursor-pointer">
                  <input type="checkbox" checked={smsEnabled} onChange={(e) => setSmsEnabled(e.target.checked)} />
                  <span>Send SMS backup alerts</span>
                </label>
              </div>
            </div>
          )}

          {step === 4 && (
            <div className="space-y-4">
              <h2 className="font-matter font-semibold text-base text-tx">Ready to Launch {agencyName}</h2>
              <div className="rounded-xl border border-[#e4e6ef] bg-[#fafbfe] p-4 space-y-2 text-tx-secondary">
                <p>✓ <strong>Business:</strong> {agencyName} ({city}) · RM: {rmName}</p>
                <p>✓ <strong>Visit Windows:</strong> {durationMins} min slots from {startHour}:00 to {endHour}:00</p>
                <p>✓ <strong>Featured Listing:</strong> {itemName || 'Default catalog'}</p>
                <p>✓ <strong>Next step inside Portal:</strong> Click <strong>Sign in with Google</strong> under <strong>Calendar Sync</strong> to connect your team calendar.</p>
              </div>

              {/* Instant Go-Live: AI Phone Number & WhatsApp */}
              <div className="rounded-xl border border-[#e4e6ef] bg-white p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-matter font-semibold text-sm text-tx">
                    Instant Phone Line &amp; WhatsApp
                  </h3>
                  <span className="px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-matter-semi-mono text-[10px] uppercase">
                    WhatsApp {waState?.platform_shared_ready ? 'Ready (Platform Verified)' : 'Configured'}
                  </span>
                </div>

                {channelNotice && (
                  <p className="text-xs text-sr-indigo-800 bg-sr-indigo-50 border border-sr-indigo-200 rounded-lg px-3 py-2">
                    {channelNotice}
                  </p>
                )}

                {telephonyState?.primary_did ? (
                  <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-3 space-y-1.5 text-xs">
                    <p className="text-emerald-950">
                      <strong>Active AI Number:</strong>{' '}
                      <span className="font-mono font-semibold">{telephonyState.primary_did}</span>
                    </p>
                    {telephonyState.forwarding_codes.unconditional && (
                      <p className="text-emerald-900">
                        To forward your office phone immediately, dial{' '}
                        <code className="font-mono font-semibold bg-white px-1.5 py-0.5 rounded border border-emerald-200">
                          {telephonyState.forwarding_codes.unconditional}
                        </code>
                      </p>
                    )}
                  </div>
                ) : (telephonyState?.available_pool.length || 0) > 0 ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      aria-label="Pick AI Phone Number"
                      value={selectedDid}
                      onChange={(e) => setSelectedDid(e.target.value)}
                      className="flex-1 h-9 px-2.5 rounded-lg border border-[#dcdfe9] bg-white font-mono text-xs"
                    >
                      {telephonyState?.available_pool.map((n) => (
                        <option key={n.e164_number} value={n.e164_number}>
                          {n.e164_number} ({n.city || 'Any'} · {n.provider})
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      disabled={channelBusy || !selectedDid}
                      onClick={async () => {
                        if (!selectedDid || channelBusy) return;
                        setChannelBusy(true);
                        try {
                          const res = await integrationsApi.claimClientNumber(clientId, {
                            e164_number: selectedDid,
                          });
                          const refreshed = await integrationsApi.getClientTelephony(clientId);
                          setTelephonyState(refreshed);
                          setChannelNotice(`Activated AI number ${res.number.e164_number}.`);
                        } catch (err) {
                          setChannelNotice(
                            err instanceof Error ? err.message : 'Unable to claim phone number.'
                          );
                        } finally {
                          setChannelBusy(false);
                        }
                      }}
                      className="h-9 px-3.5 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white text-xs font-medium cursor-pointer"
                    >
                      {channelBusy ? 'Activating…' : 'Activate AI Number'}
                    </button>
                  </div>
                ) : (
                  <p className="text-xs text-tx-tertiary">
                    No pooled phone numbers available yet — you can claim one later in Portal → Integrations.
                  </p>
                )}

                {rmPhone.trim().length >= 8 && (
                  <div className="flex items-center justify-between gap-2 pt-2 border-t border-[#eef0f6]">
                    <span className="text-xs text-tx-secondary">
                      Test sample booking WhatsApp to <span className="font-mono">{rmPhone}</span>
                    </span>
                    <button
                      type="button"
                      disabled={channelBusy}
                      onClick={async () => {
                        setChannelBusy(true);
                        try {
                          const res = await integrationsApi.testClientWhatsApp(
                            clientId,
                            rmPhone.trim()
                          );
                          setChannelNotice(res.detail);
                        } catch (err) {
                          setChannelNotice(
                            err instanceof Error ? err.message : 'Sample WhatsApp failed.'
                          );
                        } finally {
                          setChannelBusy(false);
                        }
                      }}
                      className="h-8 px-3 rounded-lg border border-[#dcdfe9] bg-white hover:bg-[#f4f5f8] text-xs font-medium text-tx cursor-pointer"
                    >
                      Send Sample WhatsApp
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}

          <div className="pt-4 border-t border-[#eef0f6] flex items-center justify-between">
            <button
              type="button"
              disabled={step === 0}
              onClick={() => setStep((s) => Math.max(0, s - 1))}
              className="h-9 px-4 rounded-lg border border-[#dcdfe9] disabled:opacity-40 text-tx-secondary cursor-pointer"
            >
              ← Previous
            </button>
            {step < STEP_TITLES.length - 1 ? (
              <button
                type="button"
                onClick={() => setStep((s) => Math.min(STEP_TITLES.length - 1, s + 1))}
                className="h-9 px-4 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white font-medium cursor-pointer"
              >
                Continue →
              </button>
            ) : (
              <button
                type="button"
                disabled={saving}
                onClick={handleComplete}
                className="h-9 px-5 rounded-lg bg-emerald-700 hover:bg-emerald-800 disabled:opacity-60 text-white font-semibold cursor-pointer"
              >
                {saving ? 'Saving Workspace…' : 'Launch Receptionist & Open Portal →'}
              </button>
            )}
          </div>
        </div>
      </div>
    </PortalShell>
  );
}
