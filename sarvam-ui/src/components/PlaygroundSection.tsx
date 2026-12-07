import React, { useEffect, useState } from 'react';
import {
  COWORK_TASKS,
  DEMO_INVENTORY,
  PARSE_EXAMPLES,
  TTS_SCENES,
  VOICE_AGENTS,
} from '../data/sarvamData';
import { GlowButton, NavMenuIcon } from './SarvamPrimitives';

type TabId = 'cowork' | 'voice-agents' | 'tts' | 'stt' | 'vision';

const TABS: { id: TabId; label: string; icon: string }[] = [
  { id: 'cowork', label: 'Receptionist Flow', icon: 'work' },
  { id: 'voice-agents', label: 'Voice Agents', icon: 'voice' },
  { id: 'tts', label: 'Voice Personas', icon: 'tts' },
  { id: 'stt', label: 'Slot Booking', icon: 'calendar' },
  { id: 'vision', label: 'Call-to-CRM', icon: 'doc' },
];

export function PlaygroundSection() {
  const [activeTab, setActiveTab] = useState<TabId>('cowork');

  return (
    <section
      id="playground"
      className="relative mx-auto mt-4 md:mt-0 w-full overflow-x-clip playground-section"
    >
      {/* Background indigo glow matching aesthetic */}
      <div
        className="hidden md:block -right-[10vw] bottom-[25%] -left-[10vw] absolute blur-[80px] h-2/5 pointer-events-none"
        style={{
          transform: 'scaleY(1.2)',
          background:
            'linear-gradient(180deg, #C7D2FE 0%, #A5B4FC 30%, #818CF8 50%, #A5B4FC 70%, #C7D2FE 100%)',
        }}
        aria-hidden="true"
      />

      <div className="relative flex flex-col items-center gap-8 md:gap-12 mx-auto w-[88%] md:w-10/12 2xl:max-w-width-mx">
        <h2 className="font-season-mix font-medium leading-[1.2] tracking-[-0.02em] text-tx text-center text-[28px] md:text-[36px]">
          The AI Receptionist
          <br />
          Built to Book &amp; Qualify
        </h2>

        {/* Outer window frame */}
        <div className="w-full rounded-[20px] border-[6px] border-black/8 bg-white shadow-[0_24px_60px_-15px_rgba(30,32,51,0.12)] overflow-hidden">
          {/* Tablist */}
          <div
            role="tablist"
            aria-label="iReceptionist interactive demos"
            className="flex items-stretch overflow-x-auto border-b border-st bg-[#f3f4f6]"
          >
            {TABS.map((tab) => {
              const selected = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  id={`playground-tab-${tab.id}`}
                  onClick={() => setActiveTab(tab.id)}
                  className={`font-matter font-medium text-[15px] leading-[1.35] flex flex-1 min-w-[145px] items-center justify-center gap-2.5 px-4 py-3.5 cursor-pointer transition-colors border-r border-st/70 last:border-r-0 ${
                    selected
                      ? 'bg-white text-sr-indigo-800 shadow-[inset_0_-2px_0_var(--color-sr-indigo-700)] md:shadow-none'
                      : 'text-tx-secondary hover:text-tx hover:bg-white/60'
                  }`}
                >
                  <NavMenuIcon iconKey={tab.icon} className="w-4 h-4 shrink-0" />
                  <span className="whitespace-nowrap">{tab.label}</span>
                </button>
              );
            })}
          </div>

          {/* Tab Panel Content */}
          <div className="bg-white min-h-[540px] md:min-h-[600px]">
            {activeTab === 'cowork' && <ReceptionistFlowPanel />}
            {activeTab === 'voice-agents' && <VoiceAgentsPanel />}
            {activeTab === 'tts' && <VoicePersonasPanel />}
            {activeTab === 'stt' && <SlotBookingPanel />}
            {activeTab === 'vision' && <CallToCrmPanel />}
          </div>
        </div>
      </div>
    </section>
  );
}

