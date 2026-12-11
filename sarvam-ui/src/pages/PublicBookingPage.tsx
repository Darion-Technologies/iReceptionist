import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { PortalShell } from '../components/PortalShell';
import { GlowButton } from '../components/SarvamPrimitives';
import {
  apiFetch,
  ClientConfig,
  ClientSlotsResponse,
  createEmptyClientConfig,
  EnrichedBooking,
} from '../lib/api';
import { localTomorrowIso } from '../lib/navigation';

export function PublicBookingPage() {
  const { clientId = '' } = useParams();
  const [config, setConfig] = useState<ClientConfig>(() => createEmptyClientConfig(clientId));
  const [isFallback, setIsFallback] = useState(false);

  const [selectedProject, setSelectedProject] = useState('');
  const [dateStr, setDateStr] = useState(() => localTomorrowIso());
  const [slotsData, setSlotsData] = useState<ClientSlotsResponse | null>(null);
  const [slotsError, setSlotsError] = useState<string | null>(null);
  const [selectedSlot, setSelectedSlot] = useState('');
  const [prospectName, setProspectName] = useState('');
  const [prospectPhone, setProspectPhone] = useState('+91');
  const [notes, setNotes] = useState('');
  const [bookedResult, setBookedResult] = useState<Partial<EnrichedBooking> | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    (async () => {
      try {
        const cfg = await apiFetch<ClientConfig>(`/api/v1/public/clients/${encodeURIComponent(clientId)}`);
        setConfig(cfg);
        setSelectedProject(cfg.inventory[0]?.name ?? '');
        setIsFallback(false);
      } catch (err) {
        setConfig(createEmptyClientConfig(clientId));
        setSelectedProject('');
        setIsFallback(true);
        setErrorMsg(err instanceof Error ? err.message : 'Unable to load tenant configuration.');
      }
    })();
  }, [clientId]);

  const loadSlots = async (targetDate: string) => {
    setSlotsError(null);
    try {
      const res = await apiFetch<ClientSlotsResponse>(
        `/api/v1/clients/${encodeURIComponent(clientId)}/slots?date=${encodeURIComponent(targetDate)}`
      );
      setSlotsData(res);
      const firstOpen = res.slots.find((s) => s.available);
      setSelectedSlot(firstOpen ? firstOpen.time_hhmm : '');
    } catch (err) {
      setSlotsData(null);
      setSelectedSlot('');
      setSlotsError(
        err instanceof Error ? err.message : 'Unable to fetch live slot availability.'
      );
    }
  };

  useEffect(() => {
    loadSlots(dateStr);
  }, [clientId, dateStr]);

  const displayedSlots = slotsData?.slots ?? [];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    setErrorMsg(null);
    setSubmitting(true);
    const scheduledStart = `${dateStr}T${selectedSlot}:00`;

    try {
      const res = await apiFetch<EnrichedBooking>('/api/v1/bookings', {
        method: 'POST',
        body: JSON.stringify({
          client_id: config.client_id,
          project_name: selectedProject,
          prospect_name: prospectName,
          prospect_phone: prospectPhone,
          scheduled_start: scheduledStart,
          notes,
        }),
      });
      setBookedResult(res);
      await loadSlots(dateStr);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : 'Unable to reserve slot. Please check your connection and try again.'
      );
      await loadSlots(dateStr);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <PortalShell
      badge={`Public Self-Serve Booking · ${config.agency.city}`}
      title={`Schedule with ${config.agency.name}`}
      subtitle={`Hours: ${config.agency.operating_hours.weekdays} (Wkdays) · Coordinator: ${config.agency.failover_agent_name}`}
      isFallback={isFallback}
      rightSlot={
        <Link to={`/demo/${config.client_id}`}>
          <GlowButton variant="secondary" className="!text-xs !min-h-[36px] !px-4">
            Prefer Voice Call? Talk to Kavya
          </GlowButton>
        </Link>
      }
    >
      {bookedResult ? (
        <div className="max-w-xl mx-auto rounded-2xl border border-[#e4e6ef] bg-white p-8 text-center space-y-5">
          <div className="w-14 h-14 rounded-full bg-emerald-50 text-emerald-700 flex items-center justify-center mx-auto text-2xl">
            ✓
          </div>
          <h2 className="font-season-mix text-3xl text-tx">Visit Confirmed</h2>
          <p className="text-sm text-tx-secondary">
            Scheduled <strong>{bookedResult.project_name}</strong> for{' '}
            <strong>{bookedResult.prospect_name}</strong> on <strong>{dateStr}</strong> at{' '}
            <strong>{selectedSlot} IST</strong>. Calendar invite and notifications dispatched via{' '}
            <code>{config.client_id}</code>.
          </p>
          <div className="flex flex-wrap justify-center gap-3 pt-2">
            {bookedResult.id && (
              <Link
                to={
                  bookedResult.manage_token
                    ? `/visit/${bookedResult.id}?token=${encodeURIComponent(bookedResult.manage_token)}`
                    : `/visit/${bookedResult.id}`
                }
              >
                <GlowButton variant="primary">Manage / Reschedule Visit →</GlowButton>
              </Link>
            )}
            <GlowButton variant="secondary" onClick={() => setBookedResult(null)}>
              Book Another Slot
            </GlowButton>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
          {/* Inventory Cards */}
          <div className="lg:col-span-7 space-y-3">
            <h2 className="font-matter font-semibold text-base text-tx">Select Property or Service</h2>
            <div className="grid grid-cols-1 gap-3">
              {config.inventory.map((item) => {
                const selected = item.name === selectedProject;
                return (
                  <button
                    key={item.project_id}
                    type="button"
                    onClick={() => setSelectedProject(item.name)}
                    className={`text-left p-4 rounded-xl border transition-all cursor-pointer bg-white ${
                      selected
                        ? 'border-sr-indigo-500 ring-2 ring-sr-indigo-100'
                        : 'border-[#e4e6ef] hover:border-[#cfd3e1]'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-3 mb-1.5">
                      <span className="font-semibold text-sm text-tx">{item.name}</span>
                      <span className="px-2 py-0.5 rounded-md text-[11px] bg-[#f4f5f8] border border-[#e4e6ef] text-tx-secondary">
                        {item.locality}
                      </span>
                    </div>
                    <p className="text-xs text-tx-secondary mb-2">
                      {item.asset_category.replace(/_/g, ' ')} · {item.area_range_sqft} ·{' '}
                      <strong className="text-tx">{item.price_band_inr}</strong>
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {item.highlights.map((h) => (
                        <span key={h} className="text-[11px] px-2 py-0.5 rounded-md bg-[#fafbfe] border border-[#eef0f6] text-tx-tertiary">
                          {h}
                        </span>
                      ))}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Slot & Prospect Form */}
          <form
            onSubmit={handleSubmit}
            className="lg:col-span-5 rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-4"
          >
            <div className="flex items-center justify-between gap-2 pb-2 border-b border-[#eef0f6]">
              <div>
                <h2 className="font-matter font-semibold text-base text-tx">Pick Date &amp; Time</h2>
                <p className="text-[11px] text-tx-tertiary">
                  {config.integrations.visit_duration_minutes}m window ({config.agency.timezone})
                </p>
              </div>
              {slotsData && (
                <span
                  className={`font-matter-semi-mono text-[10px] uppercase px-2 py-1 rounded-md border ${
                    slotsData.google_sync.connected
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : 'bg-[#f4f5f8] text-tx-secondary border-[#dcdfe9]'
                  }`}
                >
                  {slotsData.google_sync.connected
                    ? `Google Live (${slotsData.google_sync.calendar_id})`
                    : `Local Sync (${slotsData.google_sync.calendar_id})`}
                </span>
              )}
            </div>

            {errorMsg && (
              <div className="rounded-lg bg-red-50 border border-red-200 p-2.5 text-xs text-red-800">
                {errorMsg}
              </div>
            )}

            <div>
              <label className="block text-xs text-tx-secondary mb-1">Preferred Date</label>
              <input
                type="date"
                required
                value={dateStr}
                onChange={(e) => setDateStr(e.target.value)}
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs bg-white"
              />
            </div>

            <div>
              <label className="block text-xs text-tx-secondary mb-1">Available Times</label>
              {slotsError ? (
                <div className="rounded-lg bg-amber-50 border border-amber-200 p-2.5 text-xs text-amber-900">
                  {slotsError}
                </div>
              ) : displayedSlots.length === 0 ? (
                <div className="rounded-lg bg-[#f4f5f8] border border-[#e4e6ef] p-2.5 text-xs text-tx-secondary">
                  Loading live slot availability...
                </div>
              ) : (
                <div className="grid grid-cols-3 gap-2 max-h-44 overflow-y-auto pr-1">
                  {displayedSlots.map((slot) => (
                    <button
                      key={slot.time_hhmm}
                      type="button"
                      disabled={!slot.available}
                      title={!slot.available ? `Unavailable (${slot.reason})` : 'Select slot'}
                      onClick={() => setSelectedSlot(slot.time_hhmm)}
                      className={`py-2 rounded-lg border text-xs font-medium transition-colors ${
                        !slot.available
                          ? 'bg-[#f4f5f8] border-[#e4e6ef] text-tx-tertiary line-through cursor-not-allowed'
                          : selectedSlot === slot.time_hhmm
                          ? 'bg-sr-indigo-700 text-white border-sr-indigo-700 cursor-pointer'
                          : 'bg-white border-[#dcdfe9] text-tx hover:bg-[#fafbfe] cursor-pointer'
                      }`}
                    >
                      {slot.time_hhmm}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div>
              <label className="block text-xs text-tx-secondary mb-1">Your Full Name</label>
              <input
                type="text"
                required
                value={prospectName}
                onChange={(e) => setProspectName(e.target.value)}
                placeholder="Karthik Reddy"
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>

            <div>
              <label className="block text-xs text-tx-secondary mb-1">Mobile Number (WhatsApp / SMS)</label>
              <input
                type="tel"
                required
                value={prospectPhone}
                onChange={(e) => setProspectPhone(e.target.value)}
                placeholder="+919849012345"
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>

            <div>
              <label className="block text-xs text-tx-secondary mb-1">Budget / Notes (Optional)</label>
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Corner plot, bank loan check..."
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>

            <button
              type="submit"
              disabled={submitting || !selectedSlot || Boolean(slotsError)}
              className="w-full h-10 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-50 disabled:cursor-not-allowed text-white text-xs font-medium cursor-pointer transition-colors"
            >
              {submitting
                ? 'Confirming visit…'
                : selectedSlot
                ? `Confirm ${selectedSlot} IST Visit`
                : 'Select an available slot'}
            </button>
          </form>
        </div>
      )}
    </PortalShell>
  );
}
