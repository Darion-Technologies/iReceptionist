import { CallAudio } from './CallAudio';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { formatSlotTime, type CallSessionRecord, type TranscriptEntry } from '../../lib/api';
import { ErrorBanner } from '../ui/StateViews';
import { WorkspaceFilters, WorkspaceOverview } from './WorkspaceOverview';

interface Props {
  clientId: string;
  timezone: string;
  calls: CallSessionRecord[];
  allCalls: CallSessionRecord[];
  loading: boolean;
  unavailable: boolean;
  selectedCallId: string | null;
  transcriptEntries: TranscriptEntry[];
  transcriptStatus: 'idle' | 'loading' | 'ready' | 'error';
  busy: boolean;
  onSelectCall: (callId: string) => void;
  onRetryTranscript: () => void;
  onReportIssue: (callId: string) => void;
  onDeleteCall: (callId: string) => void;
}

const filters = [
  { id: 'all', label: 'All calls' },
  { id: 'completed', label: 'Completed' },
  { id: 'active', label: 'In progress' },
  { id: 'issue', label: 'Failed or missed' },
] as const;

function callCategory(status: string) {
  if (['failed', 'missed', 'error'].includes(status)) return 'issue';
  return status;
}

function statusLabel(status: string) {
  if (status === 'active') return 'In progress';
  if (status === 'unverified') return 'Status unverified';
  return status ? status.replaceAll('_', ' ').replace(/^./, (letter) => letter.toUpperCase()) : 'Status unavailable';
}

function callerLabel(call: CallSessionRecord) {
  if (call.caller_number) return call.caller_number;
  return ['browser', 'webrtc', 'web'].includes(call.telephony_provider.toLowerCase()) ? 'Browser caller' : 'Unknown caller';
}

function durationLabel(call: CallSessionRecord) {
  if (!call.ended_at) return '';
  const duration = (Date.parse(call.ended_at) - Date.parse(call.started_at)) / 1000;
  if (!Number.isFinite(duration) || duration < 0) return '';
  const seconds = Math.floor(duration);
  const minutes = Math.floor(seconds / 60);
  return minutes ? `${minutes}m ${seconds % 60}s` : `${seconds}s`;
}

const actionClass = 'inline-flex min-h-11 cursor-pointer items-center rounded-lg border border-portal-border-strong px-3 text-sm font-medium text-tx hover:bg-portal-bg disabled:opacity-60';

