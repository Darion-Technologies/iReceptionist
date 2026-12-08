import React, { useEffect, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { PortalShell } from '../components/PortalShell';
import { GlowButton } from '../components/SarvamPrimitives';
import {
  apiFetch,
  CalendarSlotItem,
  ClientSlotsResponse,
  FALLBACK_CLIENT_CONFIG,
  FALLBACK_DASHBOARD,
  formatSlotTime,
  SingleBookingDetailResponse,
} from '../lib/api';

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
  const [phoneLast4, setPhoneLast4] = useState('');
  const [needsPhoneVerify, setNeedsPhoneVerify] = useState(false);

  const [detail, setDetail] = useState<SingleBookingDetailResponse | null>(null);
  const [isFallback, setIsFallback] = useState(false);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // Reschedule state
  const [reschedOpen, setReschedOpen] = useState(false);
  const [reschedDate, setReschedDate] = useState(() =>
    new Date(Date.now() + 86400000).toISOString().slice(0, 10)
  );
  const [slots, setSlots] = useState<CalendarSlotItem[]>([]);
  const [selectedSlot, setSelectedSlot] = useState('11:30');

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
      setIsFallback(false);
      setNeedsPhoneVerify(false);
      setReschedDate(res.booking.scheduled_start.slice(0, 10));
    } catch (err) {
      const msg = err instanceof Error ? err.message : '';
      if (msg.includes('401') || msg.toLowerCase().includes('last 4 digits')) {
        setNeedsPhoneVerify(true);
        setDetail(null);
        setIsFallback(false);
        return;
      }
      const fb = FALLBACK_DASHBOARD.bookings.find((b) => b.id === bookingId) ?? FALLBACK_DASHBOARD.bookings[0];
      setDetail({
        booking: fb,
        agency: FALLBACK_CLIENT_CONFIG.agency,
        visit_duration_minutes: 45,
      });
      setIsFallback(true);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDetail();
  }, [bookingId, manageToken]);

  useEffect(() => {
    if (!reschedOpen || !detail) return;
    (async () => {
      try {
        const res = await apiFetch<ClientSlotsResponse>(
          `/api/v1/clients/${encodeURIComponent(detail.booking.client_id)}/slots?date=${encodeURIComponent(reschedDate)}`
        );
        setSlots(res.slots);
        const firstFree = res.slots.find((s) => s.available);
        if (firstFree) setSelectedSlot(firstFree.time_hhmm);
      } catch {
        setSlots([]);
      }
    })();
  }, [reschedOpen, reschedDate, detail?.booking.client_id]);

  const handleReschedule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!detail) return;
    const newIso = `${reschedDate}T${selectedSlot}:00`;
    if (!isFallback) {
      try {
        await apiFetch(
          `/api/v1/bookings/${encodeURIComponent(detail.booking.id)}${authQuerySuffix()}`,
          {
            method: 'PATCH',
            body: JSON.stringify({ confirmation_status: 'rescheduled', scheduled_start: newIso }),
          }
        );
        setReschedOpen(false);
        await loadDetail();
        setToast(`Rescheduled to ${reschedDate} at ${selectedSlot}. Calendar updated.`);
        return;
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : 'Unable to reschedule slot.');
        return;
      }
    }
    setDetail({
      ...detail,
      booking: {
        ...detail.booking,
        scheduled_start: newIso,
        confirmation_status: 'rescheduled',
      },
    });
    setReschedOpen(false);
    setToast(`Preview rescheduled to ${reschedDate} at ${selectedSlot}.`);
  };

  const handleCancel = async () => {
    if (!detail) return;
    if (!isFallback) {
      try {
        await apiFetch(
          `/api/v1/bookings/${encodeURIComponent(detail.booking.id)}${authQuerySuffix()}`,
          {
            method: 'PATCH',
            body: JSON.stringify({ confirmation_status: 'cancelled' }),
          }
        );
        await loadDetail();
        setToast('Visit cancelled and removed from Google Calendar.');
        return;
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : 'Cancel failed.');
        return;
      }
    }
    setDetail({
      ...detail,
      booking: { ...detail.booking, confirmation_status: 'cancelled' },
    });
    setToast('Preview visit cancelled.');
  };

  const b = detail?.booking;
  const isLocked = b?.confirmation_status === 'completed' || b?.confirmation_status === 'cancelled';

  return (
    <PortalShell
      badge="Prospect Itinerary & Manage Visit"
      title={loading ? 'Loading visit...' : `${b?.project_name || 'Visit'} — ${detail?.agency.name || ''}`}
      subtitle={`Booking Reference #${bookingId.slice(0, 12)} · Timezone: ${detail?.agency.timezone || 'Asia/Kolkata'}`}
      isFallback={isFallback}
      rightSlot={
        b && (
          <Link to={`/book/${b.client_id}`}>
            <GlowButton variant="secondary" className="!text-xs !min-h-[36px] !px-4">
              Book Another Visit
            </GlowButton>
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
          <input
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
            className="w-full h-10 rounded-xl bg-sr-indigo-600 hover:bg-sr-indigo-500 text-white font-semibold cursor-pointer"
          >
            Unlock Visit Itinerary
          </button>
        </form>
      )}
      {toast && (
        <div className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-900">
          {toast}
        </div>
      )}
      {errorMsg && (
        <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-900">
          {errorMsg}
        </div>
      )}

      {detail && b && (
        <div className="max-w-3xl mx-auto space-y-5">
          {/* Status + Summary Card */}
          <div className="rounded-2xl border border-[#e4e6ef] bg-white p-6 space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[#eef0f6]">
              <div>
                <p className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
                  Visit Status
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
                  {b.confirmation_status}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {b.calendar_link && (
                  <a
                    href={b.calendar_link}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="h-9 px-3.5 rounded-lg border border-[#dcdfe9] hover:bg-[#f4f5f8] text-xs font-medium text-tx inline-flex items-center"
                  >
                    Open in Google Calendar ↗
                  </a>
                )}
                <button
                  type="button"
                  onClick={() => downloadIcsInvite(detail)}
                  className="h-9 px-3.5 rounded-lg border border-[#dcdfe9] hover:bg-[#f4f5f8] text-xs font-medium text-tx cursor-pointer"
                >
                  Download .ics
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
                <GlowButton
                  variant="primary"
                  className="!text-xs !min-h-[38px] !px-4"
                  onClick={() => setReschedOpen((o) => !o)}
                >
                  {reschedOpen ? 'Hide Reschedule Picker' : 'Reschedule Time'}
                </GlowButton>
                <button
                  type="button"
                  onClick={handleCancel}
                  className="h-9 px-4 rounded-full border border-red-200 text-red-700 hover:bg-red-50 text-xs font-medium cursor-pointer"
                >
                  Cancel Visit
                </button>
              </div>
            )}
          </div>

          {/* Interactive Reschedule Picker */}
          {reschedOpen && !isLocked && (
            <form
              onSubmit={handleReschedule}
              className="rounded-2xl border border-[#e4e6ef] bg-white p-6 space-y-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="font-matter font-semibold text-base text-tx">Select New Visit Time</h2>
                  <p className="text-xs text-tx-tertiary">Synced directly with agency calendar</p>
                </div>
                <input
                  type="date"
                  required
                  value={reschedDate}
                  onChange={(e) => setReschedDate(e.target.value)}
                  className="h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs bg-white"
                />
              </div>

              <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
                {slots.length > 0
                  ? slots.map((s) => (
                      <button
                        key={s.time_hhmm}
                        type="button"
                        disabled={!s.available}
                        onClick={() => setSelectedSlot(s.time_hhmm)}
                        className={`py-2 rounded-lg border text-xs font-medium transition-colors ${
                          !s.available
                            ? 'bg-[#f4f5f8] text-tx-tertiary border-[#e4e6ef] line-through cursor-not-allowed'
                            : selectedSlot === s.time_hhmm
                            ? 'bg-sr-indigo-600 text-white border-sr-indigo-600 cursor-pointer'
                            : 'bg-white border-[#dcdfe9] text-tx hover:bg-[#fafbfe] cursor-pointer'
                        }`}
                      >
                        {s.time_hhmm}
                      </button>
                    ))
                  : ['10:00', '11:30', '14:30', '16:00'].map((hhmm) => (
                      <button
                        key={hhmm}
                        type="button"
                        onClick={() => setSelectedSlot(hhmm)}
                        className={`py-2 rounded-lg border text-xs font-medium cursor-pointer ${
                          selectedSlot === hhmm
                            ? 'bg-sr-indigo-600 text-white border-sr-indigo-600'
                            : 'bg-white border-[#dcdfe9] text-tx'
                        }`}
                      >
                        {hhmm}
                      </button>
                    ))}
              </div>

              <GlowButton type="submit" variant="primary" className="w-full !text-xs !min-h-[40px]">
                Confirm Reschedule to {reschedDate} at {selectedSlot}
              </GlowButton>
            </form>
          )}
        </div>
      )}
    </PortalShell>
  );
}
