import React, { useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import type { RemoteTrack, Room } from 'livekit-client';
import { PortalShell } from '../components/PortalShell';
import { GlowButton } from '../components/SarvamPrimitives';
import { apiFetch, ClientConfig, createEmptyClientConfig } from '../lib/api';

const TEST_PROMPTS = [
  'Ask about Mokila HMDA open plots under ₹75 Lakhs',
  'Switch language to Telugu (తెలుగులో మాట్లాడండి)',
  'Check Saturday 11:00 AM availability & book site visit',
  'Request warm callback from Senior Relationship Manager',
];

interface DemoTokenResponse {
  token: string;
  livekit_url: string;
  room_name: string;
  identity: string;
  client_id: string;
  agency_name: string;
}

export function VoiceDemoPage() {
  const { clientId: rawClientId } = useParams();
  const clientId = (rawClientId ?? '').trim() || 'darion_demo_realty';
  const [config, setConfig] = useState<ClientConfig>(() => createEmptyClientConfig(clientId));
  const [isFallback, setIsFallback] = useState(false);

  const [callState, setCallState] = useState<'idle' | 'connecting' | 'live' | 'sandbox'>('idle');
  const [agentState, setAgentState] = useState<string>('ready');
  const [statusNote, setStatusNote] = useState<string | null>(null);
  const [roomName, setRoomName] = useState<string>('');
  const [muted, setMuted] = useState(false);
  const [lang, setLang] = useState<'en-IN' | 'te-IN' | 'hi-IN'>('en-IN');
  const [transcript, setTranscript] = useState<{ speaker: 'agent' | 'user'; text: string }[]>([]);
  const [toolsInvoked, setToolsInvoked] = useState<string[]>([]);

  const roomRef = useRef<Room | null>(null);
  const audioContainerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const cfg = await apiFetch<ClientConfig>(`/api/v1/public/clients/${encodeURIComponent(clientId)}`);
        setConfig(cfg);
        setIsFallback(false);
      } catch (err) {
        setConfig(createEmptyClientConfig(clientId));
        setIsFallback(true);
        setStatusNote(err instanceof Error ? err.message : 'Unable to load tenant config from database.');
      }
    })();

    return () => {
      if (roomRef.current) {
        roomRef.current.disconnect();
        roomRef.current = null;
      }
    };
  }, [clientId]);

  const disconnectRoom = () => {
    if (roomRef.current) {
      roomRef.current.disconnect();
      roomRef.current = null;
    }
    if (audioContainerRef.current) {
      audioContainerRef.current.innerHTML = '';
    }
    setCallState('idle');
    setAgentState('ready');
    setMuted(false);
  };

  const startVoiceSession = async () => {
    if (callState === 'live' || callState === 'sandbox') {
      disconnectRoom();
      return;
    }

    setCallState('connecting');
    setStatusNote(null);

    try {
      const res = await apiFetch<DemoTokenResponse>('/api/v1/demo/token', {
        method: 'POST',
        body: JSON.stringify({
          client_id: config.client_id,
          language: lang,
          participant_name: 'Browser Prospect',
        }),
      });

      const { Room, RoomEvent, Track } = await import('livekit-client');
      const room = new Room({ adaptiveStream: true, dynacast: true });
      roomRef.current = room;
      setRoomName(res.room_name);

      room.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
        if (track.kind === Track.Kind.Audio && audioContainerRef.current) {
          const el = track.attach();
          audioContainerRef.current.appendChild(el);
        }
      });

      room.on(RoomEvent.DataReceived, (payload: Uint8Array) => {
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
              `${msg.name}(${msg.arguments ? String(msg.arguments) : ''})`,
            ]);
          } else if (msg.type === 'agent_state' && msg.state) {
            setAgentState(String(msg.state));
          }
        } catch {
          // ignore non-JSON data packets
        }
      });

      room.on(RoomEvent.Disconnected, () => {
        setCallState('idle');
        setAgentState('disconnected');
      });

      await room.connect(res.livekit_url, res.token);
      await room.localParticipant.setMicrophoneEnabled(true);

      setCallState('live');
      setAgentState('listening');
      setToolsInvoked((prev) => [
        ...prev,
        `webrtc_connected(room="${res.room_name}", lang="${lang}")`,
      ]);
      setStatusNote(`Live WebRTC room ${res.room_name} connected. Start speaking into your mic.`);
    } catch (err) {
      if (roomRef.current) {
        roomRef.current.disconnect();
        roomRef.current = null;
      }
      const detail = err instanceof Error ? err.message : 'Unable to initialize WebRTC.';
      setCallState('sandbox');
      setAgentState('sandbox');
      setToolsInvoked((prev) => [
        ...prev,
        `sandbox_fallback(client="${config.client_id}", lang="${lang}")`,
      ]);
      setStatusNote(
        `WebRTC unavailable (${detail}). Switched to interactive caller simulation mode.`
      );
    }
  };

  const toggleMute = async () => {
    const nextMuted = !muted;
    setMuted(nextMuted);
    if (roomRef.current) {
      await roomRef.current.localParticipant.setMicrophoneEnabled(!nextMuted);
    }
  };

  const handleInjectPrompt = (prompt: string) => {
    if (callState === 'idle') setCallState('sandbox');
    setTranscript((prev) => [...prev, { speaker: 'user', text: prompt }]);
    if (prompt.toLowerCase().includes('telugu')) {
      setLang('te-IN');
      setToolsInvoked((t) => [...t, 'switch_language(target="te-IN")']);
      globalThis.setTimeout(() => {
        setTranscript((prev) => [
          ...prev,
          {
            speaker: 'agent',
            text: 'తప్పకుండా అండి! మీరు మోకిలా ఓపెన్ ప్లాట్స్ లేదా తెల్లాపూర్ విల్లాల గురించి తెలుసుకోవచ్చు.',
          },
        ]);
      }, 300);
    } else if (prompt.toLowerCase().includes('book')) {
      setToolsInvoked((t) => [
        ...t,
        'check_calendar_availability("Saturday 11:00")',
        'book_site_visit("Darion Meadows")',
      ]);
      globalThis.setTimeout(() => {
        setTranscript((prev) => [
          ...prev,
          {
            speaker: 'agent',
            text: 'Saturday 11:00 AM IST is open for Darion Meadows. Should I lock this 45-minute slot and send WhatsApp confirmation?',
          },
        ]);
      }, 300);
    } else if (prompt.toLowerCase().includes('callback')) {
      setToolsInvoked((t) => [
        ...t,
        `request_human_callback(rm="${config.agency.failover_agent_name}")`,
      ]);
      globalThis.setTimeout(() => {
        setTranscript((prev) => [
          ...prev,
          {
            speaker: 'agent',
            text: `I have logged a priority callback for ${config.agency.failover_agent_name} with our conversation notes.`,
          },
        ]);
      }, 300);
    } else {
      setToolsInvoked((t) => [...t, 'record_qualified_lead(locality="Mokila", asset="open_plots")']);
      globalThis.setTimeout(() => {
        setTranscript((prev) => [
          ...prev,
          {
            speaker: 'agent',
            text: 'Darion Meadows in Mokila has 200–400 sq yd HMDA plots starting at ₹48 Lakhs. Let me know your preferred visit day.',
          },
        ]);
      }, 300);
    }
  };

  const isActive = callState === 'live' || callState === 'sandbox';

  return (
    <PortalShell
      badge={`WebRTC Voice Sandbox · ${config.voice_pipeline.stt_model} + ${config.voice_pipeline.tts_model}`}
      title={`Talk to ${config.agency.name}`}
      subtitle={`Mints LiveKit room tokens via POST /api/v1/demo/token and streams real-time DataChannel transcripts for "${config.client_id}".`}
      isFallback={isFallback}
      rightSlot={
        <Link to={`/book/${config.client_id}`}>
          <GlowButton variant="secondary" className="!text-xs !min-h-[36px] !px-4">
            Open /book/{config.client_id}
          </GlowButton>
        </Link>
      }
    >
      <div ref={audioContainerRef} className="hidden" aria-hidden="true" />

      {statusNote && (
        <div
          className={`mb-4 rounded-xl border px-4 py-2.5 text-xs flex items-center justify-between ${
            callState === 'live'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-900'
              : 'bg-amber-50 border-amber-200 text-amber-900'
          }`}
        >
          <span>{statusNote}</span>
          {roomName && <span className="font-mono text-[11px]">{roomName}</span>}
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
                className={`px-3 py-1 rounded-full text-xs font-matter-semi-mono border cursor-pointer transition-colors ${
                  lang === code
                    ? 'bg-sr-indigo-700 text-white border-sr-indigo-700'
                    : 'bg-white border-st text-tx-secondary hover:text-tx'
                }`}
              >
                {code}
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
                    : isActive
                    ? '0 0 64px 16px rgba(85,106,220,0.3), inset 0 0 28px rgba(255,255,255,0.85)'
                    : '0 18px 40px -12px rgba(0,0,0,0.12), inset 0 0 36px rgba(255,255,255,0.9)',
              }}
            >
              <div className="w-40 h-40 rounded-full bg-white/95 flex flex-col items-center justify-center gap-1 shadow-inner">
                <span className="font-season-mix text-xl text-tx">Kavya</span>
                <span className="text-[11px] font-matter-semi-mono uppercase text-sr-indigo-700">
                  {callState === 'connecting'
                    ? 'Connecting...'
                    : callState === 'live'
                    ? muted
                      ? 'Mic Muted'
                      : `Live · ${agentState}`
                    : callState === 'sandbox'
                    ? 'Sandbox Ready'
                    : 'Ready'}
                </span>
              </div>
            </div>

            <div className="flex items-center gap-2.5">
              <GlowButton
                variant={isActive ? 'secondary' : 'primary'}
                onClick={startVoiceSession}
                className="!text-sm !min-h-[40px]"
              >
                {callState === 'connecting'
                  ? 'Connecting...'
                  : isActive
                  ? 'End Voice Call'
                  : 'Start Live Voice Call'}
              </GlowButton>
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

          <div className="w-full space-y-2">
            <p className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary">
              Quick simulate caller turn
            </p>
            <div className="flex flex-wrap gap-1.5">
              {TEST_PROMPTS.map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => handleInjectPrompt(p)}
                  className="text-left text-[11.5px] px-2.5 py-1.5 rounded-lg bg-white border border-st-secondary hover:border-sr-indigo-400 text-tx-secondary hover:text-tx cursor-pointer transition-colors"
                >
                  {p}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Right Transcript & Tool Execution */}
        <div className="lg:col-span-7 flex flex-col gap-4">
          <div className="rounded-2xl border border-[#e4e6ef] bg-white p-5 flex-1 flex flex-col justify-between gap-4">
            <div className="flex items-center justify-between pb-3 border-b border-st-secondary">
              <span className="font-semibold text-sm text-tx">Live Transcript Stream</span>
              <span className="text-xs text-tx-tertiary font-matter-semi-mono">
                {config.voice_pipeline.llm_model}
              </span>
            </div>
            <div className="space-y-2.5 max-h-[300px] overflow-y-auto pr-1">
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
              @function_tool DataChannel Inspector
            </p>
            <div className="space-y-1 font-mono text-xs max-h-36 overflow-y-auto">
              {toolsInvoked.map((fn, i) => (
                <div key={i} className="text-emerald-300">
                  → {fn}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </PortalShell>
  );
}
