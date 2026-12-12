import { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import type { Room } from 'livekit-client';
import { PortalShell } from '../components/PortalShell';
import { ErrorBanner } from '../components/ui/StateViews';
import { apiFetch, type ClientConfig } from '../lib/api';

const languages = [
  ['en-IN', 'Indian English'],
  ['te-IN', 'Telugu'],
  ['hi-IN', 'Hindi'],
] as const;

const sampleQuestions = [
  { question: 'What properties are available in Mokila?', answer: 'Darion Meadows has open plots in Mokila. Would you like to arrange a visit?' },
  { question: 'Can we speak in Telugu?', answer: 'తప్పకుండా! మీరు మోకిలాలోని ప్లాట్ల గురించి తెలుసుకోవాలనుకుంటున్నారా?', language: 'te' },
  { question: 'Can I visit on Saturday?', answer: 'I can offer 11:00 am or 2:00 pm on Saturday. Which works for you?' },
  { question: 'Can someone call me back?', answer: 'Yes. May I have your name, number, and a good time to reach you?' },
];

interface DemoTokenResponse {
  token: string;
  livekit_url: string;
}

type TranscriptEntry = { speaker: 'agent' | 'user'; text: string; language?: string };

export function VoiceDemoPage() {
  const { clientId } = useParams();
  const demoClientId = clientId?.trim() || 'darion_demo_realty';
  return <VoiceDemo key={demoClientId} clientId={demoClientId} />;
}

function VoiceDemo({ clientId }: { clientId: string }) {
  const [config, setConfig] = useState<ClientConfig | null>(null);
  const [callState, setCallState] = useState<'idle' | 'connecting' | 'live'>('idle');
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const [muted, setMuted] = useState(false);
  const [changingMic, setChangingMic] = useState(false);
  const [lang, setLang] = useState<string>(languages[0][0]);
  const [liveTranscript, setLiveTranscript] = useState<TranscriptEntry[]>([]);
  const [sampleTranscript, setSampleTranscript] = useState<TranscriptEntry[]>([]);
  const [toolsInvoked, setToolsInvoked] = useState<string[]>([]);

  const roomRef = useRef<Room | null>(null);
  const connectionRef = useRef<AbortController | null>(null);
  const audioContainerRef = useRef<HTMLDivElement>(null);
  const liveLogRef = useRef<HTMLDivElement>(null);
  const sampleLogRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const request = new AbortController();
    apiFetch<ClientConfig>(`/api/v1/public/clients/${encodeURIComponent(clientId)}`, { signal: request.signal })
      .then((data) => {
        if (!request.signal.aborted) setConfig(data);
      })
      .catch(() => {
        // The live service validates the workspace when the caller starts a call.
      });

    return () => {
      request.abort();
      connectionRef.current?.abort();
      const room = roomRef.current;
      roomRef.current = null;
      void room?.disconnect();
    };
  }, [clientId]);

  useEffect(() => {
    const log = liveLogRef.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [liveTranscript]);

  useEffect(() => {
    const log = sampleLogRef.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [sampleTranscript]);

  const disconnectRoom = () => {
    connectionRef.current?.abort();
    connectionRef.current = null;
    const room = roomRef.current;
    roomRef.current = null;
    void room?.disconnect();
    audioContainerRef.current?.replaceChildren();
    setCallState('idle');
    setMuted(false);
    setChangingMic(false);
  };

  const startCall = async () => {
    if (connectionRef.current) return;
    const request = new AbortController();
    connectionRef.current = request;
    setCallState('connecting');
    setStatus('Connecting…');
    setError('');
    setLiveTranscript([]);
    setToolsInvoked([]);

    try {
      const res = await apiFetch<DemoTokenResponse>('/api/v1/demo/token', {
        method: 'POST',
        signal: request.signal,
        body: JSON.stringify({ client_id: clientId, language: lang, participant_name: 'Browser Prospect' }),
      });

      const { Room, RoomEvent, Track } = await import('livekit-client');
      if (request.signal.aborted) return;
      const room = new Room({ adaptiveStream: true, dynacast: true });
      roomRef.current = room;

      room.on(RoomEvent.TrackSubscribed, (track) => {
        if (!request.signal.aborted && track.kind === Track.Kind.Audio) {
          audioContainerRef.current?.appendChild(track.attach());
        }
      });

      room.on(RoomEvent.TrackUnsubscribed, (track) => {
        track.detach().forEach((element) => element.remove());
      });

      room.on(RoomEvent.DataReceived, (payload: Uint8Array) => {
        if (request.signal.aborted) return;
        try {
          const msg = JSON.parse(new TextDecoder().decode(payload));
          if (msg.type === 'transcript' && msg.text) {
            setLiveTranscript((previous) => [
              ...previous,
              { speaker: msg.speaker === 'user' ? 'user' : 'agent', text: String(msg.text) },
            ]);
          } else if (msg.type === 'tool_call' && msg.name) {
            setToolsInvoked((previous) => [...previous, String(msg.name)]);
          }
        } catch {
          // Other LiveKit participants may send non-JSON data packets.
        }
      });

      room.on(RoomEvent.Disconnected, () => {
        if (roomRef.current !== room || request.signal.aborted) return;
        disconnectRoom();
        setStatus('');
        setError('The call disconnected. Start a new call to try again.');
      });

      await room.connect(res.livekit_url, res.token);
      if (request.signal.aborted) return;
      await room.localParticipant.setMicrophoneEnabled(true);
      if (request.signal.aborted) return;
      setCallState('live');
      setStatus('Call connected. You can start speaking.');
    } catch (cause) {
      if (request.signal.aborted) return;
      disconnectRoom();
      setStatus('');
      setError(cause instanceof Error && cause.name === 'NotAllowedError'
        ? 'Microphone access was denied. Allow access in your browser and try again.'
        : 'The live call couldn’t start. Try again or use the text demo.');
    }
  };

  const toggleMute = async () => {
    const room = roomRef.current;
    if (!room || changingMic) return;
    setChangingMic(true);
    setError('');
    try {
      await room.localParticipant.setMicrophoneEnabled(muted);
      if (roomRef.current === room) setMuted(!muted);
    } catch {
      if (roomRef.current === room) setError('The microphone setting couldn’t change. Try again or end the call.');
    } finally {
      if (roomRef.current === room) setChangingMic(false);
    }
  };

  const latestSampleReply = sampleTranscript.at(-1);

  const addSample = ({ question, answer, language }: (typeof sampleQuestions)[number]) => {
    setSampleTranscript((previous) => [
      ...previous,
      { speaker: 'user', text: question },
      { speaker: 'agent', text: answer, language },
    ]);
  };

  return (
    <PortalShell
      audience="public"
      title="Try the receptionist"
      subtitle={config ? `You’re trying the receptionist for ${config.agency.name}.` : 'Try a live call or explore sample answers in text.'}
      headingClassName="rounded-2xl border border-portal-border bg-white bg-cover bg-right px-5 py-6 sm:px-8 sm:py-9 [background-image:linear-gradient(90deg,white,rgba(255,255,255,0.88)),url(/assets/pages/home/demo-blue-geometry.webp)] lg:[background-image:linear-gradient(90deg,white_45%,rgba(255,255,255,0.94)_65%,rgba(255,255,255,0.15)),url(/assets/pages/home/demo-blue-geometry.webp)]"
    >
      <div ref={audioContainerRef} hidden aria-hidden="true" />
      <div className="grid gap-5 lg:grid-cols-2 lg:items-start">
        <section aria-labelledby="live-call-heading" className="min-w-0 space-y-4 app-panel">
          <h2 id="live-call-heading" className="text-xl font-semibold">Live voice demo</h2>
          <p className="text-sm leading-relaxed text-tx-secondary">
            Allow microphone access to speak. Calls may be transcribed. Use sample details and review our{' '}
            <Link to="/privacy" className="text-sr-indigo-800 underline">privacy policy</Link>.
          </p>
          <label className="block text-sm font-medium">
            Call language
            <select
              value={lang}
              disabled={callState !== 'idle'}
              onChange={(event) => setLang(event.target.value)}
              className="app-field mt-1 block max-w-xs"
            >
              {languages.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
            </select>
          </label>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className={`action-link ${callState === 'idle' ? 'action-link-primary' : 'action-link-secondary'}`}
              onClick={callState === 'idle' ? startCall : () => {
                disconnectRoom();
                setError('');
                setStatus(callState === 'connecting' ? 'Call canceled.' : 'Call ended.');
              }}
            >
              {callState === 'idle' ? 'Start voice call' : callState === 'connecting' ? 'Cancel connection' : 'End call'}
            </button>
            {callState === 'live' && (
              <button type="button" className="action-link action-link-secondary" onClick={toggleMute} disabled={changingMic}>
                {muted ? 'Unmute microphone' : 'Mute microphone'}
              </button>
            )}
          </div>
          <p role="status" className="text-sm text-tx-secondary">{status}{callState === 'live' && muted ? ' Microphone muted.' : ''}</p>
          {error && <ErrorBanner message={error} />}
          <Transcript title="Live transcript" entries={liveTranscript} logRef={liveLogRef} />
          {toolsInvoked.length > 0 && (
            <details className="text-sm text-tx-secondary">
              <summary className="min-h-11 cursor-pointer py-3">Call diagnostics</summary>
              <ul className="list-disc ps-5 wrap-break-word">
                {toolsInvoked.map((tool, index) => <li key={index}>{tool}</li>)}
              </ul>
            </details>
          )}
        </section>

        <section aria-labelledby="text-demo-heading" className="min-w-0 space-y-4 app-panel">
          <h2 id="text-demo-heading" className="text-xl font-semibold">Text demo</h2>
          <p className="text-sm leading-relaxed text-tx-secondary">Choose a question to see a sample reply. This demo uses scripted answers and never makes bookings or sends messages.</p>
          <div className="flex flex-wrap gap-2">
            {sampleQuestions.map((sample) => (
              <button key={sample.question} type="button" onClick={() => addSample(sample)} className="action-link action-link-secondary text-left text-sm">
                {sample.question}
              </button>
            ))}
          </div>
          <Transcript title="Sample conversation" entries={sampleTranscript} logRef={sampleLogRef} announce={false} />
          <p className="sr-only" role="status">
            {latestSampleReply && (
              <span key={sampleTranscript.length}>Receptionist: <span lang={latestSampleReply.language}>{latestSampleReply.text}</span></span>
            )}
          </p>
        </section>
      </div>
    </PortalShell>
  );
}

function Transcript({ title, entries, logRef, announce = true }: {
  title: string;
  entries: TranscriptEntry[];
  logRef: React.RefObject<HTMLDivElement | null>;
  announce?: boolean;
}) {
  return (
    <div className="border-t border-portal-border pt-3">
      <h3 className="text-sm font-semibold">{title}</h3>
      {entries.length === 0 && <p className="mt-2 text-sm text-tx-secondary">Your conversation will appear here.</p>}
      <div ref={logRef} role="log" aria-label={title} aria-live={announce ? undefined : 'off'} tabIndex={entries.length ? 0 : undefined} className="mt-2 max-h-72 space-y-2 overflow-auto p-1">
        {entries.map((entry, index) => (
          <div key={index} className={`rounded-lg px-3 py-2 text-sm leading-relaxed wrap-break-word ${entry.speaker === 'user' ? 'bg-portal-bg' : 'bg-sr-indigo-100'}`}>
            <span className="block font-semibold">{entry.speaker === 'user' ? 'You' : 'Receptionist'}:</span>{' '}
            <span lang={entry.language}>{entry.text}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
