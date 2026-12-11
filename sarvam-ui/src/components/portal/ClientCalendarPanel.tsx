import React from 'react';
import { ClientConfig, ClientSlotsResponse, safeHref } from '../../lib/api';

interface Props {
  client: ClientConfig;
  liveSlots: ClientSlotsResponse | null;
  oauthNotice: string | null;
  calId: string;
  onCalIdChange: (v: string) => void;
  calCredsFile: string;
  onCalCredsFileChange: (v: string) => void;
  calDuration: number;
  onCalDurationChange: (v: number) => void;
  calStartHour: number;
  onCalStartHourChange: (v: number) => void;
  calEndHour: number;
  onCalEndHourChange: (v: number) => void;
  calSaving: boolean;
  actionBusy: boolean;
  onGoogleSignIn: () => void;
  onDisconnectGoogle: () => void;
  onSyncNow: () => void;
  onSaveCalendarSync: (e: React.FormEvent) => void;
}

export function ClientCalendarPanel({
  client,
  liveSlots,
  oauthNotice,
  calId,
  onCalIdChange,
  calCredsFile,
  onCalCredsFileChange,
  calDuration,
  onCalDurationChange,
  calStartHour,
  onCalStartHourChange,
  calEndHour,
  onCalEndHourChange,
  calSaving,
  actionBusy,
  onGoogleSignIn,
  onDisconnectGoogle,
  onSyncNow,
  onSaveCalendarSync,
}: Props) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      <div className="lg:col-span-7 space-y-4">
        {/* Primary Google Account Card */}
        <div className="rounded-xl border border-portal-border bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-portal-border bg-portal-surface flex items-center justify-between gap-2">
            <div>
              <h2 className="font-matter font-semibold text-sm text-tx">
                Google Calendar Sync ({client.agency.name})
              </h2>
              <p className="text-[11px] text-tx-tertiary">
                Connect the client&apos;s Google account so phone bookings and open slots stay synced automatically.
              </p>
            </div>
            <span
              className={`shrink-0 whitespace-nowrap px-2 py-0.5 rounded-md text-[10.5px] font-matter-semi-mono uppercase border ${
                liveSlots?.google_sync.connected
                  ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                  : 'bg-amber-50 text-amber-800 border-amber-200'
              }`}
            >
              {liveSlots?.google_sync.connected ? 'Synced with Google' : 'Local Calendar'}
            </span>
          </div>

          <div className="p-5 space-y-4 text-xs">
            {liveSlots?.google_sync.connected ? (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <div className="flex items-center gap-3">
                  <span className="w-9 h-9 rounded-full bg-white border border-emerald-200 flex items-center justify-center shrink-0">
                    <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
                      <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z" />
                      <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z" />
                      <path fill="#FBBC05" d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z" />
                      <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z" />
                    </svg>
                  </span>
                  <div>
                    <p className="font-semibold text-tx">
                      {liveSlots.google_sync.connected_email || client.integrations.google_calendar_id}
                    </p>
                    <p className="text-[11px] text-emerald-800">
                      Two-way Google Calendar sync is active ({client.agency.timezone}).
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <a
                    href={safeHref('https://calendar.google.com')}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="h-9 px-3 rounded-lg border border-portal-border-strong bg-white hover:bg-portal-bg text-xs font-medium text-tx inline-flex items-center"
                  >
                    Open Google Calendar ↗
                  </a>
                  <button
                    type="button"
                    disabled={actionBusy}
                    onClick={onSyncNow}
                    className="h-9 px-3.5 rounded-lg border border-portal-border-strong bg-white hover:bg-portal-bg disabled:opacity-60 text-xs font-medium text-tx cursor-pointer"
                  >
                    Sync Now
                  </button>
                  <button
                    type="button"
                    disabled={actionBusy}
                    onClick={onDisconnectGoogle}
                    className="h-9 px-3.5 rounded-lg border border-red-200 bg-white hover:bg-red-50 disabled:opacity-60 text-xs font-medium text-red-700 cursor-pointer"
                  >
                    Disconnect
                  </button>
                </div>
              </div>
            ) : (
              <div className="rounded-xl border border-portal-border bg-portal-surface p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
                <div className="space-y-1">
                  <p className="font-semibold text-tx">Connect Google Account</p>
                  <p className="text-[11px] text-tx-secondary leading-relaxed">
                    Sign in once with your Google account to automatically read busy times and add confirmed visits to Google Calendar.
                  </p>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    disabled={actionBusy}
                    onClick={onGoogleSignIn}
                    className="inline-flex items-center gap-2.5 h-10 px-4 rounded-lg border border-portal-border-strong bg-white hover:bg-portal-surface disabled:opacity-60 shadow-xs text-xs font-semibold text-tx cursor-pointer transition-colors"
                  >
                    <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">
                      <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z" />
                      <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z" />
                      <path fill="#FBBC05" d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z" />
                      <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z" />
                    </svg>
                    <span>Sign in with Google</span>
                  </button>
                  <button
                    type="button"
                    disabled={actionBusy}
                    onClick={onSyncNow}
                    className="h-10 px-3 rounded-lg border border-portal-border-strong bg-white hover:bg-portal-bg disabled:opacity-60 text-xs font-medium text-tx-secondary cursor-pointer"
                  >
                    Sync
                  </button>
                </div>
              </div>
            )}

            {oauthNotice && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900 text-[11px] leading-relaxed">
                {oauthNotice}
              </div>
            )}
          </div>
        </div>

        {/* Operating Hours & Advanced Setup */}
        <form
          onSubmit={onSaveCalendarSync}
          className="rounded-xl border border-portal-border bg-white overflow-hidden"
        >
          <div className="px-4 py-3 border-b border-portal-border bg-portal-surface">
            <h3 className="font-matter font-semibold text-sm text-tx">Visit Hours &amp; Slot Duration</h3>
          </div>
          <div className="p-4 space-y-4 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label htmlFor="visit-duration-mins" className="block font-medium text-tx mb-1">
                  Slot Duration (mins)
                </label>
                <input
                  id="visit-duration-mins"
                  type="number"
                  min={15}
                  max={240}
                  step={15}
                  value={calDuration}
                  onChange={(e) => onCalDurationChange(Number(e.target.value))}
                  className="w-full h-9 px-3 rounded-lg border border-portal-border-strong text-xs tabular-nums"
                />
              </div>
              <div>
                <label htmlFor="window-start-hour" className="block font-medium text-tx mb-1">
                  Opening Hour (0–23)
                </label>
                <input
                  id="window-start-hour"
                  type="number"
                  min={0}
                  max={22}
                  value={calStartHour}
                  onChange={(e) => onCalStartHourChange(Number(e.target.value))}
                  className="w-full h-9 px-3 rounded-lg border border-portal-border-strong text-xs tabular-nums"
                />
              </div>
              <div>
                <label htmlFor="window-end-hour" className="block font-medium text-tx mb-1">
                  Closing Hour (1–24)
                </label>
                <input
                  id="window-end-hour"
                  type="number"
                  min={1}
                  max={24}
                  value={calEndHour}
                  onChange={(e) => onCalEndHourChange(Number(e.target.value))}
                  className="w-full h-9 px-3 rounded-lg border border-portal-border-strong text-xs tabular-nums"
                />
              </div>
            </div>

            <details className="rounded-lg border border-portal-subtle bg-portal-surface p-3">
              <summary className="cursor-pointer font-medium text-tx-secondary select-none">
                Advanced: Shared Calendar ID or Service Account Path
              </summary>
              <div className="mt-3 space-y-3">
                <div>
                  <label htmlFor="google-calendar-id" className="block font-medium text-tx mb-1">
                    Google Calendar ID
                  </label>
                  <input
                    id="google-calendar-id"
                    type="text"
                    required
                    value={calId}
                    onChange={(e) => onCalIdChange(e.target.value)}
                    placeholder="primary or team@clientdomain.com"
                    className="w-full h-9 px-3 rounded-lg border border-portal-border-strong bg-white text-xs"
                  />
                </div>
                <div>
                  <label htmlFor="google-creds-file" className="block font-medium text-tx mb-1">
                    Credentials JSON Path (Optional)
                  </label>
                  <input
                    id="google-creds-file"
                    type="text"
                    value={calCredsFile}
                    onChange={(e) => onCalCredsFileChange(e.target.value)}
                    placeholder="secrets/google_oauth/darion_demo_realty.json"
                    className="w-full h-9 px-3 rounded-lg border border-portal-border-strong bg-white text-xs"
                  />
                </div>
              </div>
            </details>

            <div className="pt-2 flex items-center justify-end gap-2 border-t border-portal-subtle">
              <button
                type="submit"
                disabled={calSaving}
                className="h-9 px-4 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white text-xs font-medium cursor-pointer"
              >
                {calSaving ? 'Saving…' : 'Save Schedule Settings'}
              </button>
            </div>
          </div>
        </form>
      </div>

      <div className="lg:col-span-5 rounded-xl border border-portal-border bg-white overflow-hidden h-fit">
        <div className="px-4 py-3 border-b border-portal-border bg-portal-surface">
          <h2 className="font-matter font-semibold text-sm text-tx">Calendar Sync Status</h2>
        </div>
        <div className="p-4 space-y-3 text-xs">
          <div className="rounded-lg bg-portal-surface border border-portal-border p-3 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-tx-tertiary">Sync Mode</span>
              <span className="font-matter-semi-mono text-tx">
                {liveSlots?.google_sync.mode === 'google_live' ? 'Google Two-Way Live' : 'Local Slot Schedule'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-tx-tertiary">Connected Account</span>
              <span className="text-tx truncate max-w-[200px]">
                {liveSlots?.google_sync.connected_email || client.integrations.google_calendar_id || 'primary'}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-tx-tertiary">Timezone</span>
              <span className="font-matter-semi-mono text-tx">{client.agency.timezone}</span>
            </div>
          </div>

          {liveSlots?.google_sync.error && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-900">
              <div className="font-medium mb-0.5">Calendar Notice</div>
              <p className="text-[11px] leading-relaxed">{liveSlots.google_sync.error}</p>
            </div>
          )}

          <div className="space-y-1.5 text-[11px] text-tx-secondary leading-relaxed">
            <p className="font-medium text-tx">What happens once signed in:</p>
            <p>
              1. Your receptionist checks your real Google Calendar before promising any appointment time on a call or on the public booking page.
            </p>
            <p>
              2. Rescheduling or cancelling a visit immediately updates or removes the event in Google Calendar.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