export function ClientCallsPanel({
  clientId, timezone, calls, allCalls, loading, unavailable, selectedCallId, transcriptEntries,
  transcriptStatus, busy, onSelectCall, onRetryTranscript, onReportIssue, onDeleteCall,
}: Props) {
  const [filter, setFilter] = useState<(typeof filters)[number]['id']>('all');
  const player = useRef<HTMLAudioElement>(null);
  const [audio,setAudio] = useState<{id:string; time:number; start:number} | null>(null);
  const reader = useRef<HTMLHeadingElement>(null);
  const selected = allCalls.find((call) => call.id === selectedCallId);
  const live = selected?.status === 'active';
  const discovery = selected?.caller_number === 'ERASED' ? undefined : selected?.metadata?.discovery;
  const summary = selected?.caller_number !== 'ERASED' && !live ? selected?.metadata?.call_summary : null;
  const timeline = useRef<HTMLOListElement>(null);
  const followLatest = useRef(true);
  const [actionsOnly, setActionsOnly] = useState(false);
  const actions = transcriptEntries.filter((entry) => entry.speaker === 'tool');
  const entries = actionsOnly ? actions : transcriptEntries;
  const visibleCalls = calls
    .filter((call) => filter === 'all' || callCategory(call.status) === filter)
    .sort((a, b) => Number(b.status === 'active') - Number(a.status === 'active'));

  useEffect(() => {
    setAudio(null);
    followLatest.current = true;
    setActionsOnly(false);
  }, [selectedCallId]);

  useEffect(() => {
    if (live && timeline.current && followLatest.current) timeline.current.scrollTop = timeline.current.scrollHeight;
  }, [live, entries.length, selectedCallId, actionsOnly]);
  const noData = unavailable || loading;
  const metric = (value: number) => noData ? null : value;

  return (
    <div className="min-w-0 space-y-5">
      <WorkspaceOverview
        id="calls-overview"
        title="Calls and conversations"
        description="Follow live conversations and agent actions, then review the call summary."
        metrics={[
          { label: 'In progress', value: metric(allCalls.filter((call) => call.status === 'active').length) },
          { label: 'Completed', value: metric(allCalls.filter((call) => call.status === 'completed').length) },
          { label: 'Failed or missed', value: metric(allCalls.filter((call) => callCategory(call.status) === 'issue').length) },
        ]}
        action={!noData && allCalls.length === 0 && (
          <Link className="inline-flex min-h-11 items-center rounded-lg bg-white px-4 text-sm font-semibold text-[#171942] hover:bg-indigo-100" to={`/demo/${encodeURIComponent(clientId)}`}>Open voice demo</Link>
        )}
      />

      <div className="grid min-w-0 items-start gap-4 xl:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)]">
        <section className="min-w-0 rounded-xl border border-portal-border bg-white" aria-labelledby="call-log-title">
          <header className="space-y-3 border-b border-portal-border px-4 py-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="call-log-title" className="text-lg font-semibold">Call log</h2>
              {!noData && <p className="text-sm text-tx-secondary">{visibleCalls.length} {visibleCalls.length === 1 ? 'call' : 'calls'}</p>}
            </div>
            {!noData && allCalls.length > 0 && <WorkspaceFilters label="Filter by call outcome" options={filters} selected={filter} onChange={setFilter} />}
          </header>
          {visibleCalls.length > 0 ? (
            <ul className="space-y-2 p-3 xl:max-h-[36rem] xl:overflow-y-auto" aria-label="Recorded calls">
              {visibleCalls.map((call) => (
                <li key={call.id}>
                  <button
                    type="button"
                    aria-pressed={call.id === selectedCallId}
                    onClick={() => {
                      onSelectCall(call.id);
                      if (window.matchMedia('(max-width: 1279px)').matches) reader.current?.focus();
                    }}
                    className={`min-h-16 w-full cursor-pointer rounded-xl border px-3 py-2.5 text-left ${call.id === selectedCallId ? 'border-sr-indigo-400 bg-sr-indigo-50' : 'border-portal-border hover:border-sr-indigo-400 hover:bg-portal-surface'}`}
                  >
                    <span className="flex flex-wrap items-start justify-between gap-2">
                      <span className="min-w-0 wrap-break-word font-semibold">{callerLabel(call)}</span>
                      <span className={`rounded-md px-2 py-1 text-xs font-medium ${callCategory(call.status) === 'issue' ? 'bg-amber-50 text-amber-950' : call.status === 'completed' ? 'bg-emerald-50 text-emerald-900' : 'bg-portal-bg text-tx-secondary'}`}>{statusLabel(call.status)}</span>
                    </span>
                    <span className="mt-1 block text-sm tabular-nums text-tx-secondary">
                      {formatSlotTime(call.started_at, timezone)}{durationLabel(call) ? ` · ${durationLabel(call)}` : ''}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <div className="px-4 py-6">
              <p className="font-semibold">{loading ? 'Loading calls…' : unavailable ? 'Call log unavailable' : allCalls.length ? 'No calls match your search or filter' : 'No calls recorded yet'}</p>
              <p className="mt-1 text-sm text-tx-secondary">
                {!loading && (unavailable ? 'Retry loading the workspace to see your calls.' : allCalls.length ? 'Change the outcome filter or clear your search.' : 'Calls recorded for this workspace will appear here.')}
              </p>
            </div>
          )}
        </section>

        <section className="min-w-0 rounded-xl border border-portal-border bg-white" aria-labelledby="call-transcript-title">
          <header className="border-b border-portal-border px-4 py-4">
            <h2 id="call-transcript-title" ref={reader} tabIndex={-1} className="scroll-mt-20 text-lg font-semibold">{live ? 'Live conversation' : 'Transcript'}</h2>
            {live && <p className="mt-1 text-sm text-tx-secondary">Updates every two seconds as turns are saved.</p>}
            {selected && <p className="mt-1 wrap-break-word text-sm text-tx-secondary">{callerLabel(selected)} · {formatSlotTime(selected.started_at, timezone)}</p>}
          </header>
          <div className="space-y-4 p-4">
            {selected?.metadata?.recording_error && (
              <p role="alert" className="mt-2 text-sm text-amber-900">This recording could not be saved.</p>
            )}
            {selected && !live && selected.caller_number !== 'ERASED' && (
              <CallAudio key={selected.id} id={selected.id} player={player} onTime={time => setAudio(prev =>
                time === null ? null : {id:selected.id, time, start: prev?.id === selected.id ? prev.start : time})} />
            )}
            {discovery && (
              <details className="rounded-lg border border-portal-border bg-portal-surface p-3 text-sm">
                <summary className="cursor-pointer font-medium">
                  Caller needs · {({'te-IN': 'Telugu', 'hi-IN': 'Hindi', 'en-IN': 'English'} as Record<string, string>)[discovery.language] || discovery.language}
                  {!discovery.incomplete && discovery.score !== undefined && ` · ${discovery.band} ${discovery.score}/100`}
                  <span className="ml-2 font-normal text-tx-secondary">{discovery.missing.length} open</span>
                </summary>
                <dl className="mt-3 grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-2 wrap-anywhere">
                  {Object.entries(discovery.details).map(([field, detail]) => (
                    <div key={field} className="contents">
                      <dt className="capitalize text-tx-secondary">{field.replaceAll('_', ' ')}</dt>
                      <dd>{detail.value.replaceAll('_', ' ')} {detail.status !== 'confirmed' && `(${detail.status})`}</dd>
                    </div>
                  ))}
                </dl>
                {discovery.missing.length > 0 && (
                  <p className="mt-3 border-t border-portal-border pt-2 text-tx-secondary wrap-anywhere">
                    Open questions · {discovery.missing.join(', ').replaceAll('_', ' ')}
                  </p>
                )}
                {discovery.incomplete ? <p className="mt-2">Some details may be missing. Check the transcript.</p> :
                  discovery.score === undefined && ('purchase_intent' in discovery.details || discovery.missing.includes('purchase_intent')) &&
                    <p className="mt-2">Lead not yet scored</p>}
              </details>
            )}
            {summary && (
              <section aria-label="Call summary" className="rounded-lg border border-portal-border bg-portal-surface p-4">
                <h3 className="font-semibold">{selected?.metadata?.summary_source === 'ai' ? 'AI call summary' : 'Call highlights'}</h3>
                <p className="mt-2 whitespace-pre-line wrap-anywhere text-sm leading-relaxed">{summary}</p>
              </section>
            )}
            {selectedCallId && (
              <div className="flex flex-wrap gap-2 text-sm">
                <button type="button" aria-pressed={!actionsOnly} className={`${actionClass} aria-pressed:bg-sf-tertiary aria-pressed:font-semibold`} onClick={() => setActionsOnly(false)}>Conversation</button>
                <button type="button" aria-pressed={actionsOnly} className={`${actionClass} aria-pressed:bg-sf-tertiary aria-pressed:font-semibold`} onClick={() => setActionsOnly(true)}>Agent actions ({actions.length})</button>
              </div>
            )}
            {!selectedCallId ? (
              <p className="text-sm text-tx-secondary">{allCalls.length ? 'Select a call from the log to read its conversation.' : 'Recorded conversations will appear here after you select a call.'}</p>
            ) : transcriptStatus === 'loading' ? (
              <p role="status" className="text-sm text-tx-secondary">Loading transcript…</p>
            ) : transcriptStatus === 'error' ? (
              <ErrorBanner message="We couldn’t load this transcript." onRetry={onRetryTranscript} />
            ) : entries.length === 0 ? (
              <p role="status" className="text-sm text-tx-secondary">{actionsOnly ? 'No agent actions recorded.' : live ? 'Waiting for the first turn…' : 'No transcript has been saved for this call.'}</p>
            ) : (
              <ol
                ref={timeline}
                aria-live={live ? 'polite' : 'off'}
                onScroll={(event) => {
                  const list = event.currentTarget;
                  followLatest.current = list.scrollHeight - list.scrollTop - list.clientHeight < 48;
                }}
                className="max-h-[60dvh] space-y-3 overflow-y-auto"
                aria-label={actionsOnly ? 'Agent actions' : 'Conversation'}
              >
                {entries.map((entry, index) => {
                  const seconds = Date.parse(entry.created_at) / 1000;
                  const playing = audio && audio.id === selectedCallId && audio.time >= seconds && (!entries[index+1] || audio.time < Date.parse(entries[index+1].created_at)/1000);
                  const speaker = entry.speaker === 'tool' ? 'Agent action' : entry.speaker === 'agent' || entry.speaker === 'assistant' ? 'Receptionist' : ['user', 'caller'].includes(entry.speaker) ? 'Caller' : entry.speaker ? statusLabel(entry.speaker) : 'Call event';
                  return (
                    <li aria-current={playing ? "true" : undefined} key={entry.id ?? `${entry.created_at}-${index}`} className={`aria-[current=true]:ring-2 aria-[current=true]:ring-inset aria-[current=true]:ring-sr-indigo-400 rounded-xl border px-3.5 py-3 ${entry.speaker === 'tool' ? 'border-portal-border border-l-4 border-l-sr-indigo-700 bg-white' : speaker === 'Receptionist' ? 'border-sr-indigo-200 bg-sr-indigo-50' : 'border-portal-border bg-portal-surface'}`}>
                      <p className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-xs text-tx-secondary">
                        <strong className="text-sm text-tx">{speaker}</strong>
                        {audio && audio.id === selectedCallId && <button className="underline" onClick={() => {
                          if(player.current) { player.current.currentTime = Math.max(0, seconds - audio.start - 1); void player.current.play(); }
                        }}>Play from here</button>}
                        <time dateTime={entry.created_at}>{formatSlotTime(entry.created_at, timezone)}</time>
                      </p>
                      <p className="mt-1 whitespace-pre-wrap wrap-break-word text-sm leading-relaxed">{entry.content}</p>
                    </li>
                  );
                })}
              </ol>
            )}
            {selectedCallId && (
              <details className="rounded-lg border border-portal-border px-3">
                <summary className="min-h-11 cursor-pointer content-center text-sm font-semibold text-sr-indigo-900">Call details and actions</summary>
                <div className="space-y-3 border-t border-portal-border py-3">
                  <dl className="space-y-1 wrap-break-word text-sm text-tx-secondary">
                    {selected?.telephony_provider && <div><dt className="inline font-medium text-tx">Provider </dt><dd className="inline">{selected.telephony_provider}</dd></div>}
                    {selected?.called_did && <div><dt className="inline font-medium text-tx">Called line </dt><dd className="inline">{selected.called_did}</dd></div>}
                    {selected?.room_name && <div><dt className="inline font-medium text-tx">Room </dt><dd className="inline">{selected.room_name}</dd></div>}
                    <div><dt className="inline font-medium text-tx">Call ID </dt><dd className="inline">{selectedCallId}</dd></div>
                  </dl>
                  <div className="flex flex-wrap gap-2">
                    <button type="button" onClick={() => onReportIssue(selectedCallId)} className={actionClass}>Report an issue</button>
                    <button type="button" disabled={busy} onClick={() => onDeleteCall(selectedCallId)} className="min-h-11 cursor-pointer rounded-lg px-3 text-sm font-medium text-red-800 underline underline-offset-4 hover:bg-red-50 disabled:opacity-60">Delete call</button>
                  </div>
                </div>
              </details>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
