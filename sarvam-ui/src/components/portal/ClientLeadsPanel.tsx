import { useState } from 'react';
import { Link } from 'react-router-dom';
import { formatInr, formatSlotTime, type LeadRecord, type QualificationStatus } from '../../lib/api';
import { WorkspaceFilters, WorkspaceOverview } from './WorkspaceOverview';

interface Props {
  clientId: string;
  timezone: string;
  leads: LeadRecord[];
  allLeads: LeadRecord[];
  loading: boolean;
  unavailable: boolean;
  busy: boolean;
  onStatusChange: (leadId: string, status: QualificationStatus) => void;
  onEditLead: (lead: LeadRecord) => void;
  onDeleteLead: (leadId: string) => void;
}

const qualification = {
  qualified: { label: 'Qualified', style: 'bg-emerald-50 text-emerald-950' },
  nurture: { label: 'Nurture', style: 'bg-amber-50 text-amber-950' },
  unqualified: { label: 'Unqualified', style: 'bg-portal-bg text-tx-secondary' },
} satisfies Record<QualificationStatus, { label: string; style: string }>;

const statuses = ['qualified', 'nurture', 'unqualified'] as const;
const filters = [{ id: 'all', label: 'All leads' }, ...statuses.map((id) => ({ id, label: qualification[id].label }))] as const;

function budgetLabel(min: number | null, max: number | null) {
  const money = (amount: number) => amount === 0 ? '₹0' : formatInr(amount);
  if (min !== null && max !== null) return min === max ? money(min) : `${money(min)} to ${money(max)}`;
  if (min !== null) return `From ${money(min)}`;
  if (max !== null) return `Up to ${money(max)}`;
  return 'Not shared';
}

function LeadCard({
  lead, timezone, busy, onStatusChange, onEditLead, onDeleteLead,
}: Pick<Props, 'timezone' | 'busy' | 'onStatusChange' | 'onEditLead' | 'onDeleteLead'> & { lead: LeadRecord }) {
  const name = lead.caller_name || lead.caller_phone || 'Unnamed lead';
  const status = qualification[lead.qualification_status];

  return (
    <li className="min-w-0 rounded-xl border border-portal-border bg-white p-4">
      <article aria-label={name}>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <h3 className="wrap-break-word text-base font-semibold">{name}</h3>
            {lead.caller_name && lead.caller_phone && <p className="mt-0.5 wrap-break-word text-sm text-tx-secondary">{lead.caller_phone}</p>}
          </div>
          {status && <span className={`rounded-md px-2 py-1 text-xs font-medium ${status.style}`}>{status.label}</span>}
        </div>

        <dl className="mt-3 grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-x-3 gap-y-2 rounded-lg bg-portal-surface p-3 text-sm">
          <div>
            <dt className="text-xs font-medium text-tx-secondary">Budget</dt>
            <dd className="mt-0.5 wrap-break-word font-medium tabular-nums">{budgetLabel(lead.budget_min_inr, lead.budget_max_inr)}</dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-tx-secondary">Timeline</dt>
            <dd className="mt-0.5 wrap-break-word font-medium">{lead.acquisition_timeline || 'Not shared'}</dd>
          </div>
          {(lead.preferred_locations.length > 0 || lead.asset_category) && (
            <div className="col-span-2">
              <dt className="text-xs font-medium text-tx-secondary">Interested in</dt>
              <dd className="mt-0.5 wrap-break-word">{[lead.preferred_locations.join(', '), lead.asset_category.replaceAll('_', ' ')].filter(Boolean).join(' · ')}</dd>
            </div>
          )}
        </dl>

        <details className="mt-2">
          <summary className="min-h-11 cursor-pointer content-center text-sm font-medium text-sr-indigo-900">
            Details and actions<span className="sr-only"> for {name}</span>
          </summary>
          <div className="space-y-3 border-t border-portal-border pt-3 text-sm">
            {lead.qualification_notes && <div><p className="font-semibold">Qualification notes</p><p className="mt-0.5 whitespace-pre-wrap wrap-break-word text-tx-secondary">{lead.qualification_notes}</p></div>}
            <dl className="space-y-1 wrap-break-word text-tx-secondary">
              {lead.created_at && <div><dt className="inline font-medium text-tx">Captured </dt><dd className="inline">{formatSlotTime(lead.created_at, timezone)}</dd></div>}
              {lead.whatsapp_brochure_status && <div><dt className="inline font-medium text-tx">WhatsApp brochure </dt><dd className="inline">{lead.whatsapp_brochure_status.replaceAll('_', ' ')}</dd></div>}
            </dl>
            <div className="flex flex-wrap gap-2">
              <select
                aria-label={`Status for ${name}`}
                value={lead.qualification_status}
                disabled={busy}
                onChange={(event) => onStatusChange(lead.id, event.target.value as QualificationStatus)}
                className="min-h-11 max-w-full rounded-lg border border-portal-border-strong bg-white px-2.5 text-sm text-tx disabled:opacity-60"
              >
                {statuses.map((value) => <option key={value} value={value}>{qualification[value].label}</option>)}
              </select>
              <button type="button" onClick={() => onEditLead(lead)}
                className="min-h-11 cursor-pointer rounded-lg border border-portal-border-strong px-3 text-sm font-medium hover:bg-portal-bg"
              >Edit lead</button>
              <button type="button" disabled={busy} onClick={() => onDeleteLead(lead.id)}
                className="min-h-11 cursor-pointer rounded-lg px-3 text-sm font-medium text-red-800 underline underline-offset-4 hover:bg-red-50 disabled:opacity-60"
              >Delete lead</button>
            </div>
          </div>
        </details>
      </article>
    </li>
  );
}

