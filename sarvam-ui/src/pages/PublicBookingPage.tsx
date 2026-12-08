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
  formatSlotTime,
} from '../lib/api';

export function PublicBookingPage() {
  const { clientId = '' } = useParams();
  const [config, setConfig] = useState<ClientConfig>(() => createEmptyClientConfig(clientId));
  const [configState, setConfigState] = useState<'loading' | 'ready' | 'unavailable'>('loading');

  const [selectedProject, setSelectedProject] = useState('');
  const [dateStr, setDateStr] = useState(() => new Date(Date.now() + 86400000).toISOString().slice(0, 10));
  const [slotsData, setSlotsData] = useState<ClientSlotsResponse | null>(null);
  const [slotsError, setSlotsError] = useState<string | null>(null);
  const [selectedSlot, setSelectedSlot] = useState('');
  const [prospectName, setProspectName] = useState('');
  const [prospectPhone, setProspectPhone] = useState('+91');
  const [notes, setNotes] = useState('');
  const [bookedResult, setBookedResult] = useState<EnrichedBooking | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setConfigState('loading');
    setBookedResult(null);
    setErrorMsg(null);
    apiFetch<ClientConfig>(`/api/v1/public/clients/${encodeURIComponent(clientId)}`, {
      signal: controller.signal,
    }).then((cfg) => {
      if (controller.signal.aborted) return;
      setConfig(cfg);
      setSelectedProject(cfg.inventory[0]?.name ?? '');
      setConfigState('ready');
    }).catch(() => {
      if (!controller.signal.aborted) setConfigState('unavailable');
    });
    return () => controller.abort();
  }, [clientId]);

  const [slotsRevision, setSlotsRevision] = useState(0);
  useEffect(() => {
    setSlotsData(null);
    setSlotsError(null);
    setSelectedSlot('');
    if (configState !== 'ready' || config.client_id !== clientId || !dateStr) return;
    const controller = new AbortController();
    apiFetch<ClientSlotsResponse>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/slots?date=${encodeURIComponent(dateStr)}`,
      { signal: controller.signal }
    ).then((res) => {
      if (controller.signal.aborted) return;
      setSlotsData(res);
    }).catch(() => {
      if (!controller.signal.aborted) {
        setSlotsError('Availability could not be loaded. Select another date or try again later.');
      }
    });
    return () => controller.abort();
  }, [clientId, config.client_id, configState, dateStr, slotsRevision]);

  const displayedSlots = slotsData?.slots ?? [];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting || !selectedProject ||
        !slotsData?.slots.some((slot) => slot.available && slot.time_hhmm === selectedSlot)) return;
    setSubmitting(true);
    setErrorMsg(null);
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
      setSlotsRevision((revision) => revision + 1);
    } catch (err) {
      setErrorMsg(
        err instanceof Error
          ? err.message
          : 'Unable to reserve slot. Please check your connection and try again.'
      );
      setSlotsRevision((revision) => revision + 1);
    } finally {
      setSubmitting(false);
    }
  };

  if (configState !== 'ready' || config.client_id !== clientId) {
    return (
      <PortalShell title="Schedule a visit">
        {configState === 'unavailable' ? (
          <p role="alert">This booking page is unavailable. Check your link or contact the business.</p>
        ) : (
          <p role="status">Loading booking page…</p>
        )}
      </PortalShell>
    );
  }

  return (
    <PortalShell
      badge={`Public Self-Serve Booking · ${config.agency.city}`}
      title={`Schedule with ${config.agency.name}`}
      subtitle={`Hours: ${config.agency.operating_hours.weekdays} (Wkdays) · Coordinator: ${config.agency.failover_agent_name}`}
    >
      {bookedResult ? (
        <div className="max-w-xl mx-auto rounded-2xl border border-[#e4e6ef] bg-white p-8 text-center space-y-5">
          <h2 className="font-season-mix text-3xl text-tx">
            {bookedResult.confirmation_status === 'confirmed' ? 'Visit confirmed' : 'Visit confirmation pending'}
          </h2>
          {bookedResult.confirmation_status !== 'confirmed' && (
            <p role="status">The workspace needs to verify this appointment. Contact the business before visiting.</p>
          )}
          <p className="text-sm text-tx-secondary">
            <strong>{bookedResult.project_name}</strong> ·{' '}
            <strong>{bookedResult.prospect_name}</strong> for{' '}
            <strong>{formatSlotTime(bookedResult.scheduled_start, config.agency.timezone)}</strong>.
          </p>
          <div className="flex flex-wrap justify-center gap-3 pt-2">
            {bookedResult.manage_token && (
              <Link
                className="landing-action"
                to={`/visit/${encodeURIComponent(bookedResult.id)}?token=${encodeURIComponent(bookedResult.manage_token)}`}
              >
                Manage visit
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
            {config.inventory.length === 0 && <p>No properties or services are available for booking.</p>}
            <div className="grid grid-cols-1 gap-3">
              {config.inventory.map((item) => {
                const selected = item.name === selectedProject;
                return (
                  <button
                    key={item.project_id}
                    type="button"
                    onClick={() => setSelectedProject(item.name)}
                    aria-pressed={selected}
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
                    ? 'Google Calendar connected'
                    : 'Workspace availability'}
                </span>
              )}
            </div>

            {errorMsg && (
              <div role="alert" className="rounded-lg bg-red-50 border border-red-200 p-2.5 text-xs text-red-800">
                {errorMsg}
              </div>
            )}

            <div>
              <label htmlFor="booking-date" className="block text-xs text-tx-secondary mb-1">Preferred Date</label>
              <input
                id="booking-date"
                type="date"
                required
                value={dateStr}
                onChange={(e) => {
                  setSlotsData(null);
                  setSelectedSlot('');
                  setDateStr(e.target.value);
                }}
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs bg-white"
              />
            </div>

            <div>
              <span className="block text-xs text-tx-secondary mb-1">Available times</span>
              {slotsError ? (
                <div role="alert" className="rounded-lg bg-amber-50 border border-amber-200 p-2.5 text-xs text-amber-900">
                  {slotsError}
                </div>
              ) : displayedSlots.length === 0 ? (
                <div className="rounded-lg bg-[#f4f5f8] border border-[#e4e6ef] p-2.5 text-xs text-tx-secondary">
                  {slotsData ? 'No times are available on this date.' : dateStr ? 'Checking availability…' : 'Select a date.'}
                </div>
              ) : (
                <div className="grid grid-cols-3 gap-2 max-h-44 overflow-y-auto pr-1">
                  {displayedSlots.map((slot) => (
                    <button
                      key={slot.time_hhmm}
                      type="button"
                      disabled={!slot.available || submitting}
                      aria-pressed={selectedSlot === slot.time_hhmm}
                      title={!slot.available ? `Unavailable (${slot.reason})` : 'Select slot'}
                      onClick={() => setSelectedSlot(slot.time_hhmm)}
                      className={`py-2 rounded-lg border text-xs font-medium transition-colors ${
                        !slot.available
                          ? 'bg-[#f4f5f8] border-[#e4e6ef] text-tx-tertiary line-through cursor-not-allowed'
                          : selectedSlot === slot.time_hhmm
                          ? 'bg-sr-indigo-600 text-white border-sr-indigo-600 cursor-pointer'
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
              <label htmlFor="booking-name" className="block text-xs text-tx-secondary mb-1">Your Full Name</label>
              <input
                id="booking-name"
                type="text"
                required
                value={prospectName}
                onChange={(e) => setProspectName(e.target.value)}
                placeholder="Karthik Reddy"
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>

            <div>
              <label htmlFor="booking-phone" className="block text-xs text-tx-secondary mb-1">Mobile Number (WhatsApp / SMS)</label>
              <input
                id="booking-phone"
                type="tel"
                required
                value={prospectPhone}
                onChange={(e) => setProspectPhone(e.target.value)}
                placeholder="+919849012345"
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>

            <div>
              <label htmlFor="booking-notes" className="block text-xs text-tx-secondary mb-1">Budget / Notes (Optional)</label>
              <input
                id="booking-notes"
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder="Corner plot, bank loan check..."
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>

            <button
              type="submit"
              disabled={submitting || !selectedProject || !selectedSlot || Boolean(slotsError)}
              className="w-full h-10 rounded-lg bg-sr-indigo-600 hover:bg-sr-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed text-white text-xs font-medium cursor-pointer transition-colors"
            >
              {submitting ? 'Reserving…' : selectedSlot ? `Reserve ${selectedSlot}` : 'Select an available time'}
            </button>
          </form>
        </div>
      )}
    </PortalShell>
  );
}
