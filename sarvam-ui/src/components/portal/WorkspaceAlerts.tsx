import { useId, useRef } from 'react';
import type { ClientUsageSummary } from '../../lib/api';

export interface WorkspaceAlert {
  title: string;
  detail: string;
  action: string;
  section: 'usage' | 'calendar' | 'support';
  urgent?: boolean;
}

export function usageAlert(summary: ClientUsageSummary): WorkspaceAlert | null {
  const { usage, subscription } = summary;
  if (usage.quota_alert === 'ok') return null;
  const plan = { section: 'usage', action: 'Review plan' } as const;
  const voice = `${usage.voice_minutes_used} of ${subscription.included_voice_minutes} voice minutes`;
  const messages = `${usage.notifications_used} of ${subscription.included_notifications} messages`;
  if (usage.quota_alert === 'failover_cap_reached') {
    const inactive = ['paused', 'cancelled'].includes(subscription.status);
    return {
      ...plan,
      urgent: true,
      title: inactive ? `Plan ${subscription.status}` : 'Monthly voice limit reached',
      detail: `${voice} used. New calls go to your backup number.`,
    };
  }
  if (usage.quota_alert === 'overage_active') {
    const exceeded = [
      usage.voice_minutes_used > subscription.included_voice_minutes && voice,
      usage.notifications_used > subscription.included_notifications && messages,
    ].filter(Boolean).join(' and ');
    return { ...plan, title: 'Monthly allowance exceeded', detail: `${exceeded} used. Extra charges so far ₹${usage.overage_inr.toFixed(2)}.` };
  }
  const limits = [
    usage.minutes_pct >= 80 && `${voice} (${usage.minutes_pct}%)`,
    usage.notifications_pct >= 80 && `${messages} (${usage.notifications_pct}%)`,
  ].filter(Boolean);
  return { ...plan, title: 'Monthly usage approaching limit', detail: `${limits.join(' and ')} used.` };
}

export const calendarAlert: WorkspaceAlert = {
  title: 'Google Calendar unavailable',
  detail: 'Available times reflect workspace bookings only. Check Google Calendar before confirming a booking.',
  action: 'Check calendar',
  section: 'calendar',
};

export function AlertBanner({ alert, onSelect }: { alert: WorkspaceAlert; onSelect?: () => void }) {
  return (
    <div role="status" className={`flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-portal-border border-l-4 bg-white px-4 py-3 text-sm ${alert.urgent ? 'border-l-red-600' : 'border-l-amber-500'}`}>
      <div className="min-w-0 flex-1 basis-56">
        <p className="font-semibold">{alert.title}</p>
        <p className="mt-1 leading-relaxed text-tx-secondary">{alert.detail}</p>
      </div>
      {onSelect && <button type="button" onClick={onSelect} className="action-link action-link-secondary">{alert.action}</button>}
    </div>
  );
}

export function WorkspaceNotifications({ alerts, onSelect }: {
  alerts: WorkspaceAlert[];
  onSelect: (section: WorkspaceAlert['section']) => void;
}) {
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  return (
    <>
      <button type="button" popoverTarget={id} aria-label={`Notifications (${alerts.length})`}
        className="relative grid size-11 place-items-center rounded-lg hover:bg-sf-secondary">
        <svg aria-hidden="true" width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
          <path d="M18 9a6 6 0 0 0-12 0c0 6-3 6-3 8h18c0-2-3-2-3-8M10 20a2.3 2.3 0 0 0 4 0" />
        </svg>
        {alerts.length > 0 && <span className="absolute top-0 right-0 grid size-4 place-items-center rounded-full bg-tx text-xs text-white">{alerts.length}</span>}
      </button>
      <div id={id} ref={panel} popover="auto" aria-label="Notifications"
        className="fixed inset-auto top-15 right-3 m-0 max-h-[75dvh] w-[min(22rem,92vw)] overflow-y-auto rounded-xl border border-portal-border bg-white text-sm text-tx shadow-lg">
        <h2 className="border-b border-portal-border px-4 py-3 font-semibold">Notifications</h2>
        {alerts.length === 0 && <p className="p-4 text-tx-secondary">No current notifications.</p>}
        {alerts.map((alert) => (
          <button key={alert.section} type="button" className="block w-full border-b border-portal-border p-4 text-left last:border-0 hover:bg-sf-secondary"
            onClick={() => {
              panel.current?.hidePopover();
              onSelect(alert.section);
            }}>
            <span className="block font-semibold">{alert.title}</span>
            <span className="mt-1 block text-tx-secondary">{alert.detail}</span>
            <span className="mt-2 block font-medium text-sr-indigo-700">{alert.action}</span>
          </button>
        ))}
      </div>
    </>
  );
}
