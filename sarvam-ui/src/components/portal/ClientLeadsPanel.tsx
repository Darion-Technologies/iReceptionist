import { formatInr, LeadRecord, QualificationStatus } from '../../lib/api';

interface Props {
  leads: LeadRecord[];
  busy: boolean;
  onStatusChange: (leadId: string, status: QualificationStatus) => void;
  onEditLead: (lead: LeadRecord) => void;
  onDeleteLead: (leadId: string) => void;
}

export function ClientLeadsPanel({
  leads,
  busy,
  onStatusChange,
  onEditLead,
  onDeleteLead,
}: Props) {
  return (
    <div className="rounded-xl border border-portal-border bg-white overflow-hidden">
      <div className="px-4 py-3 border-b border-portal-border bg-portal-surface flex items-center justify-between">
        <h2 className="font-matter font-semibold text-sm text-tx">
          Qualified &amp; Captured Leads ({leads.length})
        </h2>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr className="border-b border-portal-border text-[10.5px] font-matter-semi-mono uppercase text-tx-tertiary bg-portal-surface">
              <th className="py-2.5 px-4">Prospect</th>
              <th className="py-2.5 px-3">Budget Band</th>
              <th className="py-2.5 px-3">Areas &amp; Category</th>
              <th className="py-2.5 px-3">Timeline</th>
              <th className="py-2.5 px-3">Qualification Notes</th>
              <th className="py-2.5 px-3">Status</th>
              <th className="py-2.5 px-4 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-portal-subtle">
            {leads.map((lead) => (
              <tr key={lead.id} className="hover:bg-portal-surface">
                <td className="py-3 px-4">
                  <div className="font-medium text-tx">{lead.caller_name || 'Unnamed Caller'}</div>
                  <div className="text-[11px] font-mono text-tx-tertiary">{lead.caller_phone}</div>
                </td>
                <td className="py-3 px-3 text-tx-secondary tabular-nums">
                  {formatInr(lead.budget_min_inr)} – {formatInr(lead.budget_max_inr)}
                </td>
                <td className="py-3 px-3 text-tx-secondary">
                  {lead.preferred_locations.join(', ') || lead.asset_category || '—'}
                </td>
                <td className="py-3 px-3 text-tx-tertiary">{lead.acquisition_timeline || '—'}</td>
                <td className="py-3 px-3 text-tx-tertiary max-w-xs">{lead.qualification_notes || '—'}</td>
                <td className="py-3 px-3">
                  <select
                    aria-label={`Status for ${lead.caller_name}`}
                    disabled={busy}
                    value={lead.qualification_status}
                    onChange={(e) => onStatusChange(lead.id, e.target.value as QualificationStatus)}
                    className="h-7 px-2 rounded-lg border border-portal-border-strong bg-white text-xs text-tx cursor-pointer disabled:opacity-60"
                  >
                    <option value="qualified">qualified</option>
                    <option value="nurture">nurture</option>
                    <option value="unqualified">unqualified</option>
                  </select>
                </td>
                <td className="py-3 px-4 text-right whitespace-nowrap space-x-1">
                  <button
                    type="button"
                    onClick={() => onEditLead(lead)}
                    className="px-2 py-1 rounded border border-portal-border-strong hover:bg-portal-bg text-[11px] text-tx cursor-pointer"
                  >
                    Edit
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onDeleteLead(lead.id)}
                    className="px-2 py-1 rounded border border-red-200 hover:bg-red-50 disabled:opacity-60 text-[11px] text-red-700 cursor-pointer"
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
            {leads.length === 0 && (
              <tr>
                <td colSpan={7} className="py-8 text-center text-xs text-tx-tertiary">
                  No captured leads match your filter yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
