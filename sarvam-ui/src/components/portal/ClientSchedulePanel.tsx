import { Link } from 'react-router-dom';
import {
  BookingConfirmationStatus,
  ClientDashboardResponse,
  ClientSlotsResponse,
  EnrichedBooking,
  formatSlotTime,
} from '../../lib/api';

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
  daySlots: string[];
  bookingsOnDate: Map<string, EnrichedBooking>;
  actionBusy: boolean;
  onEditBooking: (b: EnrichedBooking) => void;
  onSelectCallTranscript: (callSessionId: string, switchTab?: boolean) => void;
  onBookingStatus: (bookingId: string, nextStatus: BookingConfirmationStatus) => void;
  onDeleteBooking: (bookingId: string) => void;
  onQuickBookSlot: (timeHhmm: string) => void;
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
  daySlots,
  bookingsOnDate,
  actionBusy,
  onEditBooking,
  onSelectCallTranscript,
  onBookingStatus,
  onDeleteBooking,
  onQuickBookSlot,
}: Props) {
  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
      {/* Left 8 cols: Bookings Table */}
      <div className="xl:col-span-8 rounded-xl border border-portal-border bg-white overflow-hidden">
        <div className="px-4 py-3 border-b border-portal-border bg-portal-surface flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-matter font-semibold text-sm text-tx">
            {visitNoun} Queue ({filteredBookings.length})
          </h2>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) => onStatusFilterChange(e.target.value)}
              className="h-8 px-2.5 rounded-lg border border-portal-border-strong bg-white text-xs text-tx"
            >
              <option value="all">All statuses</option>
              <option value="confirmed">Confirmed</option>
              <option value="completed">Completed</option>
              <option value="rescheduled">Rescheduled</option>
              <option value="cancelled">Cancelled</option>
            </select>
            <select
              aria-label={`Filter by ${itemNoun}`}
              value={projectFilter}
              onChange={(e) => onProjectFilterChange(e.target.value)}
              className="h-8 px-2.5 rounded-lg border border-portal-border-strong bg-white text-xs text-tx"
            >
              <option value="all">All {itemPlural}</option>
              {data.client.inventory.map((inv) => (
                <option key={inv.project_id} value={inv.name}>
                  {inv.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        {filteredBookings.length === 0 ? (
          <div className="py-12 px-4 text-center text-xs text-tx-tertiary">
            No {visitNoun.toLowerCase()} match your filters. Click an open slot on the timeline to book one.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-portal-border text-[10.5px] font-matter-semi-mono uppercase text-tx-tertiary bg-portal-surface">
                  <th className="py-2.5 pl-4 pr-2">Prospect</th>
                  <th className="py-2.5 px-2">{itemNoun}</th>
                  <th className="py-2.5 px-2">Slot Time</th>
                  <th className="py-2.5 px-2">Notifs</th>
                  <th className="py-2.5 px-2">Status</th>
                  <th className="py-2.5 pl-2 pr-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-portal-subtle">
                {filteredBookings.map((b) => (
                  <tr key={b.id} className="hover:bg-portal-surface transition-colors">
                    <td className="py-2.5 pl-4 pr-2">
                      <div className="font-medium text-tx whitespace-nowrap">{b.prospect_name}</div>
                      <div className="text-[11px] font-mono text-tx-tertiary">{b.prospect_phone}</div>
                    </td>
                    <td className="py-2.5 px-2">
                      <div className="font-medium text-tx">{b.project_name}</div>
                      {b.notes && (
                        <div className="text-[11px] text-tx-tertiary max-w-[140px] truncate">{b.notes}</div>
                      )}
                    </td>
                    <td className="py-2.5 px-2 whitespace-nowrap text-tx-secondary tabular-nums">
                      {formatSlotTime(b.scheduled_start, data.client.agency.timezone)}
                    </td>
                    <td className="py-2.5 px-2 whitespace-nowrap">
                      <div className="flex items-center gap-1">
                        {b.whatsapp_dispatched && (
                          <span className="px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700 text-[10px]">
                            WA ✓
                          </span>
                        )}
                        {b.sms_dispatched && (
                          <span className="px-1.5 py-0.5 rounded bg-portal-subtle text-tx-secondary text-[10px]">
                            SMS ✓
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="py-2.5 px-2">
                      <span
                        className={`inline-block px-1.5 py-0.5 rounded-md text-[10px] font-matter-semi-mono uppercase border ${
                          b.confirmation_status === 'confirmed'
                            ? 'bg-sr-indigo-50 text-sr-indigo-800 border-sr-indigo-200'
                            : b.confirmation_status === 'completed'
                            ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                            : 'bg-portal-bg text-tx-secondary border-portal-border-strong'
                        }`}
                      >
                        {b.confirmation_status}
                      </span>
                    </td>
                    <td className="py-2.5 pl-2 pr-4 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1">
                        <Link
                          to={`/visit/${b.id}`}
                          className="px-2 py-1 rounded border border-portal-border-strong hover:bg-portal-bg text-[11px] text-tx-secondary"
                        >
                          Manage
                        </Link>
                        <button
                          type="button"
                          onClick={() => onEditBooking(b)}
                          className="px-2 py-1 rounded border border-portal-border-strong hover:bg-portal-bg text-[11px] text-tx cursor-pointer"
                        >
                          Edit
                        </button>
                        {b.call_session_id && (
                          <button
                            type="button"
                            onClick={() => onSelectCallTranscript(b.call_session_id!, true)}
                            className="px-2 py-1 rounded border border-portal-border-strong hover:bg-portal-bg text-[11px] text-sr-indigo-700 cursor-pointer"
                          >
                            Log
                          </button>
                        )}
                        {b.confirmation_status !== 'completed' && (
                          <button
                            type="button"
                            disabled={actionBusy}
                            onClick={() => onBookingStatus(b.id, 'completed')}
                            className="px-2 py-1 rounded bg-emerald-700 hover:bg-emerald-800 disabled:opacity-60 text-white text-[11px] cursor-pointer"
                          >
                            Complete
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={actionBusy}
                          onClick={() => onDeleteBooking(b.id)}
                          className="px-2 py-1 rounded border border-red-200 hover:bg-red-50 disabled:opacity-60 text-[11px] text-red-700 cursor-pointer"
                        >
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Right 4 cols: Interactive Day Slot Timeline */}
      <div className="xl:col-span-4 rounded-xl border border-portal-border bg-white overflow-hidden">
        <div className="px-4 py-3 border-b border-portal-border bg-portal-surface flex items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="font-matter font-semibold text-sm text-tx whitespace-nowrap">Day Slot Timeline</h2>
              <span
                className={`shrink-0 whitespace-nowrap px-1.5 py-0.5 rounded text-[10px] font-matter-semi-mono border ${
                  liveSlots?.google_sync.connected
                    ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                    : 'bg-portal-bg text-tx-secondary border-portal-border-strong'
                }`}
              >
                {liveSlots?.google_sync.connected ? 'Google Live' : 'Local Sync'}
              </span>
            </div>
            <p className="text-[11px] text-tx-tertiary">
              {data.client.integrations.visit_duration_minutes}m windows (
              {data.client.integrations.slot_window_start_hour}:00–
              {data.client.integrations.slot_window_end_hour}:00)
            </p>
          </div>
          <input
            type="date"
            aria-label="Timeline date"
            value={timelineDate}
            onChange={(e) => onTimelineDateChange(e.target.value)}
            className="h-8 px-2 rounded-lg border border-portal-border-strong bg-white text-xs text-tx"
          />
        </div>

        <div className="p-3 space-y-1.5 max-h-[460px] overflow-y-auto">
          {slotsLoading && !liveSlots ? (
            <div className="p-4 text-center text-xs text-tx-tertiary">Checking calendar availability…</div>
          ) : liveSlots?.slots ? (
            liveSlots.slots.map((slot) => {
              if (slot.reason === 'booked' && slot.booking) {
                return (
                  <div
                    key={slot.time_hhmm}
                    className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-sr-indigo-200 bg-sr-indigo-50/50 text-xs"
                  >
                    <span className="font-matter-semi-mono font-medium text-sr-indigo-900 tabular-nums">
                      {slot.time_hhmm}
                    </span>
                    <Link
                      to={`/visit/${slot.booking.id}`}
                      className="truncate font-medium text-tx hover:text-sr-indigo-700"
                    >
                      {slot.booking.prospect_name} · {slot.booking.project_name}
                    </Link>
                    <span className="shrink-0 text-[10px] font-matter-semi-mono uppercase text-sr-indigo-700">
                      Booked
                    </span>
                  </div>
                );
              }
              if (slot.reason === 'google_busy') {
                return (
                  <div
                    key={slot.time_hhmm}
                    className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-amber-200 bg-amber-50/50 text-xs"
                  >
                    <span className="font-matter-semi-mono font-medium text-amber-900 tabular-nums">
                      {slot.time_hhmm}
                    </span>
                    <span className="truncate text-amber-800">Blocked on Google Calendar</span>
                    <span className="shrink-0 text-[10px] font-matter-semi-mono uppercase text-amber-700">
                      Google Busy
                    </span>
                  </div>
                );
              }
              return (
                <button
                  key={slot.time_hhmm}
                  type="button"
                  onClick={() => onQuickBookSlot(slot.time_hhmm)}
                  className="w-full flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-portal-subtle hover:border-emerald-300 hover:bg-emerald-50/40 text-xs transition-colors cursor-pointer"
                >
                  <span className="font-matter-semi-mono text-tx-secondary tabular-nums">{slot.time_hhmm}</span>
                  <span className="text-tx-tertiary">Available</span>
                  <span className="text-[11px] font-medium text-emerald-700">+ Book</span>
                </button>
              );
            })
          ) : (
            daySlots.map((slot) => {
              const booked = bookingsOnDate.get(slot);
              if (booked) {
                return (
                  <div
                    key={slot}
                    className="flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-sr-indigo-200 bg-sr-indigo-50/50 text-xs"
                  >
                    <span className="font-matter-semi-mono font-medium text-sr-indigo-900 tabular-nums">
                      {slot}
                    </span>
                    <span className="truncate font-medium text-tx">
                      {booked.prospect_name} · {booked.project_name}
                    </span>
                    <span className="shrink-0 text-[10px] font-matter-semi-mono uppercase text-sr-indigo-700">
                      Booked
                    </span>
                  </div>
                );
              }
              return (
                <button
                  key={slot}
                  type="button"
                  onClick={() => onQuickBookSlot(slot)}
                  className="w-full flex items-center justify-between gap-2 px-3 py-2 rounded-lg border border-portal-subtle hover:border-emerald-300 hover:bg-emerald-50/40 text-xs transition-colors cursor-pointer"
                >
                  <span className="font-matter-semi-mono text-tx-secondary tabular-nums">{slot}</span>
                  <span className="text-tx-tertiary">Available</span>
                  <span className="text-[11px] font-medium text-emerald-700">+ Book</span>
                </button>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
