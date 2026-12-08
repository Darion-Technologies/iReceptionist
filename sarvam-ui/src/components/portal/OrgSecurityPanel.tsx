import React, { useCallback, useEffect, useState } from 'react';
import {
  BranchItem,
  ClientInviteItem,
  DepartmentItem,
  operationsApi,
  SecurityAuditItem,
} from '../../lib/operationsApi';

interface Props {
  clientId: string;
  onNotify: (msg: string) => void;
}

export function OrgSecurityPanel({ clientId, onNotify }: Props) {
  const [branches, setBranches] = useState<BranchItem[]>([]);
  const [departments, setDepartments] = useState<DepartmentItem[]>([]);
  const [invites, setInvites] = useState<ClientInviteItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<SecurityAuditItem[]>([]);

  const [branchName, setBranchName] = useState('');
  const [branchCity, setBranchCity] = useState('');
  const [branchDid, setBranchDid] = useState('');

  const [deptName, setDeptName] = useState('');
  const [deptBranchId, setDeptBranchId] = useState('');
  const [deptPhone, setDeptPhone] = useState('');

  const loadOrgSecurity = useCallback(async () => {
    const [bRes, dRes, iRes, aRes] = await Promise.all([
      operationsApi.listBranches(clientId).catch(() => []),
      operationsApi.listDepartments(clientId).catch(() => []),
      operationsApi.listInvites(clientId).catch(() => []),
      operationsApi.listClientAuditLogs(clientId).catch(() => []),
    ]);
    setBranches(bRes);
    setDepartments(dRes);
    setInvites(iRes);
    setAuditLogs(aRes);
  }, [clientId]);

  useEffect(() => {
    loadOrgSecurity();
  }, [loadOrgSecurity]);

  const handleAddBranch = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await operationsApi.createBranch(clientId, {
        name: branchName,
        city: branchCity,
        telephony_did: branchDid,
      });
      setBranchName('');
      setBranchCity('');
      setBranchDid('');
      onNotify('Branch added.');
      await loadOrgSecurity();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to create branch.');
    }
  };

  const handleAddDepartment = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await operationsApi.createDepartment(clientId, {
        name: deptName,
        branch_id: deptBranchId || null,
        escalation_phone: deptPhone,
      });
      setDeptName('');
      setDeptPhone('');
      onNotify('Department added.');
      await loadOrgSecurity();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to create department.');
    }
  };

  const handleRevokeInvite = async (token: string) => {
    try {
      await operationsApi.revokeInvite(clientId, token);
      onNotify('Invite revoked.');
      await loadOrgSecurity();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to revoke invite.');
    }
  };

  const handleDeleteBranch = async (branchId: string) => {
    try {
      await operationsApi.deleteBranch(clientId, branchId);
      onNotify('Branch deleted.');
      await loadOrgSecurity();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to delete branch.');
    }
  };

  const handleDeleteDepartment = async (deptId: string) => {
    try {
      await operationsApi.deleteDepartment(clientId, deptId);
      onNotify('Department deleted.');
      await loadOrgSecurity();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to delete department.');
    }
  };

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        {/* Branches */}
        <div className="rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-4">
          <h3 className="font-matter font-semibold text-sm text-tx">Branches ({branches.length})</h3>
          <form onSubmit={handleAddBranch} className="grid grid-cols-3 gap-2 text-xs">
            <input
              type="text"
              required
              value={branchName}
              onChange={(e) => setBranchName(e.target.value)}
              placeholder="Branch name"
              className="h-8 px-2.5 rounded-lg border border-[#dcdfe9]"
            />
            <input
              type="text"
              value={branchCity}
              onChange={(e) => setBranchCity(e.target.value)}
              placeholder="City"
              className="h-8 px-2.5 rounded-lg border border-[#dcdfe9]"
            />
            <div className="flex gap-1.5">
              <input
                type="text"
                value={branchDid}
                onChange={(e) => setBranchDid(e.target.value)}
                placeholder="DID (optional)"
                className="w-full h-8 px-2.5 rounded-lg border border-[#dcdfe9]"
              />
              <button
                type="submit"
                className="h-8 px-3 rounded-lg bg-sr-indigo-600 text-white font-medium cursor-pointer shrink-0"
              >
                Add
              </button>
            </div>
          </form>
          <div className="space-y-2 text-xs">
            {branches.map((b) => (
              <div key={b.id} className="flex items-center justify-between py-1.5 border-b border-[#f2f3f8] gap-2">
                <span className="font-medium text-tx">{b.name}</span>
                <div className="flex items-center gap-2">
                  <span className="text-tx-secondary">{b.city} {b.telephony_did && `· ${b.telephony_did}`}</span>
                  <button
                    type="button"
                    onClick={() => handleDeleteBranch(b.id)}
                    className="px-2 py-0.5 rounded border border-red-200 text-red-700 hover:bg-red-50 text-[10px] cursor-pointer"
                  >
                    Delete
                  </button>
                </div>
              </div>
            ))}
            {branches.length === 0 && <p className="text-tx-secondary">No branches configured yet.</p>}
          </div>
        </div>

        {/* Departments */}
        <div className="rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-4">
          <h3 className="font-matter font-semibold text-sm text-tx">Departments ({departments.length})</h3>
          <form onSubmit={handleAddDepartment} className="grid grid-cols-3 gap-2 text-xs">
            <input
              type="text"
              required
              value={deptName}
              onChange={(e) => setDeptName(e.target.value)}
              placeholder="Department name"
              className="h-8 px-2.5 rounded-lg border border-[#dcdfe9]"
            />
            <select
              value={deptBranchId}
              onChange={(e) => setDeptBranchId(e.target.value)}
              className="h-8 px-2 rounded-lg border border-[#dcdfe9] bg-white"
            >
              <option value="">All branches</option>
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
            <div className="flex gap-1.5">
              <input
                type="text"
                value={deptPhone}
                onChange={(e) => setDeptPhone(e.target.value)}
                placeholder="Escalation +91..."
                className="w-full h-8 px-2.5 rounded-lg border border-[#dcdfe9]"
              />
              <button
                type="submit"
                className="h-8 px-3 rounded-lg bg-sr-indigo-600 text-white font-medium cursor-pointer shrink-0"
              >
                Add
              </button>
            </div>
          </form>
          <div className="space-y-2 text-xs">
            {departments.map((d) => (
              <div key={d.id} className="flex items-center justify-between py-1.5 border-b border-[#f2f3f8] gap-2">
                <span className="font-medium text-tx">{d.name}</span>
                <div className="flex items-center gap-2">
                  <span className="text-tx-secondary">{d.escalation_phone || 'Default RM'}</span>
                  <button
                    type="button"
                    onClick={() => handleDeleteDepartment(d.id)}
                    className="px-2 py-0.5 rounded border border-red-200 text-red-700 hover:bg-red-50 text-[10px] cursor-pointer"
                  >
                    Delete
                  </button>
                </div>
              </div>
            ))}
            {departments.length === 0 && <p className="text-tx-secondary">No departments configured yet.</p>}
          </div>
        </div>
      </div>

      {/* Pending Invites & Revocation */}
      <div className="rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-3">
        <h3 className="font-matter font-semibold text-sm text-tx">Team Invitations ({invites.length})</h3>
        {invites.length === 0 ? (
          <p className="text-xs text-tx-secondary">No team invites issued yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-[#e4e6ef] text-tx-tertiary font-matter-semi-mono text-[10px] uppercase">
                  <th className="py-2 pr-3">Email</th>
                  <th className="py-2 pr-3">Role</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {invites.map((inv) => (
                  <tr key={inv.token} className="border-b border-[#f2f3f8]">
                    <td className="py-2 pr-3 font-medium text-tx">{inv.email}</td>
                    <td className="py-2 pr-3 text-tx-secondary">{inv.role}</td>
                    <td className="py-2 pr-3">{inv.status}</td>
                    <td className="py-2 text-right">
                      {inv.status === 'pending' ? (
                        <button
                          type="button"
                          onClick={() => handleRevokeInvite(inv.token)}
                          className="px-2 py-1 rounded border border-rose-200 text-rose-700 text-[11px] cursor-pointer"
                        >
                          Revoke
                        </button>
                      ) : (
                        <span className="text-tx-tertiary">—</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Security Audit Log */}
      <div className="rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-3">
        <h3 className="font-matter font-semibold text-sm text-tx">Tenant Security Audit Trail ({auditLogs.length})</h3>
        {auditLogs.length === 0 ? (
          <p className="text-xs text-tx-secondary">No security events recorded for this workspace yet.</p>
        ) : (
          <div className="space-y-1.5 max-h-72 overflow-y-auto text-xs">
            {auditLogs.map((ev) => (
              <div
                key={ev.id}
                className="flex flex-wrap items-center justify-between gap-2 py-1.5 border-b border-[#f2f3f8]"
              >
                <div>
                  <span className="font-matter-semi-mono text-[11px] font-medium text-tx">{ev.event_type}</span>
                  <span className="text-tx-tertiary ml-2">{ev.ip_address}</span>
                </div>
                <span className="font-matter-semi-mono text-[10px] text-tx-tertiary">{ev.created_at}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
