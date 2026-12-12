import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ErrorBanner } from '../ui/StateViews';
import {
  type BookingConfirmationStatus,
  type CalendarSlotItem,
  type ClientDashboardResponse,
  type ClientSlotsResponse,
  type EnrichedBooking,
  formatSlotTime,
} from '../../lib/api';
import { localDateIso } from '../../lib/navigation';

interface Props {
  data: ClientDashboardResponse;
  visitNoun: string;
  itemNoun: string;
  itemPlural: string;
  filteredBookings: EnrichedBooking[];
  statusFilter: string;
  onStatusFilterChange: (val: string) => void;
  projectFilter: string;
  onProjectFilterChange: (val: string) => void;
  timelineDate: string;
  onTimelineDateChange: (val: string) => void;
  liveSlots: ClientSlotsResponse | null;
  slotsLoading: boolean;
  onRetrySlots: () => void;
  actionBusy: boolean;
  onEditBooking: (b: EnrichedBooking) => void;
  onSelectCallTranscript: (callSessionId: string, switchTab?: boolean) => void;
  onBookingStatus: (bookingId: string, nextStatus: BookingConfirmationStatus) => void;
  onDeleteBooking: (bookingId: string) => void;
  onQuickBookSlot: (timeHhmm: string) => void;
}

const bookingStatus = {
  confirmed: { name: 'Confirmed', style: 'bg-sr-indigo-50 text-sr-indigo-900' },
  completed: { name: 'Completed', style: 'bg-emerald-50 text-emerald-900' },
  rescheduled: { name: 'Rescheduled', style: 'bg-sky-50 text-sky-900' },
  cancelled: { name: 'Cancelled', style: 'bg-portal-bg text-tx-secondary' },
  reconciliation_required: { name: 'Awaiting calendar confirmation', style: 'bg-amber-50 text-amber-950' },
} satisfies Record<BookingConfirmationStatus, { name: string; style: string }>;

const actionStyle = 'inline-flex min-h-11 cursor-pointer items-center rounded-lg border border-portal-border-strong px-3 text-sm font-medium text-tx hover:bg-portal-bg disabled:cursor-not-allowed disabled:opacity-60';
const fieldStyle = 'min-h-11 max-w-full min-w-0 rounded-lg border border-portal-border-strong bg-white px-2.5 text-sm text-tx';

function localBookingDay(iso: string, formatter: Intl.DateTimeFormat) {
  const timestamp = Date.parse(iso);
  return Number.isFinite(timestamp) ? formatter.format(timestamp) : '';
}

function shiftedDay(date: string, offset: number) {
  const day = new Date(`${date}T12:00:00Z`);
  day.setUTCDate(day.getUTCDate() + offset);
  return day.toISOString().slice(0, 10);
}

function isScheduled(booking: EnrichedBooking) {
  return booking.confirmation_status === 'confirmed' || booking.confirmation_status === 'rescheduled';
}

export function isBookableSlot(slot: CalendarSlotItem, now = Date.now()) {
  return slot.available && slot.reason === 'available' && Date.parse(slot.start_iso) > now;
}

