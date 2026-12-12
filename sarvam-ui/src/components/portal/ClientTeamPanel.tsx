import React from 'react';
import { Link } from 'react-router-dom';
import { TeamMember } from '../../lib/api';

interface Props {
  clientId: string;
  members: TeamMember[];
  inviteEmail: string;
  onInviteEmailChange: (v: string) => void;
  inviteRole: TeamMember['role'];
  onInviteRoleChange: (v: TeamMember['role']) => void;
  lastInviteUrl: string | null;
  busy: boolean;
  onUpdateRole: (member: TeamMember, nextRole: string) => void;
  onRemoveMember: (member: TeamMember) => void;
  onCreateInvite: (e: React.FormEvent) => void;
}

export function ClientTeamPanel({
  clientId,
  members,
  inviteEmail,
  onInviteEmailChange,
  inviteRole,
  onInviteRoleChange,
  lastInviteUrl,
  busy,
  onUpdateRole,
  onRemoveMember,
  onCreateInvite,
}: Props) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      <div className="lg:col-span-7 rounded-xl border border-portal-border bg-white overflow-hidden">
        <div className="px-4 py-3 border-b border-portal-border bg-portal-surface flex items-center justify-between gap-2">
          <div>
            <h2 className="font-matter font-semibold text-sm text-tx">Workspace Team ({members.length})</h2>
            <p className="text-[11px] text-tx-tertiary">Role-scoped access for owners, managers, and coordinators.</p>
          </div>
          <Link
            to={`/onboarding?client_id=${encodeURIComponent(clientId)}`}
            className="h-8 px-3 rounded-lg border border-portal-border-strong bg-white hover:bg-portal-bg flex items-center text-xs font-medium text-tx"
          >
            Guided Setup Wizard →
          </Link>
        </div>
        {members.length === 0 ? (
          <div className="p-8 text-center text-xs text-tx-tertiary">
            No signed-up team members linked yet. Invite teammates on the right or sign up via /signup.
          </div>
        ) : (
          <div className="divide-y divide-portal-subtle">
            {members.map((m) => (
              <div key={m.id} className="px-4 py-3 flex items-center justify-between gap-3 text-xs">
                <div>
                  <p className="font-medium text-tx">{m.full_name}</p>
                  <p className="text-[11px] text-tx-tertiary">
                    {m.email}
                    {m.phone ? ` · ${m.phone}` : ''}
                  </p>
                </div>
                <div className="flex items-center gap-1.5">
                  <select
                    aria-label={`Role for ${m.full_name}`}
                    disabled={busy}
                    value={m.role}
                    onChange={(e) => onUpdateRole(m, e.target.value)}
                    className="h-7 px-2 rounded-md border border-portal-border-strong bg-white text-[11px] disabled:opacity-60"
                  >
                    <option value="client_owner">client_owner</option>
                    <option value="client_manager">client_manager</option>
                    <option value="rm_coordinator">rm_coordinator</option>
                    <option value="viewer">viewer</option>
                  </select>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onRemoveMember(m)}
                    className="px-2 py-1 rounded border border-red-200 text-red-700 hover:bg-red-50 disabled:opacity-60 text-[11px] cursor-pointer"
                  >
                    Remove
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      <form
        onSubmit={onCreateInvite}
        className="lg:col-span-5 rounded-xl border border-portal-border bg-white overflow-hidden h-fit"
      >
        <div className="px-4 py-3 border-b border-portal-border bg-portal-surface">
          <h2 className="font-matter font-semibold text-sm text-tx">Invite Team Member</h2>
        </div>
        <div className="p-4 space-y-3 text-xs">
          <div>
            <label htmlFor="client-team-panel-inviteEmail" className="block font-medium text-tx mb-1">Teammate Work Email</label>
            <input
              type="email"
              required
              id="client-team-panel-inviteEmail"
              value={inviteEmail}
              onChange={(e) => onInviteEmailChange(e.target.value)}
              placeholder="coordinator@company.in"
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong"
            />
          </div>
          <div>
            <label htmlFor="client-team-panel-inviteRole" className="block font-medium text-tx mb-1">Portal Role</label>
            <select
              id="client-team-panel-inviteRole"
              value={inviteRole}
              onChange={(e) => onInviteRoleChange(e.target.value as TeamMember['role'])}
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong bg-white"
            >
              <option value="rm_coordinator">RM / Coordinator (Visits &amp; Leads)</option>
              <option value="client_manager">Manager (Inventory &amp; Calendar)</option>
              <option value="client_owner">Owner (Full Access &amp; Invites)</option>
              <option value="viewer">Viewer (Read Only)</option>
            </select>
          </div>
          <button
            type="submit"
            disabled={busy}
            className="w-full h-9 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white font-medium cursor-pointer"
          >
            {busy ? 'Sending…' : 'Generate Invite Link'}
          </button>
          {lastInviteUrl && (
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 space-y-1">
              <p className="font-medium text-emerald-900">Share this invite link:</p>
              <p className="text-[11px] font-mono break-all text-emerald-800">{lastInviteUrl}</p>
            </div>
          )}
        </div>
      </form>
    </div>
  );
}