export function ClientLeadsPanel({
  clientId, timezone, leads, allLeads, loading, unavailable, busy, onStatusChange, onEditLead, onDeleteLead,
}: Props) {
  const [filter, setFilter] = useState<'all' | QualificationStatus>('all');
  const visibleLeads = leads.filter((lead) => filter === 'all' || lead.qualification_status === filter);
  const noData = unavailable || loading;
  const metric = (value: number) => noData ? null : value;

  return (
    <div className="min-w-0 space-y-5">
      <WorkspaceOverview
        id="leads-overview"
        title="Know who to follow up with"
        description="See which leads are qualified, who needs follow-up, and what each person is looking for."
        metrics={[
          { label: 'Captured', value: metric(allLeads.length) },
          { label: 'Qualified', value: metric(allLeads.filter((lead) => lead.qualification_status === 'qualified').length) },
          { label: 'Nurture', value: metric(allLeads.filter((lead) => lead.qualification_status === 'nurture').length) },
        ]}
        action={!noData && allLeads.length === 0 && (
          <Link className="inline-flex min-h-11 items-center rounded-lg bg-white px-4 text-sm font-semibold text-[#171942] hover:bg-indigo-100" to={`/client/${encodeURIComponent(clientId)}?section=calls`}>Open call log</Link>
        )}
      />
      <section className="min-w-0 rounded-xl border border-portal-border bg-white" aria-labelledby="lead-list-title">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-portal-border px-4 py-4">
          <div>
            <h2 id="lead-list-title" className="text-lg font-semibold">Lead list</h2>
            {!noData && <p className="mt-1 text-sm text-tx-secondary">{visibleLeads.length} {visibleLeads.length === 1 ? 'lead' : 'leads'}</p>}
          </div>
          {!noData && allLeads.length > 0 && <WorkspaceFilters label="Filter by lead status" options={filters} selected={filter} onChange={setFilter} />}
        </header>
        {visibleLeads.length > 0 ? (
          <ul className="grid min-w-0 items-start gap-3 bg-portal-surface/60 p-3 sm:p-4 xl:grid-cols-2">
            {visibleLeads.map((lead) => (
              <LeadCard key={lead.id} lead={lead} timezone={timezone} busy={busy} onStatusChange={onStatusChange} onEditLead={onEditLead} onDeleteLead={onDeleteLead} />
            ))}
          </ul>
        ) : (
          <div className="px-4 py-6 sm:p-6">
            <p className="font-semibold">{loading ? 'Loading leads…' : unavailable ? 'Leads unavailable' : allLeads.length ? 'No leads match your search or filter' : 'No leads captured yet'}</p>
            <p className="mt-1 text-sm leading-relaxed text-tx-secondary">
              {!loading && (unavailable ? 'Retry loading the workspace to see your leads.' : allLeads.length ? 'Change the status filter or clear your search.' : 'As your receptionist captures lead details, their budget, interests, and follow-up status will appear here.')}
            </p>
          </div>
        )}
      </section>
    </div>
  );
}
