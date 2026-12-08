import { useEffect, useRef, useState } from 'react';
import { useParams } from 'react-router-dom';
import { RemoteTrack, Room, RoomEvent, Track } from 'livekit-client';
import { PortalShell } from '../components/PortalShell';
import { apiFetch, ClientConfig, createEmptyClientConfig } from '../lib/api';

const DEMO_CLIENT_ID = 'darion_demo_realty';
const languages = { 'en-IN': 'English', 'te-IN': 'Telugu', 'hi-IN': 'Hindi' } as const;

interface DemoTokenResponse {
  token: string;
  livekit_url: string;
  room_name: string;
  identity: string;
  client_id: string;
  agency_name: string;
}

export function VoiceDemoPage() {
  const { clientId = DEMO_CLIENT_ID } = useParams();
  const [config, setConfig] = useState<ClientConfig>(() => createEmptyClientConfig(clientId));
  const [configReady, setConfigReady] = useState(false);

  const [callState, setCallState] = useState<'idle' | 'connecting' | 'live'>('idle');
  const [agentState, setAgentState] = useState<string>('ready');
  const [statusNote, setStatusNote] = useState<string | null>(null);
  const [muted, setMuted] = useState(false);
  const [lang, setLang] = useState<'en-IN' | 'te-IN' | 'hi-IN'>('en-IN');
  const [transcript, setTranscript] = useState<{ speaker: 'agent' | 'user'; text: string }[]>([]);
  const [toolsInvoked, setToolsInvoked] = useState<string[]>([]);

  const roomRef = useRef<Room | null>(null);
  const sessionRequest = useRef<AbortController | null>(null);
  const audioContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setConfigReady(false);
    setCallState('idle');
    setAgentState('ready');
    setStatusNote(null);
    setMuted(false);
    setTranscript([]);
    setToolsInvoked([]);
    apiFetch<ClientConfig>(`/api/v1/public/clients/${encodeURIComponent(clientId)}`, {
      signal: controller.signal,
    }).then((cfg) => {
      if (controller.signal.aborted) return;
      setConfig(cfg);
      setConfigReady(true);
    }).catch(() => {
      if (!controller.signal.aborted) setStatusNote('This voice demo is unavailable.');
    });

    return () => {
      controller.abort();
      sessionRequest.current?.abort();
      void roomRef.current?.disconnect();
      roomRef.current = null;
    };
  }, [clientId]);

  const disconnectRoom = () => {
    const room = roomRef.current;
    roomRef.current = null;
    void room?.disconnect();
    if (audioContainerRef.current) {
      audioContainerRef.current.innerHTML = '';
    }
    setCallState('idle');
    setAgentState('ready');
    setMuted(false);
  };

  const startVoiceSession = async () => {
    if (callState === 'live') {
      disconnectRoom();
      setStatusNote('The voice call ended.');
      return;
    }

    if (!configReady || config.client_id !== clientId || sessionRequest.current) return;
    const controller = new AbortController();
    sessionRequest.current = controller;
    setCallState('connecting');
    setStatusNote(null);
    setTranscript([]);
    setToolsInvoked([]);

    try {
      const res = await apiFetch<DemoTokenResponse>('/api/v1/demo/token', {
        method: 'POST',
        signal: controller.signal,
        body: JSON.stringify({
          client_id: config.client_id,
          language: lang,
          participant_name: 'Browser Prospect',
        }),
      });

      if (controller.signal.aborted) return;
      const room = new Room({ adaptiveStream: true, dynacast: true });
      roomRef.current = room;

      room.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
        if (track.kind === Track.Kind.Audio && audioContainerRef.current) {
          const el = track.attach();
          audioContainerRef.current.appendChild(el);
        }
      });

      room.on(RoomEvent.DataReceived, (payload: Uint8Array) => {
        if (roomRef.current !== room || controller.signal.aborted) return;
        try {
          const msg = JSON.parse(new TextDecoder().decode(payload));
          if (msg.type === 'transcript' && msg.text) {
            setTranscript((prev) => [
              ...prev,
              { speaker: msg.speaker === 'user' ? 'user' : 'agent', text: String(msg.text) },
            ]);
          } else if (msg.type === 'tool_call' && msg.name) {
            setToolsInvoked((prev) => [
              ...prev,
              String(msg.name),
            ]);
          } else if (msg.type === 'agent_state' && msg.state) {
            setAgentState(String(msg.state));
          }
        } catch {
          // ignore non-JSON data packets
        }
      });

      room.on(RoomEvent.Disconnected, () => {
        if (roomRef.current === room && !controller.signal.aborted) {
          roomRef.current = null;
          setCallState('idle');
          setAgentState('disconnected');
          setMuted(false);
          setStatusNote('The voice call ended.');
        }
      });

      await room.connect(res.livekit_url, res.token);
      if (controller.signal.aborted) {
        await room.disconnect();
        return;
      }
      await room.localParticipant.setMicrophoneEnabled(true);
      if (controller.signal.aborted || roomRef.current !== room) return;
      setCallState('live');
      setAgentState('listening');
      setStatusNote('Connected. You can start speaking.');
    } catch {
      if (controller.signal.aborted) return;
      disconnectRoom();
      setStatusNote('The voice call could not start. Check microphone access and try again.');
    } finally {
      if (sessionRequest.current === controller) sessionRequest.current = null;
    }
  };

  const toggleMute = async () => {
    const room = roomRef.current;
    if (!room) return;
    try {
      await room.localParticipant.setMicrophoneEnabled(muted);
      setMuted(!muted);
    } catch {
      setStatusNote('The microphone setting could not be changed.');
    }
  };

  const isActive = callState === 'live';

  return (
    <PortalShell
      title="Voice demo"
      subtitle="Use your microphone to try a browser call. Avoid sharing personal information."
    >
      <div ref={audioContainerRef} className="hidden" aria-hidden="true" />

      {statusNote && (
        <div
          role="status"
          className={`mb-4 rounded-xl border px-4 py-2.5 text-xs flex items-center justify-between ${
            callState === 'live'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
              : 'bg-amber-50 border-amber-200 text-amber-900'
          }`}
        >
          <span>{statusNote}</span>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
        {/* Left Orb & Controls */}
        <div
          className="lg:col-span-5 rounded-2xl border border-[#e4e6ef] bg-white p-6 flex flex-col items-center justify-between gap-5"
          style={{
            backgroundImage: 'radial-gradient(#e5e7eb 1px, transparent 1px)',
            backgroundSize: '20px 20px',
          }}
        >
          <div className="flex items-center gap-2">
            {(['en-IN', 'te-IN', 'hi-IN'] as const).map((code) => (
              <button
                key={code}
                type="button"
                onClick={() => setLang(code)}
                aria-pressed={lang === code}
                disabled={callState !== 'idle'}
                className={`px-3 py-1 rounded-full text-xs font-matter-semi-mono border cursor-pointer transition-colors ${
                  lang === code
                    ? 'bg-sr-indigo-600 text-white border-sr-indigo-600'
                    : 'bg-white border-st text-tx-secondary hover:text-tx'
                }`}
              >
                {languages[code]}
              </button>
            ))}
          </div>

          <div className="relative flex flex-col items-center gap-5 my-2">
            <div
              className={`w-48 h-48 rounded-full bg-gradient-to-br from-[#dbe4ff] via-[#b3c5fa] to-[#8ea6f3] flex items-center justify-center transition-transform duration-500 ${
                isActive ? 'scale-105' : 'scale-100'
              }`}
              style={{
                boxShadow:
                  callState === 'live'
                    ? '0 0 64px 16px rgba(16,185,129,0.28), inset 0 0 28px rgba(255,255,255,0.85)'
                    : '0 18px 40px -12px rgba(0,0,0,0.12), inset 0 0 36px rgba(255,255,255,0.9)',
              }}
            >
              <div className="w-40 h-40 rounded-full bg-white/95 flex flex-col items-center justify-center gap-1 shadow-inner">
                <span className="font-season-mix text-xl text-tx">Receptionist</span>
                <span className="text-[11px] font-matter-semi-mono uppercase text-sr-indigo-700">
                  {callState === 'connecting'
                    ? 'Connecting...'
                    : callState === 'live'
                    ? muted
                      ? 'Mic Muted'
                      : `Live · ${agentState}`
                    : configReady ? 'Ready' : 'Unavailable'}
                </span>
              </div>
            </div>

            <div className="flex items-center gap-2.5">
              <button
                type="button"
                disabled={!configReady || callState === 'connecting'}
                onClick={startVoiceSession}
                className="landing-action disabled:opacity-50"
              >
                {callState === 'connecting' ? 'Connecting…' : isActive ? 'End voice call' : 'Start voice call'}
              </button>
              {isActive && (
                <button
                  type="button"
                  onClick={toggleMute}
                  className="px-4 py-2 rounded-full border border-st bg-white text-xs text-tx cursor-pointer"
                >
                  {muted ? 'Unmute Mic' : 'Mute Mic'}
                </button>
              )}
            </div>
          </div>

        </div>

        {/* Right Transcript & Tool Execution */}
        <div className="lg:col-span-7 flex flex-col gap-4">
          <div className="rounded-2xl border border-[#e4e6ef] bg-white p-5 flex-1 flex flex-col justify-between gap-4">
            <div className="flex items-center justify-between pb-3 border-b border-st-secondary">
              <span className="font-semibold text-sm text-tx">Call transcript</span>
              <span className="text-xs text-tx-tertiary font-matter-semi-mono">
                {configReady && config.voice_pipeline.llm_model}
              </span>
            </div>
            <div role="log" aria-label="Call transcript" className="space-y-2.5 max-h-[300px] overflow-y-auto pr-1">
              {transcript.map((item, idx) => (
                <div
                  key={idx}
                  className={`p-3 rounded-xl text-xs leading-relaxed ${
                    item.speaker === 'agent'
                      ? 'bg-[#f4f7fc] border border-[#dce6f7] text-tx mr-10'
                      : 'bg-[#fdf5ef] border border-[#f5dfd0] text-tx ml-10'
                  }`}
                >
                  <span className="font-matter-semi-mono text-[10px] uppercase text-tx-tertiary block mb-0.5">
                    {item.speaker}
                  </span>
                  {item.text}
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-[#e4e6ef] bg-[#0d1117] text-gray-100 p-4 space-y-2">
            <p className="font-matter-semi-mono text-[10.5px] uppercase tracking-wider text-indigo-300">
              Reported tool activity
            </p>
            <div className="space-y-1 font-mono text-xs max-h-36 overflow-y-auto">
              {toolsInvoked.map((fn, i) => (
                <div key={i} className="text-emerald-300">
                  {fn}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </PortalShell>
  );
}
