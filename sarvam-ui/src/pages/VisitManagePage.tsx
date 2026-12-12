import React, { useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { PortalShell } from '../components/PortalShell';
import { Modal } from '../components/ui/Modal';
import { ErrorBanner } from '../components/ui/StateViews';
import {
  apiFetch,
  CalendarSlotItem,
  ClientSlotsResponse,
  formatSlotTime,
  safeHref,
  SingleBookingDetailResponse,
} from '../lib/api';
import { localDateIso, localTomorrowIso } from '../lib/navigation';

function downloadIcsInvite(detail: SingleBookingDetailResponse) {
  const b = detail.booking;
  const toIcsDate = (iso: string) => new Date(iso).toISOString().replace(/[-:]/g, '').replace(/\.\d{3}/, '');
  const ics = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//iReceptionist//Visit Itinerary//EN',
    'BEGIN:VEVENT',
    `UID:${b.id}@ireceptionist`,
    `DTSTAMP:${toIcsDate(new Date().toISOString())}`,
    `DTSTART:${toIcsDate(b.scheduled_start)}`,
    `DTEND:${toIcsDate(b.scheduled_end)}`,
    `SUMMARY:${b.project_name} — ${detail.agency.name || 'Scheduled Visit'}`,
    `DESCRIPTION:Prospect: ${b.prospect_name} (${b.prospect_phone})\\nCoordinator: ${detail.agency.failover_agent_name || ''} ${detail.agency.failover_agent_phone || ''}`,
    'END:VEVENT',
    'END:VCALENDAR',
  ].join('\r\n');
  const blob = new Blob([ics], { type: 'text/calendar;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `visit-${b.id.slice(0, 8)}.ics`;
  a.click();
  URL.revokeObjectURL(url);
}

export function VisitManagePage() {
  const { bookingId = 'bk-demo-101' } = useParams();
  const [searchParams] = useSearchParams();
  const manageToken = searchParams.get('token') || '';
  return <VisitDetails key={`${bookingId}?${manageToken}`} bookingId={bookingId} manageToken={manageToken} />;
}

function VisitDetails({ bookingId, manageToken }: { bookingId: string; manageToken: string }) {
  const [phoneLast4, setPhoneLast4] = useState('');
  const [needsPhoneVerify, setNeedsPhoneVerify] = useState(false);

  const [detail, setDetail] = useState<SingleBookingDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // Reschedule state
  const [reschedOpen, setReschedOpen] = useState(false);
  const [reschedDate, setReschedDate] = useState(() => localTomorrowIso());
  const [slots, setSlots] = useState<CalendarSlotItem[] | null>(null);
  const [slotsFailed, setSlotsFailed] = useState(false);
  const [slotAttempt, setSlotAttempt] = useState(0);
  const [selectedSlot, setSelectedSlot] = useState('');
  const [cancelOpen, setCancelOpen] = useState(false);
  const slotClientId = detail?.booking.client_id;

  const resetSlots = () => {
    setSlots(null);
    setSlotsFailed(false);
    setSelectedSlot('');
  };

  const retrySlots = () => {
    resetSlots();
    setSlotAttempt((attempt) => attempt + 1);
  };

  const authQuerySuffix = (overrideLast4?: string) => {
    const p = new URLSearchParams();
    if (manageToken) p.set('token', manageToken);
    const l4 = (overrideLast4 ?? phoneLast4).trim();
    if (l4) p.set('phone_last4', l4);
    const qs = p.toString();
    return qs ? `?${qs}` : '';
  };

  const loadDetail = async (overrideLast4?: string) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await apiFetch<SingleBookingDetailResponse>(
        `/api/v1/bookings/${encodeURIComponent(bookingId)}${authQuerySuffix(overrideLast4)}`
      );
      setDetail(res);
      setNeedsPhoneVerify(false);
      setReschedDate(res.booking.scheduled_start.slice(0, 10));
    } catch (err) {
      const msg = err instanceof Error ? err.message : '';
      if (msg.includes('401') || msg.toLowerCase().includes('last 4 digits')) {
        setNeedsPhoneVerify(true);
        setDetail(null);
        if (overrideLast4) setErrorMsg('Those digits didn’t match. Check the number used for booking.');
        return;
      }
      setDetail(null);
      setErrorMsg(msg || 'Booking not found or server unavailable.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDetail();
  }, [bookingId, manageToken]);

  useEffect(() => {
    if (!reschedOpen || !slotClientId || !reschedDate) return;
    const request = new AbortController();
    apiFetch<ClientSlotsResponse>(
      `/api/v1/clients/${encodeURIComponent(slotClientId)}/slots?date=${encodeURIComponent(reschedDate)}`,
      { signal: request.signal },
    )
      .then((res) => {
        if (!request.signal.aborted) setSlots(res.slots.filter((slot) => slot.available));
      })
      .catch(() => {
        if (!request.signal.aborted) setSlotsFailed(true);
      });
    return () => request.abort();
  }, [reschedOpen, reschedDate, slotClientId, slotAttempt]);

  const handleReschedule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail || busy || !slots?.some((slot) => slot.time_hhmm === selectedSlot)) return;
    setBusy(true);
    setErrorMsg(null);
    const newIso = `${reschedDate}T${selectedSlot}:00`;
    try {
      await apiFetch(
        `/api/v1/bookings/${encodeURIComponent(detail.booking.id)}${authQuerySuffix()}`,
        {
          method: 'PATCH',
          body: JSON.stringify({ confirmation_status: 'rescheduled', scheduled_start: newIso }),
        }
      );
      setReschedOpen(false);
      resetSlots();
      await loadDetail();
      setToast(`Rescheduled to ${reschedDate} at ${selectedSlot}.`);
    } catch {
      setErrorMsg('We couldn’t change this visit. Check the refreshed times and try again.');
      retrySlots();
    } finally {
      setBusy(false);
    }
  };

  const handleCancel = async () => {
    if (!detail || busy) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      await apiFetch(
        `/api/v1/bookings/${encodeURIComponent(detail.booking.id)}${authQuerySuffix()}`,
        {
          method: 'PATCH',
          body: JSON.stringify({ confirmation_status: 'cancelled' }),
        }
      );
      setCancelOpen(false);
      await loadDetail();
      setToast('Visit cancelled.');
    } catch {
      setCancelOpen(false);
      setErrorMsg('We couldn’t cancel your visit. Try again.');
    } finally {
      setBusy(false);
    }
  };

  const b = detail?.booking;
  const isLocked = b?.confirmation_status === 'completed' || b?.confirmation_status === 'cancelled';

  return (
    <PortalShell
      audience="visitor"
      title={loading ? 'Loading visit...' : `${b?.project_name || 'Visit'} — ${detail?.agency.name || ''}`}
      subtitle={`Booking Reference #${bookingId.slice(0, 12)} · Timezone: ${detail?.agency.timezone || 'Asia/Kolkata'}`}
      rightSlot={
        b && (
          <Link to={`/book/${encodeURIComponent(b.client_id)}`} className="action-link action-link-secondary">
            Book another visit
          </Link>
        )
      }
    >
      {needsPhoneVerify && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            loadDetail(phoneLast4);
          }}
          className="max-w-md mx-auto rounded-2xl border border-[#e4e6ef] bg-white p-6 space-y-4 text-xs mb-6"
        >
          <h2 className="font-matter font-semibold text-base text-tx">Verify Your Mobile Number</h2>
          <p className="text-tx-secondary">
            To protect your visit itinerary, enter the last 4 digits of the phone number used when booking.
          </p>
          <label htmlFor="visit-phone-last-four" className="block text-sm font-medium">Last 4 digits</label>
          <input
            id="visit-phone-last-four"
            type="text"
            inputMode="numeric"
            maxLength={4}
            minLength={4}
            required
            value={phoneLast4}
            onChange={(e) => setPhoneLast4(e.target.value.replace(/\D/g, '').slice(0, 4))}
            placeholder="Last 4 digits (e.g. 6454)"
            className="w-full h-10 px-3 rounded-lg border border-[#dcdfe9] text-sm tracking-widest"
          />
          <button
            type="submit"
            disabled={loading}
            className="w-full h-10 rounded-xl bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white font-semibold cursor-pointer"
          >
            {loading ? 'Verifying…' : 'Unlock Visit Itinerary'}
          </button>
        </form>
      )}
      {toast && (
        <div role="status" className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-900">
          {toast}
        </div>
      )}
      {errorMsg && (
        <div role="alert" className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-900">
          {errorMsg}
        </div>
      )}

      {detail && b && (
        <div className="max-w-3xl space-y-5">
          {/* Status + Summary Card */}
          <div className="app-panel space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[#eef0f6]">
              <div>
                <p className="text-sm font-medium text-tx-secondary">
                  Visit status
                </p>
                <span
                  className={`inline-block mt-1 px-3 py-1 rounded-full text-xs font-matter-semi-mono uppercase border ${
                    b.confirmation_status === 'confirmed' || b.confirmation_status === 'rescheduled'
                      ? 'bg-sr-indigo-50 text-sr-indigo-800 border-sr-indigo-200'
                      : b.confirmation_status === 'completed'
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : 'bg-red-50 text-red-800 border-red-200'
                  }`}
                >
                  {b.confirmation_status === 'reconciliation_required' ? 'Awaiting calendar confirmation' : b.confirmation_status}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {b.calendar_link && safeHref(b.calendar_link) !== '#' && (
                  <a
                    href={safeHref(b.calendar_link)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="h-9 px-3.5 rounded-lg border border-[#dcdfe9] hover:bg-[#f4f5f8] text-xs font-medium text-tx inline-flex items-center"
                  >
                    Open in Google Calendar
                  </a>
                )}
                <button
                  type="button"
                  onClick={() => downloadIcsInvite(detail)}
                  className="h-9 px-3.5 rounded-lg border border-[#dcdfe9] hover:bg-[#f4f5f8] text-xs font-medium text-tx cursor-pointer"
                >
                  Download calendar file
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm">
              <div>
                <p className="text-xs text-tx-tertiary">Scheduled Date &amp; Time</p>
                <p className="font-semibold text-tx mt-0.5">
                {formatSlotTime(b.scheduled_start, detail?.agency.timezone)}
              </p>
                <p className="text-xs text-tx-secondary mt-0.5">{detail.visit_duration_minutes} minutes</p>
              </div>
              <div>
                <p className="text-xs text-tx-tertiary">Prospect</p>
                <p className="font-semibold text-tx mt-0.5">{b.prospect_name}</p>
                <p className="text-xs font-mono text-tx-secondary mt-0.5">{b.prospect_phone}</p>
              </div>
              <div>
                <p className="text-xs text-tx-tertiary">Agency &amp; City</p>
                <p className="font-medium text-tx mt-0.5">
                  {detail.agency.name} ({detail.agency.city})
                </p>
              </div>
              <div>
                <p className="text-xs text-tx-tertiary">Dedicated Coordinator</p>
                <p className="font-medium text-tx mt-0.5">{detail.agency.failover_agent_name}</p>
                <a
                  href={`tel:${detail.agency.failover_agent_phone}`}
                  className="text-xs text-sr-indigo-700 hover:underline font-mono"
                >
                  {detail.agency.failover_agent_phone}
                </a>
              </div>
            </div>

            {!isLocked && (
              <div className="pt-4 border-t border-[#eef0f6] flex flex-wrap items-center justify-between gap-3">
                <button
                  type="button"
                  className="action-link action-link-primary"
                  aria-expanded={reschedOpen}
                  aria-controls={reschedOpen ? 'reschedule-form' : undefined}
                  disabled={busy}
                  onClick={() => {
                    resetSlots();
                    setReschedOpen((open) => !open);
                  }}
                >
                  {reschedOpen ? 'Hide available times' : 'Reschedule visit'}
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setCancelOpen(true)}
                  className="min-h-11 px-4 rounded-full border border-red-200 text-red-700 hover:bg-red-50 disabled:opacity-60 text-xs font-medium cursor-pointer"
                >
                  Cancel visit
                </button>
              </div>
            )}
          </div>

          {/* Interactive Reschedule Picker */}
          {reschedOpen && !isLocked && (
            <form
              id="reschedule-form"
              onSubmit={handleReschedule}
              className="rounded-2xl border border-[#e4e6ef] bg-white p-6 space-y-4"
            >
              <h2 className="font-semibold text-lg">Choose a new visit time</h2>
              <label className="block text-sm font-medium">
                New visit date
                <input
                  type="date"
                  required
                  disabled={busy}
                  min={localDateIso(0, detail.agency.timezone)}
                  value={reschedDate}
                  onChange={(event) => {
                    resetSlots();
                    setReschedDate(event.target.value);
                  }}
                  className="mt-1 block min-h-11 rounded-lg border border-form-control bg-white px-3 text-base"
                />
              </label>

              <fieldset disabled={busy} className="space-y-2">
                <legend className="text-sm font-semibold">Available times ({detail.agency.timezone})</legend>
                {slotsFailed ? (
                  <ErrorBanner message="We couldn’t load times for this date." onRetry={retrySlots} />
                ) : (
                  <p role="status" className="text-sm text-tx-secondary">
                    {!reschedDate ? 'Choose a date to see available times.' : !slots ? 'Checking availability…' :
                      slots.length === 0 ? 'No times available. Choose another date.' :
                      `${slots.length} ${slots.length === 1 ? 'time' : 'times'} available.`}
                  </p>
                )}
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                  {slots?.map((slot) => (
                    <label key={slot.time_hhmm} className="flex min-h-11 cursor-pointer items-center gap-2 rounded-lg border border-form-control bg-white px-3 text-sm has-checked:border-sr-indigo-700 has-checked:bg-sr-indigo-100">
                      <input required type="radio" name="reschedule-time" className="accent-sr-indigo-700"
                        checked={selectedSlot === slot.time_hhmm} onChange={() => setSelectedSlot(slot.time_hhmm)} />
                      {slot.time_hhmm}
                    </label>
                  ))}
                </div>
              </fieldset>

              <button
                type="submit"
                disabled={busy || !selectedSlot}
                className="action-link action-link-primary"
              >
                {busy ? 'Rescheduling…' : 'Confirm new time'}
              </button>
            </form>
          )}
        </div>
      )}
      <Modal
        open={cancelOpen}
        onClose={() => { if (!busy) setCancelOpen(false); }}
        title="Cancel this visit?"
        subtitle="The scheduled time will be released. You can book another visit later."
      >
        <div className="flex flex-wrap gap-2">
          <button type="button" disabled={busy} onClick={() => setCancelOpen(false)} className="action-link action-link-secondary">
            Keep visit
          </button>
          <button type="button" disabled={busy} onClick={handleCancel} className="action-link border-red-700 text-red-800 hover:bg-red-50">
            {busy ? 'Cancelling…' : 'Yes, cancel visit'}
          </button>
        </div>
      </Modal>
    </PortalShell>
  );
}