/* ==================== TAB 1: RECEPTIONIST FLOW ==================== */
function ReceptionistFlowPanel() {
  const [selectedIdx, setSelectedIdx] = useState(0);
  const [runningStep, setRunningStep] = useState<number>(3);
  const task = COWORK_TASKS[selectedIdx];

  const handleReplay = (idx: number) => {
    setSelectedIdx(idx);
    setRunningStep(0);
  };

  useEffect(() => {
    if (runningStep >= 3) return;
    const timer = globalThis.setTimeout(() => setRunningStep((s) => s + 1), 420);
    return () => globalThis.clearTimeout(timer);
  }, [runningStep]);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 min-h-[540px] md:min-h-[600px]">
      <div className="lg:col-span-5 border-b lg:border-b-0 lg:border-r border-st-secondary p-6 md:p-8 flex flex-col justify-between gap-6">
        <div>
          <p className="font-matter-semi-mono text-xs uppercase tracking-wider text-tx-tertiary mb-2">
            AUTOMATED CALL FLOW
          </p>
          <h3 className="font-season-mix text-2xl md:text-[28px] text-tx leading-tight mb-3">
            Qualifies, switches languages, and books live.
          </h3>
          <p className="font-matter text-sm text-tx-secondary leading-relaxed mb-6">
            Select an inbound call flow to see how iReceptionist checks availability, qualifies leads, and confirms visits in real time.
          </p>

          <p className="font-matter-semi-mono text-[11px] uppercase tracking-wider text-tx-tertiary mb-3">
            Select an inbound scenario
          </p>
          <div className="grid grid-cols-2 gap-2.5">
            {COWORK_TASKS.map((item, i) => {
              const active = i === selectedIdx;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleReplay(i)}
                  className={`text-left p-3.5 rounded-xl border transition-all cursor-pointer ${
                    active
                      ? 'border-sr-indigo-500 bg-sr-indigo-50/60 text-sr-indigo-950 shadow-xs'
                      : 'border-st-secondary bg-white hover:bg-sf-secondary text-tx'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 mb-1.5">
                    <span className="font-matter font-medium text-sm">{item.label}</span>
                    {active && <span className="w-2 h-2 rounded-full bg-sr-indigo-600 animate-pulse" />}
                  </div>
                  <p className="font-matter text-xs text-tx-tertiary line-clamp-2">{item.prompt}</p>
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex items-center justify-between pt-4 border-t border-st-secondary">
          <div className="flex items-center gap-2 text-xs text-tx-tertiary font-matter">
            <span className="w-2 h-2 rounded-full bg-emerald-500" />
            <span>English · Telugu · Hindi</span>
          </div>
          <button
            type="button"
            onClick={() => handleReplay(selectedIdx)}
            className="font-matter font-medium text-xs text-sr-indigo-800 hover:underline cursor-pointer"
          >
            Replay walkthrough ↻
          </button>
        </div>
      </div>

      <div className="lg:col-span-7 relative p-6 md:p-8 flex flex-col justify-between bg-[#fafbfe] overflow-hidden">
        <div
          aria-hidden="true"
          className="absolute inset-0 pointer-events-none select-none opacity-75"
          style={{
            background:
              'radial-gradient(circle at 20% 20%, rgba(165,187,252,0.32), transparent 55%), radial-gradient(circle at 80% 80%, rgba(255,214,182,0.35), transparent 55%)',
          }}
        />

        <div className="relative z-10 flex flex-col gap-4 my-auto">
          <div className="self-end max-w-[85%] rounded-2xl rounded-br-sm bg-white border border-st-secondary px-4 py-3 shadow-xs">
            <p className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary mb-1">
              Caller utterance
            </p>
            <p className="font-matter text-sm text-tx">{task.prompt}</p>
          </div>

          <div className="rounded-2xl bg-white/95 backdrop-blur-md border border-st-secondary p-5 shadow-[0_12px_32px_rgba(30,32,51,0.06)] space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-st-secondary">
              <div className="flex items-center gap-2">
                <span className="w-6 h-6 rounded-full bg-sr-indigo-50 text-sr-indigo-700 flex items-center justify-center text-xs font-bold">
                  ✦
                </span>
                <span className="font-matter font-medium text-sm text-tx">Kavya · AI Receptionist</span>
              </div>
              <div className="flex items-center gap-1.5">
                {task.tools.map((t) => (
                  <span
                    key={t.name}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-sf-secondary border border-st-secondary text-[11px] font-matter text-tx-secondary"
                  >
                    <img src={t.icon} alt="" className="w-3.5 h-3.5 object-contain" />
                    {t.name}
                  </span>
                ))}
              </div>
            </div>

            <div className="space-y-2.5">
              {task.steps.map((st, idx) => {
                const visible = idx < runningStep;
                return (
                  <div
                    key={st.tool}
                    className={`flex items-center justify-between gap-3 p-3 rounded-xl border transition-all duration-300 ${
                      visible
                        ? 'opacity-100 translate-y-0 border-st-secondary bg-[#fbfcfe]'
                        : 'opacity-30 translate-y-1 border-transparent bg-transparent'
                    }`}
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <img src={st.icon} alt="" className="w-5 h-5 shrink-0 object-contain" />
                      <div className="min-w-0">
                        <p className="font-matter-semi-mono text-[11px] text-tx">{st.tool}</p>
                        <p className="font-matter text-xs text-tx-secondary truncate">{st.status}</p>
                      </div>
                    </div>
                    {st.badge && (
                      <span className="shrink-0 text-[11px] font-matter-semi-mono px-2 py-0.5 rounded-full bg-sr-indigo-50 text-sr-indigo-800">
                        {st.badge}
                      </span>
                    )}
                  </div>
                );
              })}
            </div>

            <div className="flex items-center justify-between p-3.5 rounded-xl bg-gradient-to-r from-[#eef2ff] to-[#fff4ec] border border-sr-indigo-200/70">
              <div>
                <p className="font-matter font-semibold text-sm text-tx">{task.outputTitle}</p>
                <p className="font-matter text-xs text-tx-secondary">{task.outputStatus}</p>
              </div>
              <a
                href="/client/darion_demo_realty"
                className="px-3.5 py-1.5 rounded-full bg-sr-slate text-white font-matter text-xs font-medium hover:opacity-90 transition-opacity"
              >
                Open Portal
              </a>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

/* ==================== TAB 2: VOICE AGENTS ==================== */
function VoiceAgentsPanel() {
  const [activeAgentIdx, setActiveAgentIdx] = useState(0);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const agent = VOICE_AGENTS[activeAgentIdx];

  useEffect(() => {
    setIsSpeaking(false);
  }, [activeAgentIdx]);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 min-h-[540px] md:min-h-[600px]">
      <div className="lg:col-span-3 border-b lg:border-b-0 lg:border-r border-st-secondary p-6 flex flex-col justify-between gap-6">
        <div>
          <p className="font-matter font-medium text-sm text-tx pb-4 border-b border-st-secondary mb-4">
            Choose a scenario
          </p>
          <div className="flex flex-col gap-2">
            {VOICE_AGENTS.map((item, idx) => {
              const selected = idx === activeAgentIdx;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveAgentIdx(idx)}
                  className={`flex items-center gap-3 w-full text-left px-3.5 py-3 rounded-xl font-matter text-sm transition-colors cursor-pointer ${
                    selected
                      ? 'bg-[#f1f6ec] text-[#35521d] font-medium border border-[#d6e5c9]'
                      : 'text-tx hover:bg-sf-secondary'
                  }`}
                >
                  <NavMenuIcon iconKey={item.icon === 'calendar' ? 'calendar' : item.icon === 'card' ? 'translate' : 'medical'} className="w-4 h-4 shrink-0" />
                  <span>{item.title}</span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="rounded-xl bg-[#fafbfe] border border-st-secondary p-3.5">
          <p className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-tx-tertiary mb-2">
            Actions Completed
          </p>
          <div className="flex flex-col gap-1.5">
            {agent.toolCalls.map((fn) => (
              <span key={fn} className="text-[11.5px] font-matter font-medium text-sr-indigo-900 bg-sr-indigo-50/80 px-2.5 py-1 rounded-md truncate">
                ✓ {fn}
              </span>
            ))}
          </div>
        </div>
      </div>

      <div
        className="lg:col-span-5 relative border-b lg:border-b-0 lg:border-r border-st-secondary p-8 flex flex-col items-center justify-center min-h-[340px]"
        style={{
          backgroundImage: 'radial-gradient(#d1d5db 1px, transparent 1px)',
          backgroundSize: '18px 18px',
        }}
      >
        <p className="font-matter font-medium text-base text-tx mb-8">{agent.title}</p>

        <div className="relative flex items-center justify-center">
          <div
            className={`w-48 h-48 md:w-56 md:h-56 rounded-full bg-gradient-to-br ${agent.color} flex items-center justify-center transition-transform duration-700 ${
              isSpeaking ? 'scale-105' : 'scale-100'
            }`}
            style={{
              boxShadow: isSpeaking
                ? `0 0 64px 16px ${agent.ringColor}, inset 0 0 28px rgba(255,255,255,0.85)`
                : `0 18px 40px -12px rgba(0,0,0,0.12), inset 0 0 36px rgba(255,255,255,0.9)`,
            }}
          >
            <div className="w-40 h-40 md:w-48 md:h-48 rounded-full bg-white/90 backdrop-blur-sm flex items-center justify-center shadow-inner">
              <button
                type="button"
                onClick={() => setIsSpeaking((s) => !s)}
                className="px-6 py-2.5 rounded-full bg-white border border-st text-sm font-matter font-medium text-tx shadow-xs hover:shadow-md transition-all cursor-pointer flex items-center gap-2"
              >
                {isSpeaking ? (
                  <>
                    <span className="w-2 h-2 rounded-full bg-red-500 animate-ping" />
                    End Call Demo
                  </>
                ) : (
                  'Simulate Call'
                )}
              </button>
            </div>
          </div>
        </div>

        <p className="mt-8 font-matter text-xs text-tx-tertiary text-center">
          {isSpeaking
            ? `Previewing ${agent.agentName} live call response`
            : 'Click "Simulate Call" to preview live conversation flow'}
        </p>
      </div>

      <div className="lg:col-span-4 p-6 flex flex-col justify-between bg-white">
        <div className="flex items-center justify-between pb-4 border-b border-st-secondary">
          <span className="font-matter text-sm text-tx-secondary">Live Call Transcript</span>
          <span className="inline-flex items-center gap-1.5 font-matter text-xs text-tx-tertiary">
            <span className="w-2 h-2 rounded-full bg-[#84cc16]" />
            {agent.agentName}
          </span>
        </div>

        <div className="flex-1 py-6 flex flex-col gap-3.5 justify-center">
          {agent.transcript.map((msg, i) => (
            <div
              key={i}
              className={`max-w-[90%] rounded-2xl px-4 py-3 text-[13.5px] font-matter leading-relaxed ${
                msg.speaker === 'agent'
                  ? 'self-start bg-[#f4f7fc] border border-[#dce6f7] text-tx'
                  : 'self-end bg-[#fdf5ef] border border-[#f5dfd0] text-tx'
              }`}
            >
              {msg.text}
            </div>
          ))}
        </div>

        <div className="pt-3 border-t border-st-secondary flex items-center justify-between text-xs text-tx-tertiary font-matter">
          <span>Language: {agent.languageBadge}</span>
          <span>Google Calendar Synced</span>
        </div>
      </div>
    </div>
  );
}

/* ==================== TAB 3: VOICE PERSONAS (TTS) ==================== */
function VoicePersonasPanel() {
  const [speaker, setSpeaker] = useState<'kavya' | 'priya'>('kavya');
  const [selectedScene, setSelectedScene] = useState(TTS_SCENES[0]);
  const [text, setText] = useState(TTS_SCENES[0].sampleText);
  const [playing, setPlaying] = useState(false);

  const handleSelectScene = (scene: (typeof TTS_SCENES)[number]) => {
    setSelectedScene(scene);
    setText(scene.sampleText);
    setPlaying(false);
    if ('speechSynthesis' in window) window.speechSynthesis.cancel();
  };

  const togglePlay = () => {
    if (playing) {
      setPlaying(false);
      if ('speechSynthesis' in window) window.speechSynthesis.cancel();
      return;
    }
    setPlaying(true);
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text.slice(0, 260));
      utter.lang = selectedScene.language === 'hi-IN' ? 'hi-IN' : 'en-IN';
      utter.rate = speaker === 'kavya' ? 1.0 : 0.94;
      utter.onend = () => setPlaying(false);
      utter.onerror = () => setPlaying(false);
      window.speechSynthesis.speak(utter);
    } else {
      globalThis.setTimeout(() => setPlaying(false), 2500);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 min-h-[540px] md:min-h-[600px]">
      <div className="lg:col-span-7 border-b lg:border-b-0 lg:border-r border-st-secondary p-6 md:p-8 flex flex-col justify-between gap-6">
        <div>
          <div className="flex items-center justify-between gap-4 mb-6">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setSpeaker('kavya')}
                className={`px-4 py-1.5 rounded-full text-xs font-matter font-medium transition-colors cursor-pointer ${
                  speaker === 'kavya'
                    ? 'bg-sr-slate text-white'
                    : 'bg-sf-secondary text-tx-secondary hover:text-tx'
                }`}
              >
                Kavya · simran_en_conversation
              </button>
              <button
                type="button"
                onClick={() => setSpeaker('priya')}
                className={`px-4 py-1.5 rounded-full text-xs font-matter font-medium transition-colors cursor-pointer ${
                  speaker === 'priya'
                    ? 'bg-sr-slate text-white'
                    : 'bg-sf-secondary text-tx-secondary hover:text-tx'
                }`}
              >
                Priya · priya (v3)
              </button>
            </div>
            <span className="font-matter-semi-mono text-xs text-tx-tertiary">
              {text.length}/2,000
            </span>
          </div>

          <textarea
            aria-label="Receptionist voice script"
            value={text}
            onChange={(e) => setText(e.target.value.slice(0, 2000))}
            rows={8}
            className="w-full resize-none border-0 focus:outline-none font-matter text-base md:text-lg leading-[1.8] text-tx bg-transparent"
            placeholder="Edit greeting or prompt in English, Hindi, or Telugu..."
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-4 pt-4 border-t border-st-secondary">
          <div className="flex items-center gap-2.5 text-xs font-matter text-tx-secondary">
            <span className="px-2.5 py-1 rounded-md bg-sf-secondary border border-st-secondary font-medium text-tx">
              {selectedScene.rate}
            </span>
            <span>Configured via ClientConfig.voice_pipeline</span>
          </div>

          <div className="flex items-center gap-2.5">
            <GlowButton variant="primary" className="!px-5 !py-2 !text-sm" onClick={togglePlay}>
              {playing ? '■ Stop Voice' : '▶ Listen'}
            </GlowButton>
          </div>
        </div>
      </div>

      <div className="lg:col-span-5 p-6 md:p-8 flex flex-col justify-between bg-[#fbfcfe]">
        <div>
          <div className="flex items-center justify-between mb-5">
            <h4 className="font-matter font-medium text-base text-tx">Reception Scenes</h4>
            <span className="font-matter text-xs text-tx-tertiary">
              bulbul:v4-flash
            </span>
          </div>

          <div className="flex flex-col gap-3">
            {TTS_SCENES.map((scene) => {
              const active = scene.id === selectedScene.id;
              return (
                <button
                  key={scene.id}
                  type="button"
                  onClick={() => handleSelectScene(scene)}
                  className={`flex items-center gap-3.5 p-3 rounded-2xl border text-left transition-all cursor-pointer ${
                    active
                      ? 'border-sr-indigo-300 bg-white shadow-sm'
                      : 'border-transparent hover:border-st-secondary hover:bg-white/70'
                  }`}
                >
                  <div
                    className="w-11 h-11 rounded-full shrink-0 flex items-center justify-center text-white shadow-inner"
                    style={{ background: scene.gradient }}
                  >
                    <span className="w-5 h-5 rounded-full bg-white flex items-center justify-center text-[9px] text-tx pl-0.5">
                      ▶
                    </span>
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="font-matter font-medium text-sm text-tx truncate">{scene.title}</p>
                    <p className="font-matter text-xs text-tx-tertiary truncate">
                      {scene.speaker} · {scene.language} · {scene.rate}
                    </p>
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}

/* ==================== TAB 4: LIVE SLOT BOOKING ==================== */
function SlotBookingPanel() {
  const [projectIdx, setProjectIdx] = useState(0);
  const [selectedSlot, setSelectedSlot] = useState('11:00');
  const [callerName, setCallerName] = useState('Karthik Reddy');
  const [callerPhone, setCallerPhone] = useState('+919849012345');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const slots = ['10:00', '11:00', '12:00', '14:30', '16:00', '17:15'];
  const project = DEMO_INVENTORY[projectIdx];

  const handleBook = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setStatusMsg(null);
    const tomorrow = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
    const scheduledStart = `${tomorrow}T${selectedSlot}:00`;

    try {
      const res = await fetch('/api/v1/bookings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          client_id: 'darion_demo_realty',
          project_name: project.name,
          prospect_name: callerName,
          prospect_phone: callerPhone,
          scheduled_start: scheduledStart,
          notes: 'Booked from Playground',
        }),
      });
      if (res.ok) {
        setStatusMsg(`Confirmed visit for ${project.name} at ${selectedSlot} IST on your calendar.`);
      } else {
        setStatusMsg(`Preview confirmed for ${project.name} at ${selectedSlot} IST.`);
      }
    } catch {
      setStatusMsg(`Preview confirmed for ${project.name} at ${selectedSlot} IST.`);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="p-6 md:p-10 grid grid-cols-1 lg:grid-cols-12 gap-8 items-start min-h-[540px] md:min-h-[600px]">
      <div className="lg:col-span-6 space-y-4">
        <p className="font-matter-semi-mono text-[11px] uppercase tracking-wider text-tx-tertiary">
          SIGNATURE ESTATES · FEATURED INVENTORY
        </p>
        <h3 className="font-season-mix text-2xl text-tx">Select a Project &amp; 45-Min Slot</h3>
        <div className="flex flex-col gap-3">
          {DEMO_INVENTORY.map((item, idx) => {
            const active = idx === projectIdx;
            return (
              <button
                key={item.project_id}
                type="button"
                onClick={() => setProjectIdx(idx)}
                className={`text-left p-4 rounded-2xl border transition-all cursor-pointer ${
                  active ? 'border-sr-indigo-500 bg-sr-indigo-50/40' : 'border-st-secondary bg-white hover:bg-sf-secondary'
                }`}
              >
                <div className="flex items-center justify-between gap-2 mb-1">
                  <span className="font-matter font-semibold text-sm text-tx">{item.name}</span>
                  <span className="font-matter-semi-mono text-[11px] px-2 py-0.5 rounded-full bg-white border border-st-secondary text-tx-secondary">
                    {item.locality}
                  </span>
                </div>
                <p className="font-matter text-xs text-tx-secondary">
                  {item.asset_category} · {item.area_range_sqft} · {item.price_band_inr}
                </p>
              </button>
            );
          })}
        </div>
      </div>

      <form onSubmit={handleBook} className="lg:col-span-6 rounded-2xl border border-st-secondary bg-[#fbfcfe] p-6 space-y-4">
        <div className="flex items-center justify-between">
          <span className="font-matter font-medium text-sm text-tx">Available Slots (10:00 – 18:00 IST)</span>
          <span className="font-matter-semi-mono text-[11px] text-sr-indigo-800">POST /api/v1/bookings</span>
        </div>

        <div className="grid grid-cols-3 gap-2">
          {slots.map((slot) => (
            <button
              key={slot}
              type="button"
              onClick={() => setSelectedSlot(slot)}
              className={`py-2 rounded-xl border text-xs font-matter font-medium cursor-pointer transition-colors ${
                selectedSlot === slot
                  ? 'bg-sr-indigo-600 text-white border-sr-indigo-600'
                  : 'bg-white text-tx border-st-secondary hover:bg-sf-secondary'
              }`}
            >
              {slot} IST
            </button>
          ))}
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label className="block font-matter text-xs text-tx-secondary mb-1">Prospect Name</label>
            <input
              type="text"
              required
              value={callerName}
              onChange={(e) => setCallerName(e.target.value)}
              className="w-full h-10 px-3 rounded-xl border border-st bg-white text-sm text-tx"
            />
          </div>
          <div>
            <label className="block font-matter text-xs text-tx-secondary mb-1">Phone (E.164)</label>
            <input
              type="text"
              required
              value={callerPhone}
              onChange={(e) => setCallerPhone(e.target.value)}
              className="w-full h-10 px-3 rounded-xl border border-st bg-white text-sm text-tx"
            />
          </div>
        </div>

        <GlowButton type="submit" variant="primary" className="w-full">
          {submitting ? 'Booking slot...' : `Confirm ${project.name} at ${selectedSlot} IST`}
        </GlowButton>

        {statusMsg && (
          <div className="rounded-xl bg-emerald-50 border border-emerald-200 px-3.5 py-2.5 text-xs font-matter text-emerald-900">
            {statusMsg}
          </div>
        )}
      </form>
    </div>
  );
}

/* ==================== TAB 5: CALL-TO-CRM SPLIT INSPECTOR ==================== */
function CallToCrmPanel() {
  const [selectedExIdx, setSelectedExIdx] = useState(0);
  const [sliderPercent, setSliderPercent] = useState(46);
  const [isDragging, setIsDragging] = useState(false);

  const example = PARSE_EXAMPLES[selectedExIdx];

  const updateSliderFromPointer = (clientX: number, container: HTMLElement) => {
    const rect = container.getBoundingClientRect();
    const pct = Math.min(88, Math.max(12, ((clientX - rect.left) / rect.width) * 100));
    setSliderPercent(Math.round(pct));
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 min-h-[540px] md:min-h-[600px]">
      <div className="lg:col-span-8 border-b lg:border-b-0 lg:border-r border-st-secondary p-4 md:p-6 flex items-center justify-center bg-[#f8f9fc]">
        <div
          className="relative w-full h-[460px] md:h-[520px] rounded-xl overflow-hidden border border-st-secondary bg-white shadow-sm select-none cursor-ew-resize"
          onMouseDown={() => setIsDragging(true)}
          onMouseUp={() => setIsDragging(false)}
          onMouseLeave={() => setIsDragging(false)}
          onMouseMove={(e) => {
            if (isDragging) updateSliderFromPointer(e.clientX, e.currentTarget);
          }}
        >
          {/* Base: Structured CRM Output */}
          <div className="w-full h-full overflow-auto p-6 bg-white">
            <div className="flex items-center justify-between pb-3 border-b border-st-secondary mb-4">
              <span className="font-matter font-medium text-sm text-tx">Structured Lead + Calendar Sync</span>
              <span className="px-2.5 py-1 rounded-full bg-white border border-st text-xs font-matter text-tx-secondary shadow-xs">
                CRM + Calendar Output
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs font-matter">
              <div className="p-3 rounded-xl bg-sf-secondary border border-st-secondary">
                <span className="text-tx-tertiary block">Caller</span>
                <span className="font-semibold text-tx">{example.crmPayload.caller_name} ({example.crmPayload.caller_phone})</span>
              </div>
              <div className="p-3 rounded-xl bg-sf-secondary border border-st-secondary">
                <span className="text-tx-tertiary block">Qualification Result</span>
                <span className={`font-semibold ${example.crmPayload.qualified ? 'text-emerald-700' : 'text-amber-700'}`}>
                  {example.crmPayload.qualified ? 'Qualified Lead' : 'Escalated to RM'} · {example.crmPayload.budget_inr}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-sf-secondary border border-st-secondary">
                <span className="text-tx-tertiary block">Locality &amp; Category</span>
                <span className="font-semibold text-tx">{example.crmPayload.locality_or_area}</span>
              </div>
              <div className="p-3 rounded-xl bg-sf-secondary border border-st-secondary">
                <span className="text-tx-tertiary block">Calendar Status</span>
                <span className="font-semibold text-sr-indigo-800">{example.crmPayload.calendar_status}</span>
              </div>
            </div>
            <div className="mt-4 p-4 rounded-xl bg-gradient-to-br from-[#f6f8fe] to-[#fdf7f2] border border-sr-indigo-100 space-y-3 text-xs font-matter">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-tx">Scheduled Visit Window</span>
                <span className="px-2.5 py-0.5 rounded-full bg-white border border-st-secondary font-medium text-sr-indigo-800">
                  {example.crmPayload.booked_slot}
                </span>
              </div>
              <div className="space-y-1.5 pt-2 border-t border-st-secondary/80">
                <p className="text-[11px] uppercase tracking-wider text-tx-tertiary font-matter-semi-mono">
                  Automatic Follow-Ups Dispatched
                </p>
                {example.crmPayload.notifications.map((note) => (
                  <div key={note} className="flex items-center gap-2 text-tx-secondary">
                    <span className="text-emerald-600 font-bold">✓</span>
                    <span>{note}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Overlay: Clipped Raw Call Transcript */}
          <div
            className="absolute inset-0 pointer-events-none bg-[#fdf8f3] border-r-2 border-sr-indigo-500 p-6 overflow-hidden"
            style={{ clipPath: `inset(0 ${100 - sliderPercent}% 0 0)` }}
          >
            <div className="flex items-center justify-between pb-3 border-b border-st-secondary mb-4">
              <span className="px-2.5 py-1 rounded-full bg-white/95 border border-st text-xs font-matter text-tx shadow-xs">
                Raw Voice Transcript ({example.language})
              </span>
            </div>
            <pre className="whitespace-pre-wrap font-matter text-sm leading-loose text-tx">
              {example.rawTranscript}
            </pre>
          </div>

          <div
            className="absolute top-0 bottom-0 w-0.5 bg-sr-indigo-500 z-20 pointer-events-none"
            style={{ left: `${sliderPercent}%` }}
          >
            <div className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 w-8 h-8 rounded-full bg-sr-indigo-500 text-white shadow-md flex items-center justify-center text-xs font-bold">
              ↔
            </div>
          </div>
        </div>
      </div>

      <div className="lg:col-span-4 p-6 flex flex-col justify-between gap-6">
        <div>
          <p className="font-matter-semi-mono text-[11px] uppercase tracking-wider text-tx-tertiary mb-3">
            Drag divider to compare raw call vs. synced CRM record
          </p>
          <div className="flex flex-col gap-2.5">
            {PARSE_EXAMPLES.map((ex, idx) => {
              const active = idx === selectedExIdx;
              return (
                <button
                  key={ex.id}
                  type="button"
                  onClick={() => setSelectedExIdx(idx)}
                  className={`flex items-center justify-between p-3.5 rounded-xl border text-left transition-all cursor-pointer ${
                    active
                      ? 'border-sr-indigo-400 bg-sr-indigo-50/40 shadow-xs'
                      : 'border-st-secondary bg-white hover:bg-sf-secondary'
                  }`}
                >
                  <div>
                    <p className="font-matter font-medium text-sm text-tx">{ex.label}</p>
                    <p className="font-matter text-xs text-tx-tertiary">{ex.language}</p>
                  </div>
                  <span className="font-matter-semi-mono text-[11px] text-tx-secondary">
                    {ex.crmPayload.qualified ? 'Booked' : 'RM Queue'}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="p-3.5 rounded-xl bg-sf-secondary border border-st-secondary text-xs font-matter text-tx-secondary">
          Notifications: {example.crmPayload.notifications.join(' · ')}
        </div>
      </div>
    </div>
  );
}