function BookingCard({
  booking,
  timezone,
  showDate,
  actionBusy,
  onEditBooking,
  onSelectCallTranscript,
  onBookingStatus,
  onDeleteBooking,
}: Pick<Props, 'actionBusy' | 'onEditBooking' | 'onSelectCallTranscript' | 'onBookingStatus' | 'onDeleteBooking'> & {
  booking: EnrichedBooking;
  timezone: string;
  showDate: boolean;
}) {
  const status = bookingStatus[booking.confirmation_status];
  const time = new Intl.DateTimeFormat('en-IN', { timeZone: timezone, hour: 'numeric', minute: '2-digit' });
  const startTime = Date.parse(booking.scheduled_start);
  const endTime = Date.parse(booking.scheduled_end);
  const label = showDate || !Number.isFinite(startTime)
    ? formatSlotTime(booking.scheduled_start, timezone)
    : time.format(startTime);

  return (
    <li className="min-w-0 rounded-xl border border-portal-border bg-white px-3.5 py-3 sm:px-4">
      <article aria-label={`Booking for ${booking.prospect_name}`}>
        <div className="grid gap-2 sm:grid-cols-[minmax(100px,0.85fr)_minmax(0,2fr)] sm:gap-4">
          <div className="min-w-0">
            <time dateTime={booking.scheduled_start} className="block text-sm font-semibold tabular-nums text-sr-indigo-900">
              {label}
            </time>
            {!showDate && Number.isFinite(endTime) && endTime > startTime && (
              <span className="block text-xs text-tx-secondary">to {time.format(endTime)}</span>
            )}
          </div>
          <div className="flex min-w-0 flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="wrap-break-word text-base font-semibold">{booking.prospect_name}</p>
              <p className="wrap-break-word text-sm text-tx-secondary">{booking.project_name}</p>
            </div>
            <span className={`rounded-md px-2 py-1 text-xs font-medium ${status.style}`}>{status.name}</span>
          </div>
        </div>
        <details className="mt-2">
          <summary className="min-h-11 cursor-pointer content-center text-sm font-medium text-sr-indigo-900">
            Details and actions<span className="sr-only"> for {booking.prospect_name}</span>
          </summary>
          <div className="space-y-3 border-t border-portal-border pt-3 text-sm">
            <dl className="grid gap-2 text-tx-secondary">
              {booking.visit_id && <div><dt className="inline font-medium text-tx">Visit ID </dt><dd className="inline font-mono">{booking.visit_id}</dd></div>}
              {booking.prospect_phone && <div><dt className="inline font-medium text-tx">Phone </dt><dd className="inline wrap-break-word">{booking.prospect_phone}</dd></div>}
              {booking.notes && <div><dt className="font-medium text-tx">Notes</dt><dd className="whitespace-pre-wrap wrap-break-word">{booking.notes}</dd></div>}
              {(booking.whatsapp_dispatched || booking.sms_dispatched) && (
                <div>
                  <dt className="inline font-medium text-tx">Notifications dispatched </dt>
                  <dd className="inline">{[booking.whatsapp_dispatched && 'WhatsApp', booking.sms_dispatched && 'SMS'].filter(Boolean).join(', ')}</dd>
                </div>
              )}
            </dl>
            <div className="flex flex-wrap gap-2">
              <Link to={`/visit/${encodeURIComponent(booking.id)}`} className={actionStyle}>Manage visit</Link>
              <button type="button" onClick={() => onEditBooking(booking)} className={actionStyle}>Edit booking</button>
              {booking.call_session_id && (
                <button type="button" onClick={() => onSelectCallTranscript(booking.call_session_id!, true)} className={actionStyle}>Call transcript</button>
              )}
              {booking.confirmation_status !== 'completed' && booking.confirmation_status !== 'cancelled' && (
                <button type="button" disabled={actionBusy} onClick={() => onBookingStatus(booking.id, 'completed')} className={actionStyle}>Mark complete</button>
              )}
              <button type="button" disabled={actionBusy} onClick={() => onDeleteBooking(booking.id)} className="min-h-11 rounded-lg px-3 text-sm font-medium text-red-800 underline underline-offset-4 hover:bg-red-50 disabled:opacity-60">Delete booking</button>
            </div>
          </div>
        </details>
      </article>
    </li>
  );
}

