import React from 'react';
import { ClientSupportResponse, formatSlotTime, SupportTicketItem } from '../../lib/api';

interface Props {
  timezone: string;
  supportData: ClientSupportResponse | null;
  dpdpPhone: string;
  onDpdpPhoneChange: (v: string) => void;
  dpdpBusy: boolean;
  onDpdpExport: () => void;
  onDpdpErase: () => void;
  ticketCat: SupportTicketItem['category'];
  onTicketCatChange: (v: SupportTicketItem['category']) => void;
  ticketPriority: SupportTicketItem['priority'];
  onTicketPriorityChange: (v: SupportTicketItem['priority']) => void;
  ticketSubject: string;
  onTicketSubjectChange: (v: string) => void;
  ticketDesc: string;
  onTicketDescChange: (v: string) => void;
  ticketCallId: string | null;
  onDetachCallId: () => void;
  ticketSaving: boolean;
  onSubmitTicket: (e: React.FormEvent) => void;
}

export function ClientSupportPanel({
  timezone,
  supportData,
  dpdpPhone,
  onDpdpPhoneChange,
  dpdpBusy,
  onDpdpExport,
  onDpdpErase,
  ticketCat,
  onTicketCatChange,
  ticketPriority,
  onTicketPriorityChange,
  ticketSubject,
  onTicketSubjectChange,
  ticketDesc,
  onTicketDescChange,
  ticketCallId,
  onDetachCallId,
  ticketSaving,
  onSubmitTicket,
}: Props) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      <div className="lg:col-span-7 space-y-4">
        <div className="rounded-xl border border-portal-border bg-white p-5 space-y-3 text-xs">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="font-matter font-semibold text-sm text-tx">
                Support Plan Coverage ({(supportData?.plan_code ?? 'growth').toUpperCase()})
              </h2>
              <p className="text-[11px] text-tx-tertiary">
                {supportData?.sla.channels ?? 'WhatsApp + In-Portal + Email'}
              </p>
            </div>
            <span className="px-2.5 py-0.5 rounded-md bg-emerald-50 text-emerald-800 border border-emerald-200 text-[10.5px] font-matter-semi-mono uppercase">
              Active Desk
            </span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            <div className="rounded-lg bg-portal-surface border border-portal-border p-3">
              <span className="text-[10.5px] text-tx-tertiary block">Coverage Window</span>
              <span className="font-semibold text-tx">
                {supportData?.sla.coverage ?? '7 Days/Week, 9 AM–9 PM IST'}
              </span>
            </div>
            <div className="rounded-lg bg-portal-surface border border-portal-border p-3">
              <span className="text-[10.5px] text-tx-tertiary block">P1 Outage SLA</span>
              <span className="font-semibold text-sr-indigo-700">{supportData?.sla.p1_sla ?? '< 1 hour'}</span>
            </div>
            <div className="rounded-lg bg-portal-surface border border-portal-border p-3">
              <span className="text-[10.5px] text-tx-tertiary block">P2 Functional SLA</span>
              <span className="font-semibold text-tx">{supportData?.sla.p2_sla ?? '< 6 hours'}</span>
            </div>
          </div>
        </div>

        <div className="rounded-xl border border-portal-border bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-portal-border bg-portal-surface">
            <h3 className="font-matter font-semibold text-sm text-tx">
              Support Tickets ({supportData?.tickets.length ?? 0})
            </h3>
          </div>
          {!(supportData?.tickets.length) ? (
            <div className="p-6 text-center text-xs text-tx-tertiary">
              No tickets opened yet. Flag any call from Call Logs or open a request on the right.
            </div>
          ) : (
            <div className="divide-y divide-portal-subtle">
              {supportData.tickets.map((t) => (
                <div key={t.id} className="p-4 flex items-start justify-between gap-3 text-xs">
                  <div className="min-w-0 space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-tx">{t.subject}</span>
                      <span className="px-1.5 py-0.5 rounded bg-portal-bg border border-portal-border-strong text-[10px] font-matter-semi-mono uppercase">
                        {t.priority}
                      </span>
                      {t.call_session_id && (
                        <span className="px-1.5 py-0.5 rounded bg-sr-indigo-50 text-sr-indigo-800 text-[10px] font-mono">
                          Call {t.call_session_id.slice(0, 8)}
                        </span>
                      )}
                    </div>
                    <p className="text-tx-secondary">{t.description}</p>
                    <p className="text-[11px] text-tx-tertiary">
                      {t.category.replace(/_/g, ' ')} · {formatSlotTime(t.created_at, timezone)}
                    </p>
                  </div>
                  <span
                    className={`shrink-0 px-2 py-0.5 rounded text-[10px] font-matter-semi-mono uppercase border ${
                      t.status === 'resolved'
                        ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                        : 'bg-amber-50 text-amber-800 border-amber-200'
                    }`}
                  >
                    {t.status.replace(/_/g, ' ')}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-xl border border-portal-border bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-portal-border bg-portal-surface flex items-center justify-between">
            <div>
              <h3 className="font-matter font-semibold text-sm text-tx">
                DPDP Privacy · Caller Data Export &amp; Erasure
              </h3>
              <p className="text-[11px] text-tx-secondary">
                Export or anonymize a prospect&apos;s phone number, leads, and call transcripts on request.
              </p>
            </div>
          </div>
          <div className="p-4 flex flex-wrap items-center gap-2 text-xs">
            <input
              type="tel"
              aria-label="Caller phone number for data requests"
              value={dpdpPhone}
              onChange={(e) => onDpdpPhoneChange(e.target.value)}
              placeholder="Caller phone e.g. +919876543210"
              className="flex-1 min-w-[200px] h-9 px-3 rounded-lg border border-portal-border-strong"
            />
            <button
              type="button"
              disabled={dpdpBusy || dpdpPhone.trim().length < 6}
              onClick={onDpdpExport}
              className="h-9 px-3 rounded-lg border border-portal-border-strong bg-white hover:bg-portal-surface font-medium text-tx cursor-pointer disabled:opacity-50"
            >
              Export Data JSON
            </button>
            <button
              type="button"
              disabled={dpdpBusy || dpdpPhone.trim().length < 6}
              onClick={onDpdpErase}
              className="h-9 px-3 rounded-lg border border-red-200 bg-red-50 hover:bg-red-100 font-medium text-red-700 cursor-pointer disabled:opacity-50"
            >
              Erase Caller PII
            </button>
          </div>
        </div>
      </div>

      <form
        onSubmit={onSubmitTicket}
        className="lg:col-span-5 rounded-xl border border-portal-border bg-white overflow-hidden h-fit"
      >
        <div className="px-4 py-3 border-b border-portal-border bg-portal-surface">
          <h2 className="font-matter font-semibold text-sm text-tx">Open Support Request</h2>
        </div>
        <div className="p-4 space-y-3 text-xs">
          {ticketCallId && (
            <div className="rounded-lg bg-sr-indigo-50 border border-sr-indigo-200 px-3 py-2 flex items-center justify-between text-sr-indigo-900">
              <span>
                Attached Call: <strong className="font-mono">{ticketCallId}</strong>
              </span>
              <button
                type="button"
                onClick={onDetachCallId}
                className="underline cursor-pointer text-[11px]"
              >
                Detach
              </button>
            </div>
          )}
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="client-support-panel-ticketCat" className="block font-medium text-tx mb-1">Category</label>
              <select
                id="client-support-panel-ticketCat"
                value={ticketCat}
                onChange={(e) => onTicketCatChange(e.target.value as SupportTicketItem['category'])}
                className="w-full h-9 px-3 rounded-lg border border-portal-border-strong bg-white"
              >
                <option value="voice_tuning">Voice / Pronunciation</option>
                <option value="calendar_sync">Google Calendar Sync</option>
                <option value="outage">Call Outage (P1)</option>
                <option value="billing">Billing &amp; GST</option>
                <option value="telephony">Phone Number / DID</option>
                <option value="other">Other</option>
              </select>
            </div>
            <div>
              <label htmlFor="client-support-panel-ticketPriority" className="block font-medium text-tx mb-1">Priority</label>
              <select
                id="client-support-panel-ticketPriority"
                value={ticketPriority}
                onChange={(e) => onTicketPriorityChange(e.target.value as SupportTicketItem['priority'])}
                className="w-full h-9 px-3 rounded-lg border border-portal-border-strong bg-white"
              >
                <option value="p2">P2 · Standard</option>
                <option value="p1">P1 · Urgent Outage</option>
                <option value="p3">P3 · General Question</option>
              </select>
            </div>
          </div>
          <div>
            <label htmlFor="client-support-panel-ticketSubject" className="block font-medium text-tx mb-1">Subject</label>
            <input
              type="text"
              required
              minLength={3}
              id="client-support-panel-ticketSubject"
              value={ticketSubject}
              onChange={(e) => onTicketSubjectChange(e.target.value)}
              placeholder="E.g. Pronounce Kokapet clearly in Telugu"
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong"
            />
          </div>
          <div>
            <label htmlFor="client-support-panel-ticketDesc" className="block font-medium text-tx mb-1">Details</label>
            <textarea
              required
              minLength={5}
              rows={4}
              id="client-support-panel-ticketDesc"
              value={ticketDesc}
              onChange={(e) => onTicketDescChange(e.target.value)}
              placeholder="Describe what happened or what FAQ wording to adjust..."
              className="w-full p-2.5 rounded-lg border border-portal-border-strong"
            />
          </div>
          <button
            type="submit"
            disabled={ticketSaving}
            className="w-full h-9 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white font-medium cursor-pointer"
          >
            {ticketSaving ? 'Submitting…' : 'Submit Support Ticket'}
          </button>
        </div>
      </form>
    </div>
  );
}
