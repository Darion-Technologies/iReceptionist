import { ScrollableTable } from '../ui/ScrollableTable';
import React, { useCallback, useEffect, useState } from 'react';
import {
  EvaluationRunItem,
  KnowledgeDocumentItem,
  operationsApi,
} from '../../lib/operationsApi';
import { ErrorBanner } from '../ui/StateViews';

interface Props {
  clientId: string;
  onNotify: (msg: string) => void;
}

export function KnowledgeEvalPanel({ clientId, onNotify }: Props) {
  const [docs, setDocs] = useState<KnowledgeDocumentItem[]>([]);
  const [evals, setEvals] = useState<EvaluationRunItem[]>([]);
  const [title, setTitle] = useState('');
  const [sourceType, setSourceType] = useState('policy');
  const [contentText, setContentText] = useState('');
  const [editingDocId, setEditingDocId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState('');
  const [editContent, setEditContent] = useState('');
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoadError(null);
    try {
      const [dRes, eRes] = await Promise.all([
        operationsApi.listKnowledgeDocs(clientId),
        operationsApi.listEvaluations(clientId),
      ]);
      setDocs(dRes);
      setEvals(eRes);
    } catch (err) {
      setLoadError(
        err instanceof Error ? err.message : 'Unable to load knowledge base and evaluations.'
      );
    }
  }, [clientId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleIngest = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await operationsApi.ingestKnowledgeDoc(clientId, {
        title,
        source_type: sourceType,
        source_ref: 'portal_upload',
        content_text: contentText,
      });
      setTitle('');
      setContentText('');
      const warn =
        res.contradictions_detected.length > 0
          ? ` (${res.contradictions_detected.length} price contradiction flagged!)`
          : '';
      onNotify(`Saved knowledge draft v${res.document.version}${warn}`);
      await loadAll();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to ingest knowledge document.');
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async (docId: string) => {
    setBusy(true);
    try {
      await operationsApi.approveKnowledgeDoc(clientId, docId);
      onNotify('Knowledge version approved and indexed for voice retrieval.');
      await loadAll();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Approval blocked.');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveDocEdit = async (docId: string) => {
    setBusy(true);
    try {
      await operationsApi.updateKnowledgeDoc(clientId, docId, {
        title: editTitle,
        content_text: editContent || undefined,
      });
      setEditingDocId(null);
      setEditTitle('');
      setEditContent('');
      onNotify('Knowledge draft updated (approval reset for safety review).');
      await loadAll();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to update document.');
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteDoc = async (docId: string) => {
    setBusy(true);
    try {
      await operationsApi.deleteKnowledgeDoc(clientId, docId);
      onNotify('Knowledge document deleted.');
      await loadAll();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Unable to delete document.');
    } finally {
      setBusy(false);
    }
  };

  const handleRunEval = async () => {
    setBusy(true);
    try {
      const run = await operationsApi.runEvaluation(clientId);
      onNotify(
        `Digital Twin Eval (${run.agent_version}): ${run.passed_scenarios}/${run.total_scenarios} passed.`
      );
      await loadAll();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : 'Digital Twin evaluation failed.');
    } finally {
      setBusy(false);
    }
  };

  const latestEval = evals[0] ?? null;

  return (
    <div className="space-y-6">
      {loadError && <ErrorBanner message={loadError} onRetry={loadAll} />}
      {/* Phase 10 Evidence-First Knowledge */}
      <div className="rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-4">
        <div>
          <h2 className="font-matter font-semibold text-base text-tx">
            Evidence-First Business Knowledge Base
          </h2>
          <p className="text-xs text-tx-secondary mt-0.5">
            Draft knowledge is sanitized against prompt-injection and only becomes queryable once approved.
          </p>
        </div>

        <form onSubmit={handleIngest} className="space-y-2.5 text-xs">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
            <input
              type="text"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Document title (e.g. Booking & Refund Policy)"
              className="md:col-span-2 h-8 px-2.5 rounded-lg border border-[#dcdfe9]"
            />
            <select
              aria-label="Knowledge source type"
              value={sourceType}
              onChange={(e) => setSourceType(e.target.value)}
              className="h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
            >
              <option value="policy">policy</option>
              <option value="price_list">price_list</option>
              <option value="faq">faq</option>
              <option value="catalogue">catalogue</option>
              <option value="document">document</option>
            </select>
          </div>
          <textarea
            required
            rows={3}
            value={contentText}
            onChange={(e) => setContentText(e.target.value)}
            placeholder="Paste approved facts, prices, or policies (treated strictly as untrusted data until reviewed)..."
            className="w-full p-2.5 rounded-lg border border-[#dcdfe9]"
          />
          <button
            type="submit"
            disabled={busy}
            className="h-8 px-3.5 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white font-medium cursor-pointer disabled:opacity-60"
          >
            Save Draft Version
          </button>
        </form>

        <ScrollableTable label="Evaluation results" className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b border-[#e4e6ef] text-tx-tertiary font-matter-semi-mono text-[10px] uppercase">
                <th scope="col" className="py-2 pr-3">Title</th>
                <th scope="col" className="py-2 pr-3">Type</th>
                <th scope="col" className="py-2 pr-3">Version</th>
                <th scope="col" className="py-2 pr-3">Status</th>
                <th scope="col" className="py-2 pr-3">Security Scan</th>
                <th scope="col" className="py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {docs.map((d) => (
                <tr key={d.id} className="border-b border-[#f2f3f8]">
                  <td className="py-2 pr-3 font-medium text-tx">{d.title}</td>
                  <td className="py-2 pr-3 text-tx-secondary">{d.source_type}</td>
                  <td className="py-2 pr-3 tabular-nums">v{d.version}</td>
                  <td className="py-2 pr-3">{d.status}</td>
                  <td className="py-2 pr-3 text-rose-700">
                    {d.injection_flags.length > 0 ? d.injection_flags.join(', ') : 'Clean'}
                  </td>
                  <td className="py-2 text-right space-x-1 whitespace-nowrap">
                    {d.status === 'draft' && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => handleApprove(d.id)}
                        className="px-2.5 py-1 rounded bg-emerald-700 hover:bg-emerald-800 text-white text-[11px] cursor-pointer"
                      >
                        Approve
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        setEditingDocId(editingDocId === d.id ? null : d.id);
                        setEditTitle(d.title);
                        setEditContent('');
                      }}
                      className="px-2 py-1 rounded border border-[#dcdfe9] text-tx text-[11px] cursor-pointer"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleDeleteDoc(d.id)}
                      className="px-2 py-1 rounded border border-red-200 text-red-700 hover:bg-red-50 text-[11px] cursor-pointer"
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
              {editingDocId && (
                <tr className="bg-[#fafbfe]">
                  <td colSpan={6} className="p-3">
                    <div className="space-y-2">
                      <input
                        type="text"
                        value={editTitle}
                        onChange={(e) => setEditTitle(e.target.value)}
                        placeholder="Updated document title"
                        className="w-full h-8 px-2.5 rounded-lg border border-[#dcdfe9] bg-white"
                      />
                      <textarea
                        rows={2}
                        value={editContent}
                        onChange={(e) => setEditContent(e.target.value)}
                        placeholder="Optional updated content text (min 10 chars to replace body)"
                        className="w-full p-2 rounded-lg border border-[#dcdfe9] bg-white"
                      />
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={() => handleSaveDocEdit(editingDocId)}
                          className="h-7 px-3 rounded bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white text-[11px] cursor-pointer"
                        >
                          Save Changes
                        </button>
                        <button
                          type="button"
                          onClick={() => setEditingDocId(null)}
                          className="h-7 px-3 rounded border border-[#dcdfe9] bg-white text-[11px] cursor-pointer"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  </td>
                </tr>
              )}
              {docs.length === 0 && (
                <tr>
                  <td colSpan={6} className="py-3 text-tx-secondary">
                    No knowledge documents uploaded yet.
                  </td>
                </tr>
              )}
            </tbody>
        </ScrollableTable>
      </div>

      {/* Phase 22 Digital Twin Evaluation */}
      <div className="rounded-xl border border-[#e4e6ef] bg-white p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-matter font-semibold text-base text-tx">
              Business Digital Twin &amp; Pre-Deploy AI Evaluation
            </h2>
            <p className="text-xs text-tx-secondary mt-0.5">
              Synthetic evaluation suite validating grounding, lead guardrails, booking locks, DID isolation &amp; injection defense.
            </p>
          </div>
          <button
            type="button"
            disabled={busy}
            onClick={handleRunEval}
            className="h-8 px-3.5 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white text-xs font-medium cursor-pointer disabled:opacity-60"
          >
            Run Synthetic Twin Eval
          </button>
        </div>

        {latestEval ? (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-3 text-xs">
              <span className="font-matter-semi-mono px-2.5 py-1 rounded bg-[#f4f5f9]">
                Version: {latestEval.agent_version}
              </span>
              <span className="font-semibold text-tx">
                {latestEval.passed_scenarios}/{latestEval.total_scenarios} Scenarios Passed
              </span>
              <span
                className={`px-2.5 py-1 rounded font-medium ${
                  latestEval.deployment_allowed
                    ? 'bg-emerald-50 text-emerald-800 border border-emerald-200'
                    : 'bg-rose-50 text-rose-800 border border-rose-200'
                }`}
              >
                {latestEval.deployment_allowed ? 'Deployment Gate: PASS' : 'Deployment Gate: BLOCKED'}
              </span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-xs">
              {latestEval.scenarios.map((s) => (
                <div
                  key={s.name}
                  className="rounded-lg border border-[#e4e6ef] bg-[#fafbfe] p-3 space-y-1"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-tx">{s.name}</span>
                    <span className={s.passed ? 'text-emerald-700 font-semibold' : 'text-rose-700 font-semibold'}>
                      {s.passed ? 'PASS' : 'FAIL'}
                    </span>
                  </div>
                  <p className="text-tx-secondary">{s.detail}</p>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <p className="text-xs text-tx-secondary">No evaluation runs recorded yet.</p>
        )}
      </div>
    </div>
  );
}