export function ClientSchedulePanel({
  data,
  visitNoun,
  itemNoun,
  itemPlural,
  filteredBookings,
  statusFilter,
  onStatusFilterChange,
  projectFilter,
  onProjectFilterChange,
  timelineDate,
  onTimelineDateChange,
  liveSlots,
  slotsLoading,
  onRetrySlots,
  actionBusy,
  onEditBooking,
  onSelectCallTranscript,
  onBookingStatus,
  onDeleteBooking,
  onQuickBookSlot,
}: Props) {
  const [range, setRange] = useState<'day' | 'all'>('day');
  const { timezone } = data.client.agency;
  const today = localDateIso(0, timezone);

  const now = Date.now();
  const dayFormatter = new Intl.DateTimeFormat('en-CA', { timeZone: timezone, year: 'numeric', month: '2-digit', day: '2-digit' });
  const selectedDate = timelineDate ? new Date(`${timelineDate}T12:00:00Z`) : null;
  const hasSelectedDate = selectedDate !== null && Number.isFinite(selectedDate.getTime());
  const dateLabel = hasSelectedDate
    ? new Intl.DateTimeFormat('en-IN', { dateStyle: 'full', timeZone: 'UTC' }).format(selectedDate)
    : 'Choose a date';
  const slotsForDay = !slotsLoading && liveSlots?.date === timelineDate ? liveSlots : null;
  const slots = slotsForDay?.slots ?? [];
  const openSlots = slots.filter((slot) => isBookableSlot(slot, now));
  const closedSlots = slots.filter((slot) => !isBookableSlot(slot, now));
  const onSelectedDay = (booking: EnrichedBooking) => localBookingDay(booking.scheduled_start, dayFormatter) === timelineDate;
  const dailyBookings = data.bookings.filter(onSelectedDay);
  const scheduled = dailyBookings.filter(isScheduled);
  const nextBooking = scheduled
    .filter((booking) => Date.parse(booking.scheduled_start) > now)
    .sort((a, b) => Date.parse(a.scheduled_start) - Date.parse(b.scheduled_start))[0];
  const pending = dailyBookings.filter((booking) => booking.confirmation_status === 'reconciliation_required').length;
  const scopedBookings = range === 'day' ? filteredBookings.filter(onSelectedDay) : filteredBookings;
  const visibleBookings = [...scopedBookings].sort((a, b) =>
    range === 'day'
      ? Date.parse(a.scheduled_start) - Date.parse(b.scheduled_start)
      : Date.parse(b.scheduled_start) - Date.parse(a.scheduled_start)
  );
  const hasBookingsInRange = Boolean(range === 'all' ? data.bookings.length : dailyBookings.length);

  const weekDate = hasSelectedDate ? timelineDate : today;
  const weekday = new Date(`${weekDate}T12:00:00Z`).getUTCDay();
  const monday = shiftedDay(weekDate, -((weekday + 6) % 7));
  const week = Array.from({ length: 7 }, (_, index) => shiftedDay(monday, index));
  const counts = new Map<string, number>();
  for (const booking of data.bookings) {
    if (!isScheduled(booking)) continue;
    const day = localBookingDay(booking.scheduled_start, dayFormatter);
    counts.set(day, (counts.get(day) ?? 0) + 1);
  }

  function selectDay(day: string) {
    setRange('day');
    onTimelineDateChange(day);
  }

  return (
    <div className="min-w-0 space-y-4">
      <section className="rounded-xl border border-portal-border bg-white" aria-labelledby="schedule-date-heading">
        <div className="flex flex-wrap items-center justify-between gap-3 p-4">
          <div>
            <h2 id="schedule-date-heading" className="text-xl font-semibold tracking-tight">{dateLabel}</h2>
            <p className="mt-1 text-sm text-tx-secondary">{timezone.replaceAll('_', ' ')}</p>
          </div>
          <div className="flex max-w-full flex-wrap items-center gap-2">
            <button type="button" onClick={() => selectDay(today)} className={actionStyle}>Today</button>
            <div className="inline-flex max-w-full items-center rounded-lg border border-portal-border-strong">
              <button type="button" aria-label="Previous day" disabled={!hasSelectedDate} onClick={() => selectDay(shiftedDay(timelineDate, -1))} className="h-11 w-10 border-r border-portal-border text-xl hover:bg-sf-secondary">‹</button>
              <input type="date" aria-label="Schedule date" value={timelineDate}
                onChange={(event) => selectDay(event.target.value)}
                className="h-11 w-32 min-w-0 px-2 text-sm [color-scheme:light]" />
              <button type="button" aria-label="Next day" disabled={!hasSelectedDate} onClick={() => selectDay(shiftedDay(timelineDate, 1))} className="h-11 w-10 border-l border-portal-border text-xl hover:bg-sf-secondary">›</button>
            </div>
          </div>
        </div>
        <div role="group" aria-label="Weekly schedule" className="grid grid-cols-7 gap-1 px-2 pb-3 sm:gap-2 sm:px-4 sm:pb-4">
          {week.map((day, index) => {
            const count = counts.get(day) ?? 0;
            const selected = day === timelineDate;
            return (
              <button
                key={day}
                type="button"
                aria-pressed={selected}
                aria-current={day === today ? 'date' : undefined}
                onClick={() => selectDay(day)}
                className={`flex min-w-0 flex-col items-center gap-1 rounded-lg border py-2 text-sm tabular-nums sm:py-3 ${
                  selected ? 'border-sr-indigo-700 bg-sr-indigo-100 text-sr-indigo-900'
                    : 'border-transparent bg-sf-secondary text-tx hover:bg-sf-tertiary'
                }`}
              >
                <span className="text-xs">{['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'][index]}</span>
                <span className="text-lg font-semibold">{Number(day.slice(-2))}</span>
                {!data.isFallback && (
                  <span className="text-xs">
                    <span className="max-sm:sr-only">{count} scheduled</span>
                    <span aria-hidden="true" className={`block size-1.5 rounded-full sm:hidden ${count ? "bg-sr-indigo-700" : "bg-transparent"}`} />
                  </span>
                )}
              </button>
            );
          })}
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-portal-border px-4 py-3 text-sm">
          <span>Scheduled <strong>{timelineDate && !data.isFallback ? scheduled.length : '—'}</strong></span>
          <a href="#schedule-availability" className="text-sr-indigo-700 hover:underline">
            Open times <strong aria-live="polite">{slotsForDay ? openSlots.length : '—'}</strong>
          </a>
          {pending > 0 && <span className="text-amber-900">{pending} awaiting calendar confirmation</span>}
          {nextBooking && (
            <p className="wrap-anywhere sm:ml-auto">
              <strong>Up next</strong> {nextBooking.prospect_name} · {formatSlotTime(nextBooking.scheduled_start, timezone)}
            </p>
          )}
        </div>
      </section>

      <div className="grid min-w-0 items-start gap-4 md:grid-cols-[minmax(0,1.3fr)_minmax(300px,1fr)]">
        <section aria-labelledby="schedule-agenda-heading" className="min-w-0 rounded-xl border border-portal-border bg-white">
          <header className="flex flex-wrap items-center justify-between gap-3 border-b border-portal-border px-4 py-4">
            <div>
              <h2 id="schedule-agenda-heading" className="text-lg font-semibold">Agenda</h2>
              {!data.isFallback && <p className="mt-1 text-sm text-tx-secondary">{visibleBookings.length} {visibleBookings.length === 1 ? 'booking' : 'bookings'}</p>}
            </div>
            <div role="group" aria-label="Agenda date range" className="flex rounded-lg border border-portal-border bg-portal-bg p-1">
              {([{ id: 'day', label: 'Selected day' }, { id: 'all', label: 'All visits' }] as const).map((option) => (
                <button key={option.id} type="button" aria-pressed={range === option.id} onClick={() => setRange(option.id)} className={`min-h-11 rounded-md px-2.5 text-sm font-semibold ${range === option.id ? 'bg-white text-sr-indigo-900 shadow-xs' : 'text-tx-secondary hover:text-tx'}`}>
                  {option.label}
                </button>
              ))}
            </div>
          </header>

          {data.bookings.length > 0 && (
            <div className="flex flex-wrap gap-2 border-b border-portal-border px-4 py-3">
              <select aria-label="Filter by status" value={statusFilter} onChange={(event) => onStatusFilterChange(event.target.value)} className={fieldStyle}>
                <option value="all">All statuses</option>
                {Object.entries(bookingStatus).map(([status, { name }]) => <option key={status} value={status}>{name}</option>)}
              </select>
              <select aria-label={`Filter by ${itemNoun}`} value={projectFilter} onChange={(event) => onProjectFilterChange(event.target.value)} className={fieldStyle}>
                <option value="all">All {itemPlural}</option>
                {data.client.inventory.map((item) => <option key={item.project_id} value={item.name}>{item.name}</option>)}
              </select>
            </div>
          )}

          {visibleBookings.length > 0 ? (
            <ul className="space-y-2.5 bg-portal-surface/60 p-3 sm:p-4">
              {visibleBookings.map((booking) => (
                <BookingCard key={booking.id} booking={booking} timezone={timezone} showDate={range === 'all'} actionBusy={actionBusy}
                  onEditBooking={onEditBooking} onSelectCallTranscript={onSelectCallTranscript}
                  onBookingStatus={onBookingStatus} onDeleteBooking={onDeleteBooking} />
              ))}
            </ul>
          ) : (
            <div className="px-4 py-6 sm:p-6">
              <p className="font-semibold">
                {data.isFallback ? 'Agenda unavailable' : hasBookingsInRange ? 'No bookings match your filters' : range === 'day' ? 'Nothing booked for this date' : `No ${visitNoun.toLowerCase()} yet`}
              </p>
              <p className="mt-1 text-sm leading-relaxed text-tx-secondary">
                {data.isFallback ? 'Check the workspace status above and try again.' : hasBookingsInRange ? 'Change the filters or clear your search.' : range === 'day' && data.bookings.length ? 'Choose another date or switch to All visits.' : openSlots.length ? 'Choose an open time to create a booking, or share your booking link.' : 'Check another date or share your booking link.'}
              </p>
            </div>
          )}
        </section>

        <section id="schedule-availability" aria-labelledby="schedule-availability-heading" className="min-w-0 scroll-mt-20 rounded-xl border border-portal-border bg-white">
          <header className="flex flex-wrap items-start justify-between gap-2 border-b border-portal-border px-4 py-4">
            <div>
              <h2 id="schedule-availability-heading" className="text-lg font-semibold">Availability</h2>
              <p className="mt-1 text-sm text-tx-secondary">{slotsForDay?.visit_duration_minutes ?? data.client.integrations.visit_duration_minutes} minutes per booking</p>
            </div>
            {slotsForDay && (
              <span className="rounded-md border border-portal-border bg-portal-bg px-2 py-1 text-xs text-tx-secondary">
                {slotsForDay.google_sync.connected ? 'Google Calendar' : 'Workspace calendar'}
              </span>
            )}
          </header>

          <div className="space-y-3 p-4">
            {!timelineDate ? (
              <p role="status" className="text-sm text-tx-secondary">Choose a date to check availability.</p>
            ) : slotsLoading ? (
              <p role="status" className="text-sm text-tx-secondary">Checking calendar availability…</p>
            ) : !slotsForDay ? (
              <ErrorBanner message="We couldn’t load calendar availability." onRetry={onRetrySlots} />
            ) : (
              <>
                {slotsForDay.google_sync.error && <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-950">Google Calendar couldn’t be checked. These times reflect workspace bookings only.</p>}
                {openSlots.length > 0 ? (
                  <>
                    <p className="text-sm text-tx-secondary">Choose a time to start a booking.</p>
                    <ul className="grid grid-cols-2 gap-2" aria-label="Available times">
                      {openSlots.map((slot) => (
                        <li key={slot.start_iso}>
                          <button
                            type="button"
                            onClick={() => {
                              if (isBookableSlot(slot)) onQuickBookSlot(slot.time_hhmm);
                              else onRetrySlots();
                            }}
                            aria-label={`Book at ${slot.label}`}
                            className="flex min-h-12 w-full flex-wrap items-center justify-between gap-1 rounded-lg border border-portal-border-strong bg-white px-2.5 py-2 text-left text-sm text-sr-indigo-900 hover:border-sr-indigo-500 hover:bg-sr-indigo-100"
                          >
                            <span className="font-semibold tabular-nums">{slot.label.split(' – ')[0]}</span>
                            <span aria-hidden="true" className="text-xs font-medium">+ Book</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </>
                ) : (
                  <div>
                    <p className="text-sm font-semibold">No open times on this date</p>
                    <p className="mt-1 text-sm text-tx-secondary">Choose another date to see more times.</p>
                  </div>
                )}
                {closedSlots.length > 0 && (
                  <details className="border-t border-portal-border pt-2">
                    <summary className="min-h-11 cursor-pointer content-center text-sm font-medium text-tx-secondary">Unavailable times ({closedSlots.length})</summary>
                    <ul className="space-y-2">
                      {closedSlots.map((slot) => (
                        <li key={slot.start_iso} className="flex flex-wrap items-baseline justify-between gap-1 rounded-lg bg-portal-bg px-2.5 py-2 text-sm">
                          <span className="tabular-nums">{slot.label}</span>
                          {slot.booking ? (
                            <Link to={`/visit/${encodeURIComponent(slot.booking.id)}`} className="wrap-break-word text-sr-indigo-900 underline underline-offset-2">
                              Booked · {slot.booking.prospect_name}
                            </Link>
                          ) : (
                            <span className="text-tx-secondary">{slot.reason === 'booked' ? 'Booked' : slot.reason === 'google_busy' ? 'Blocked on Google Calendar' : 'Time has passed'}</span>
                          )}
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
