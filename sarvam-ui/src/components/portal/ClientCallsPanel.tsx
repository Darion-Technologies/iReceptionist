import { CallSessionRecord, formatSlotTime, TranscriptEntry } from '../../lib/api';

interface Props {
  calls: CallSessionRecord[];
  selectedCallId: string | null;
  transcriptEntries: TranscriptEntry[];
  busy: boolean;
  onSelectCall: (callId: string) => void;
  onReportIssue: (callId: string) => void;
  onDeleteCall: (callId: string) => void;
}

export function ClientCallsPanel({
  calls,
  selectedCallId,
  transcriptEntries,
  busy,
  onSelectCall,
  onReportIssue,
  onDeleteCall,
}: Props) {
  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
      <div className="lg:col-span-5 rounded-xl border border-portal-border bg-white overflow-hidden">
        <div className="px-4 py-3 border-b border-portal-border bg-portal-surface">
          <h2 className="font-matter font-semibold text-sm text-tx">Call Sessions ({calls.length})</h2>
        </div>
        <div className="divide-y divide-portal-subtle max-h-[540px] overflow-y-auto">
          {calls.map((call) => {
            const selected = call.id === selectedCallId;
            return (
              <button
                key={call.id}
                type="button"
                onClick={() => onSelectCall(call.id)}
                className={`w-full text-left px-4 py-3 flex items-center justify-between gap-2 transition-colors cursor-pointer ${
                  selected ? 'bg-sr-indigo-50/60 border-l-2 border-l-sr-indigo-700' : 'hover:bg-portal-surface'
                }`}
              >
                <div className="min-w-0">
                  <p className="font-medium text-xs text-tx truncate">
                    {call.caller_number || 'WebRTC Browser'}
                  </p>
                  <p className="font-mono text-[11px] text-tx-tertiary truncate">{call.room_name}</p>
                  <p className="text-[11px] text-tx-tertiary mt-0.5">{formatSlotTime(call.started_at)}</p>
                </div>
                <span className="shrink-0 font-matter-semi-mono text-[10px] uppercase px-2 py-0.5 rounded bg-portal-subtle text-tx-secondary">
                  {call.telephony_provider}
                </span>
              </button>
            );
          })}
          {calls.length === 0 && (
            <p className="p-6 text-xs text-tx-tertiary text-center">No call sessions recorded yet.</p>
          )}
        </div>
      </div>

      <div className="lg:col-span-7 rounded-xl border border-portal-border bg-white overflow-hidden">
        <div className="px-4 py-3 border-b border-portal-border bg-portal-surface flex items-center justify-between gap-2">
          <h2 className="font-matter font-semibold text-sm text-tx">Transcript Inspector</h2>
          <div className="flex items-center gap-2">
            <span className="font-mono text-[11px] text-tx-tertiary">{selectedCallId ?? 'Select a call'}</span>
            {selectedCallId && (
              <>
                <button
                  type="button"
                  onClick={() => onReportIssue(selectedCallId)}
                  className="px-2.5 py-1 rounded-md border border-portal-border-strong bg-white hover:bg-portal-bg text-[11px] font-medium text-tx cursor-pointer"
                >
                  ⚑ Report Issue
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => onDeleteCall(selectedCallId)}
                  className="px-2.5 py-1 rounded-md border border-red-200 bg-white hover:bg-red-50 disabled:opacity-60 text-[11px] font-medium text-red-700 cursor-pointer"
                >
                  Delete Call
                </button>
              </>
            )}
          </div>
        </div>
        <div className="p-4 space-y-2.5 max-h-[540px] overflow-y-auto">
          {transcriptEntries.length === 0 ? (
            <p className="text-xs text-tx-tertiary py-12 text-center">
              Select a call session on the left to inspect its dialogue turns.
            </p>
          ) : (
            transcriptEntries.map((entry) => (
              <div
                key={entry.id}
                className={`p-3 rounded-xl border text-xs leading-relaxed ${
                  entry.speaker === 'agent'
                    ? 'bg-[#f4f7fc] border-[#dce6f7] text-tx mr-8'
                    : 'bg-[#fdf5ef] border-[#f5dfd0] text-tx ml-8'
                }`}
              >
                <p className="font-matter-semi-mono text-[10px] uppercase text-tx-tertiary mb-1">
                  {entry.speaker} · {formatSlotTime(entry.created_at)}
                </p>
                <p>{entry.content}</p>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
