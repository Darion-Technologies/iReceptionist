import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { PortalShell } from '../components/PortalShell';
import { ErrorBanner } from '../components/ui/StateViews';
import { useAuth } from '../context/AuthContext';
import { apiFetch, ClientConfig, VerticalType } from '../lib/api';
import { ClientTelephonyState, ClientWhatsAppState, integrationsApi } from '../lib/integrationsApi';
import { sanitizeNextPath } from '../lib/navigation';

const STEP_TITLES = [
  'Business hours',
  'Voice & language',
  'Catalog & FAQs',
  'Calendar & alerts',
  'Review setup',
];

export function OnboardingWizardPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { authMe, loading: authLoading } = useAuth();
  const [searchParams] = useSearchParams();
  const [clientId, setClientId] = useState(searchParams.get('client_id') || '');
  const [step, setStep] = useState(0);
  const [loadedConfig, setLoadedConfig] = useState<ClientConfig | null>(null);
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
    const request = new AbortController();
    const targetId = searchParams.get('client_id') || authMe.user?.default_client_id || '';
    if (!targetId) {
      setErrorMsg('No workspace found yet. Please create an account to initialize your workspace.');
      return;
    }
    setClientId(targetId);
    setLoadedConfig(null);
    setErrorMsg(null);
    apiFetch<ClientConfig>(`/api/v1/clients/${encodeURIComponent(targetId)}/config`, { signal: request.signal })
      .then((cfg) => {
        if (request.signal.aborted) return;
        setLoadedConfig(cfg);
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
        setItemName(cfg.inventory[0]?.name ?? '');
        setItemLocality(cfg.inventory[0]?.locality ?? '');
        setItemPrice(cfg.inventory[0]?.price_band_inr ?? '');
        setFaqQuestion(cfg.faqs[0]?.question ?? '');
        setFaqAnswer(cfg.faqs[0]?.answer ?? '');
        Promise.all([
          integrationsApi.getClientTelephony(targetId).catch(() => null),
          integrationsApi.getClientWhatsApp(targetId).catch(() => null),
        ]).then(([telRes, waRes]) => {
          if (request.signal.aborted) return;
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
        if (!request.signal.aborted) setErrorMsg(err instanceof Error ? err.message : 'Unable to load workspace settings.');
      });
    return () => request.abort();
  }, [authLoading, authMe, location.pathname, location.search, navigate, searchParams]);

  const handleComplete = async () => {
    if (!loadedConfig || loadedConfig.client_id !== clientId || saving) return;
    if (!agencyName.trim()) {
      setErrorMsg('Enter your business name before saving.');
      setStep(0);
      return;
    }
    if (endHour <= startHour) {
      setErrorMsg('The calendar must close after it opens.');
      setStep(3);
      return;
    }
    setSaving(true);
    setErrorMsg(null);
    try {
      const [firstItem, ...remainingInventory] = loadedConfig.inventory;
      const [firstFaq, ...remainingFaqs] = loadedConfig.faqs;
      const originalItem = firstItem && [firstItem.name, firstItem.locality, firstItem.price_band_inr];
      const itemChanged = !originalItem || [itemName, itemLocality, itemPrice].some((value, index) => value !== originalItem[index]);
      const faqChanged = !firstFaq || faqQuestion !== firstFaq.question || faqAnswer !== firstFaq.answer;
      const payload = {
        timezone: loadedConfig.agency.timezone,
        agent_email: loadedConfig.agency.agent_email,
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
        inventory: itemChanged && itemName.trim()
          ? [
              {
                project_id: firstItem?.project_id ?? `${clientId}-primary`,
                name: itemName.trim(),
                asset_category: firstItem?.asset_category ?? (vertical === 'clinic' ? 'consultation' : 'open_plots'),
                locality: itemLocality.trim() || city,
                area_range_sqft: firstItem?.area_range_sqft ?? '',
                price_band_inr: itemPrice.trim() || 'On request',
                highlights: firstItem?.highlights ?? [],
              },
              ...remainingInventory,
            ]
          : [],
        faqs: faqChanged && faqQuestion.trim() && faqAnswer.trim()
          ? [{ question: faqQuestion.trim(), answer: faqAnswer.trim() }, ...remainingFaqs]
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
      title={agencyName ? `Set up ${agencyName}` : 'Set up your workspace'}
      subtitle="Set your business hours, voice, and booking preferences."
      rightSlot={clientId && (
        <Link to={`/client/${encodeURIComponent(clientId)}`} className="action-link action-link-secondary text-sm">
          Open workspace
        </Link>
      )}
    >
      <div className="max-w-4xl space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm font-semibold" role="status">Step {step + 1} of {STEP_TITLES.length}</p>
          <Link
            to={clientId ? `/agent-builder/${encodeURIComponent(clientId)}` : '/agent-builder'}
            className="site-nav-link font-medium text-sr-indigo-800 underline"
          >
            Use Agent Studio
          </Link>
        </div>
        {/* Progress Stepper */}
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
          {STEP_TITLES.map((label, idx) => (
            <button
              key={label}
              type="button"
              aria-current={step === idx ? 'step' : undefined}
              onClick={() => setStep(idx)}
              className={`min-h-11 p-2.5 rounded-lg border text-left text-sm transition-all cursor-pointer ${
                step === idx
                  ? 'border-sr-indigo-500 bg-sr-indigo-50/70 text-sr-indigo-900 font-semibold'
                  : 'border-portal-border bg-white text-tx-secondary'
              }`}
            >
              <div>{label}</div>
            </button>
          ))}
        </div>

        {errorMsg && <ErrorBanner message={errorMsg} onDismiss={() => setErrorMsg(null)} />}

        <div className="app-panel space-y-4 text-sm">
          {step === 0 && (
            <div className="space-y-4">
              <h2 className="font-matter font-semibold text-base text-tx">Business Details &amp; Coordinator</h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="setup-agencyName" className="block font-medium text-tx mb-1">Business Name</label>
                  <input id="setup-agencyName" value={agencyName} onChange={(e) => setAgencyName(e.target.value)} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
                <div>
                  <label htmlFor="setup-city" className="block font-medium text-tx mb-1">City</label>
                  <input id="setup-city" value={city} onChange={(e) => setCity(e.target.value)} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
                <div>
                  <label htmlFor="setup-weekdays" className="block font-medium text-tx mb-1">Weekday Hours</label>
                  <input id="setup-weekdays" value={weekdays} onChange={(e) => setWeekdays(e.target.value)} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
                <div>
                  <label htmlFor="setup-weekends" className="block font-medium text-tx mb-1">Weekend Hours</label>
                  <input id="setup-weekends" value={weekends} onChange={(e) => setWeekends(e.target.value)} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
                <div>
                  <label htmlFor="setup-rmName" className="block font-medium text-tx mb-1">Escalation Contact Name</label>
                  <input id="setup-rmName" value={rmName} onChange={(e) => setRmName(e.target.value)} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
                <div>
                  <label htmlFor="setup-rmPhone" className="block font-medium text-tx mb-1">Escalation Contact Phone</label>
                  <input id="setup-rmPhone" value={rmPhone} onChange={(e) => setRmPhone(e.target.value)} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
              </div>
            </div>
          )}

          {step === 1 && (
            <div className="space-y-4">
              <h2 className="font-matter font-semibold text-base text-tx">Receptionist Voice &amp; Language</h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="setup-language" className="block font-medium text-tx mb-1">Primary Language</label>
                  <select id="setup-language" value={language} onChange={(e) => setLanguage(e.target.value)} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base">
                    <option value="en-IN">Indian English (en-IN) — with Telugu &amp; Hindi switch</option>
                    <option value="te-IN">Telugu Primary (te-IN)</option>
                    <option value="hi-IN">Hindi Primary (hi-IN)</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="setup-voice" className="block font-medium text-tx mb-1">Voice Persona</label>
                  <select id="setup-voice" value={voice} onChange={(e) => setVoice(e.target.value)} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base">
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
                  <label htmlFor="setup-itemName" className="block font-medium text-tx mb-1">Primary Project / Service</label>
                  <input id="setup-itemName" value={itemName} onChange={(e) => setItemName(e.target.value)} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
                <div>
                  <label htmlFor="setup-itemLocality" className="block font-medium text-tx mb-1">Locality / Branch</label>
                  <input id="setup-itemLocality" value={itemLocality} onChange={(e) => setItemLocality(e.target.value)} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
                <div>
                  <label htmlFor="setup-itemPrice" className="block font-medium text-tx mb-1">Price / Fee Band</label>
                  <input id="setup-itemPrice" value={itemPrice} onChange={(e) => setItemPrice(e.target.value)} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
              </div>
              <div className="space-y-2 pt-2 border-t border-[#eef0f6]">
                <div>
                  <label htmlFor="setup-faqQuestion" className="block font-medium text-tx mb-1">Top Caller Question</label>
                  <input id="setup-faqQuestion" value={faqQuestion} onChange={(e) => setFaqQuestion(e.target.value)} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
                <div>
                  <label htmlFor="setup-faqAnswer" className="block font-medium text-tx mb-1">Approved Receptionist Answer</label>
                  <textarea id="setup-faqAnswer" value={faqAnswer} onChange={(e) => setFaqAnswer(e.target.value)} rows={2} className="w-full p-2.5 rounded-lg border border-[#dcdfe9]" />
                </div>
              </div>
            </div>
          )}

          {step === 3 && (
            <div className="space-y-4">
              <h2 className="font-matter font-semibold text-base text-tx">Qualification, Visit Hours &amp; Notifications</h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="setup-minBudget" className="block font-medium text-tx mb-1">Minimum Budget (₹ INR, 0 for any)</label>
                  <input type="number" min={0} id="setup-minBudget" value={minBudget} onChange={(e) => setMinBudget(Number(e.target.value))} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
                <div>
                  <label htmlFor="setup-localitiesCsv" className="block font-medium text-tx mb-1">Target Localities (comma-separated)</label>
                  <input id="setup-localitiesCsv" value={localitiesCsv} onChange={(e) => setLocalitiesCsv(e.target.value)} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label htmlFor="setup-durationMins" className="block font-medium text-tx mb-1">Visit Duration (mins)</label>
                  <input type="number" min={15} max={180} step={15} id="setup-durationMins" value={durationMins} onChange={(e) => setDurationMins(Number(e.target.value))} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
                <div>
                  <label htmlFor="setup-startHour" className="block font-medium text-tx mb-1">Opening Hour (0–23)</label>
                  <input type="number" min={0} max={22} id="setup-startHour" value={startHour} onChange={(e) => setStartHour(Number(e.target.value))} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
                </div>
                <div>
                  <label htmlFor="setup-endHour" className="block font-medium text-tx mb-1">Closing Hour (1–24)</label>
                  <input type="number" min={1} max={24} id="setup-endHour" value={endHour} onChange={(e) => setEndHour(Number(e.target.value))} className="w-full min-h-11 px-3 rounded-lg border border-form-control bg-white text-base" />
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
              <h2 className="font-matter font-semibold text-base text-tx">Review your setup</h2>
              <div className="rounded-xl border border-[#e4e6ef] bg-[#fafbfe] p-4 space-y-2 text-tx-secondary">
                <p><strong>Business:</strong> {agencyName} ({city}) · Coordinator: {rmName}</p>
                <p><strong>Visit Windows:</strong> {durationMins} min slots from {startHour}:00 to {endHour}:00</p>
                <p><strong>Featured Listing:</strong> {itemName || 'Default catalog'}</p>
                <p><strong>Next step inside Portal:</strong> Click <strong>Sign in with Google</strong> under <strong>Calendar</strong> to connect your team calendar.</p>
              </div>

              {/* Instant Go-Live: AI Phone Number & WhatsApp */}
              <div className="rounded-xl border border-[#e4e6ef] bg-white p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-matter font-semibold text-sm text-tx">
                    Phone and WhatsApp
                  </h3>
                  <span className="text-sm text-tx-secondary">
                    {waState?.platform_shared_ready ? 'Shared WhatsApp sender available' : 'Shared WhatsApp sender unavailable'}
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
                      <strong>Assigned phone number:</strong>{' '}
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
                      Send a test WhatsApp message
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}

          <div className="pt-4 border-t border-portal-border flex flex-wrap items-center justify-between gap-2">
            <button
              type="button"
              disabled={step === 0}
              onClick={() => setStep((s) => Math.max(0, s - 1))}
              className="min-h-11 px-4 rounded-lg border border-[#dcdfe9] disabled:opacity-40 text-tx-secondary cursor-pointer"
            >
              Previous
            </button>
            {step < STEP_TITLES.length - 1 ? (
              <button
                type="button"
                onClick={() => setStep((s) => Math.min(STEP_TITLES.length - 1, s + 1))}
                className="min-h-11 px-4 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white font-medium cursor-pointer"
              >
                Continue
              </button>
            ) : (
              <button
                type="button"
                disabled={saving || !loadedConfig || loadedConfig.client_id !== clientId}
                onClick={handleComplete}
                className="min-h-11 px-5 rounded-lg bg-emerald-700 hover:bg-emerald-800 disabled:opacity-60 text-white font-semibold cursor-pointer"
              >
                {saving ? 'Saving…' : 'Save setup'}
              </button>
            )}
          </div>
        </div>
      </div>
    </PortalShell>
  );
}
