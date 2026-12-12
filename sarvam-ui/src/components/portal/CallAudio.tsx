import { useEffect, useRef, useState, type RefObject } from 'react';
import { apiFetch } from '../../lib/api';

type Access = {url?: string; started: number; downloads: boolean};
const button = 'min-h-9 rounded-lg border border-portal-border bg-white px-3 text-sm font-medium hover:bg-portal-bg';
export function CallAudio({id, player, onTime}: {
  id: string; player: RefObject<HTMLAudioElement | null>; onTime: (seconds: number | null) => void;
}) {
  const [access, setAccess] = useState<Access>();
  const [message, setMessage] = useState('');
  const [loading, setLoading] = useState(false);
  const [peaks, setPeaks] = useState<number[]>([]);
  const [position, setPosition] = useState(0);
  const [channel, setChannel] = useState('Both');
  const graph = useRef<{context: AudioContext; gains: GainNode[]} | null>(null);
  const endpoint = '/api/v1/calls/' + encodeURIComponent(id) + '/recording';
  useEffect(() => () => { void graph.current?.context.close(); }, []);
  async function load(download = false) {
    setLoading(true);
    setMessage('');
    try {
      const result = await apiFetch<Access>(endpoint + (download ? '?download=true' : ''));
      if (!result.url) {setMessage('Audio unavailable. Recent calls can take a few minutes to process.'); return;}
      if (download) {window.location.assign(result.url); return;}
      setAccess(result);
      onTime(result.started);
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Audio unavailable'); }
    finally { setLoading(false); }
  }
  async function analyze() {
    if (!access?.url || !player.current) return;
    const element = player.current;
    try {
      const context = new AudioContext();
      const response = await fetch(access.url);
      if (!response.ok) throw new Error();
      const audio = await context.decodeAudioData(await response.arrayBuffer());
      if (player.current !== element) {await context.close(); return;}
      const channels = Array.from({length: audio.numberOfChannels}, (_, i) => audio.getChannelData(i));
      setPeaks(Array.from({length: 120}, (_, i) => {
        let peak = 0;
        for (let j = Math.floor(i * audio.length / 120); j < (i + 1) * audio.length / 120; j += 32)
          for (const samples of channels) peak = Math.max(peak, Math.abs(samples[j] || 0));
        return peak;
      }));
      if (channels.length !== 2) {await context.close(); return;}
      await context.resume();
      const splitter = context.createChannelSplitter(2);
      context.createMediaElementSource(element).connect(splitter);
      const gains = [0, 1].map(i => {
        const gain = context.createGain();
        splitter.connect(gain, i);
        gain.connect(context.destination);
        return gain;
      });
      graph.current = {context, gains};
      setChannel('Both');
    } catch {setMessage('Channel controls need a compatible browser and bucket CORS settings.');}
  }
  return <section className="rounded-xl border border-portal-border bg-portal-surface p-3 text-sm">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="font-semibold">Call recording</h3>
      {!access?.url && <button className={button} disabled={loading} onClick={() => load()}>{loading ? 'Checking…' : 'Load recording'}</button>}
      {access?.downloads && <button className={button} onClick={() => load(true)}>Download</button>}
    </div>
    {access?.url && <>
      {!!peaks.length && <div className="mt-3 flex h-14 items-center gap-px" aria-label="Recording waveform">
        {peaks.map((peak,i) => <button key={i} aria-label={'Seek to ' + Math.round(i/1.2) + '%'} tabIndex={-1}
          className={'flex-1 rounded-full ' + (i / 120 <= position ? 'bg-sr-indigo-700' : 'bg-neutral-400')}
          style={{height: Math.max(4,Math.sqrt(peak)*100)+'%'}}
          onClick={() => {if(player.current) player.current.currentTime = i*player.current.duration/120;}} />)}
      </div>}
      <audio ref={player} className="my-2 w-full" controls controlsList="nodownload" preload="metadata" src={access.url}
        crossOrigin="anonymous"
        onError={() => {setMessage('Playback failed. Check audio support or reload the recording.');setAccess(undefined);setPeaks([]);onTime(null);void graph.current?.context.close();graph.current=null;}}
        onTimeUpdate={e => {const a=e.currentTarget;setPosition(a.currentTime/a.duration);onTime(access.started+a.currentTime);}} />
      <div className="flex flex-wrap items-center gap-2">
        {[-10,10].map(n => <button key={n} className={button} onClick={() => {if(player.current) player.current.currentTime=Math.max(0,player.current.currentTime+n);}}>{n>0?'+':''}{n}s</button>)}
        <select className={button} aria-label="Playback speed" defaultValue="1" onChange={e => {if(player.current)player.current.playbackRate=Number(e.target.value);}}>
          {[0.75,1,1.25,1.5,2].map(n => <option key={n} value={n}>{n}×</option>)}
        </select>
        {!peaks.length && <button className={button} onClick={analyze}>Load waveform</button>}
        {graph.current && <select className={button} value={channel} aria-label="Audio channel" onChange={e => {
          const selected=e.target.value; setChannel(selected);
          graph.current?.gains.forEach((gain,i) => {gain.gain.value = selected==='Both' || selected===['Caller','Agent'][i] ? 1 : 0;});
        }}>{['Both','Caller','Agent'].map(v => <option key={v}>{v}</option>)}</select>}
      </div>
    </>}
    {message && <p role="status" className="mt-2 text-tx-secondary">{message}</p>}
  </section>;
}
