import { useEffect, useState } from 'react';
import { apiFetch } from '../../lib/api';

const destinations: Record<string, string> = {
  off: '', webhook: 'HTTPS endpoint for custom CRM, Make, Zapier or n8n',
  hubspot: 'Unique phone property API name', zoho: 'API region suffix, such as in or com',
  'sell.do': '', leadsquared: 'Regional API hostname ending in .leadsquared.com', sheets: 'Google spreadsheet ID',
};
type Config = {provider:string;destination:string;mapping:Record<string,string>;archive:boolean;retention:number;downloads:boolean};
type State = {config:Config;recording_failures?:number;low_disk?:boolean|null;counts:Record<string,number>;previous_counts?:Record<string,number>;cloud:boolean;bucket:boolean;inbound:boolean};
const input='mt-1 block min-h-10 w-full rounded-lg border border-portal-border-strong bg-white px-3 text-tx';
const button='min-h-10 rounded-lg border border-portal-border-strong px-4 font-medium hover:bg-portal-bg disabled:opacity-50';
export function CallConnections({clientId}:{clientId:string}) {
  const path='/api/v1/clients/'+encodeURIComponent(clientId)+'/call-connections';
  const [data,setData]=useState<State>();
  const [message,setMessage]=useState('');
  const [busy,setBusy]=useState(false);
  const [provider,setProvider]=useState('off');
  const [version,setVersion]=useState(0);
  useEffect(()=>{
    let current=true;
    apiFetch<State>(path).then(d=>{if(current){setData(d);setProvider(d.config.provider);}}).catch(e=>{if(current)setMessage(e.message);});
    return ()=>{current=false;};
  },[path,version]);
  async function run(action:string, body?:object){
    setBusy(true);
    try{
      const result=await apiFetch<{queued?:number}>(path+action,{method:action==='/recording'?'PATCH':body?'PUT':'POST',body:body?JSON.stringify(body):undefined});
      setMessage(body?'Settings saved.':action==='/test'?'Synthetic webhook delivered.':String(result.queued)+' calls queued.');
      setVersion(v=>v+1);
    }catch(e){setMessage(e instanceof Error?e.message:'Request failed.');}
    finally{setBusy(false);}
  }
  const c=data?.config;
  return <section className="mb-5 rounded-xl border border-portal-border bg-white p-5 text-sm text-tx">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="text-lg font-semibold">CRM and call recordings</h2>
      {data && <button className={button} onClick={()=>setVersion(v=>v+1)}>Refresh status</button>}
    </div>
    <details className="mt-3 rounded-lg border border-portal-border bg-portal-surface p-3">
      <summary className="cursor-pointer font-medium">Preview a sample CRM handoff</summary>
      <p className="my-2 text-tx-secondary">Synthetic data only. No account required and nothing is sent.</p>
      <dl className="grid grid-cols-2 gap-2">
        {Object.entries({name:'Sample caller',phone:'+12025550100',location:'Mokila',budget:'7000000',language:'te-IN',summary:'Asked for a plot in Mokila and requested a callback tomorrow.'}).map(([key,value])=>
          <div className="contents" key={key}><dt className="font-medium">{data?.config.mapping[key] || key}</dt><dd>{value}</dd></div>)}
      </dl>
    </details>
    {message && <p className="mt-2 text-tx-secondary" role="status">{message}</p>}
    {data && c && <>
      <div className="my-4 flex flex-wrap gap-4 rounded-lg bg-portal-surface p-3 tabular-nums">
        {['sent','queued','sending','failed','skipped'].map(s=><span key={s} className="capitalize">{s} <b>{data.counts[s]||0}</b></span>)}
        {!!data.counts.failed && <button disabled={busy} type="button" className="underline" onClick={()=>run('/retry')}>Retry failed calls</button>}
        {c.provider==='webhook' && <button disabled={busy} className="underline" onClick={()=>run('/test')}>Send synthetic test to saved webhook</button>}
      </div>
      {data.previous_counts && Object.keys(data.previous_counts).length > 0 && (
        <p className="mb-4 text-tx-secondary">
          Previous destinations · {data.previous_counts.queued || 0} queued · {data.previous_counts.sending || 0} sending · {data.previous_counts.skipped || 0} skipped · {data.previous_counts.failed || 0} failed.
          Pending calls will not be sent to the new destination.
        </p>
      )}
      <form key={version} onSubmit={e=>{
        e.preventDefault();
        const form=new FormData(e.currentTarget);
        try{
          const mapping=JSON.parse(String(form.get('mapping')||'{}'));
          void run('',{...Object.fromEntries(form),mapping,provider,archive:c.archive,downloads:c.downloads,retention:c.retention});
        }catch{setMessage('Enter a valid JSON field mapping.');}
      }}>
        <fieldset className="grid gap-4 md:grid-cols-2" disabled={busy}>
          <label>Send completed calls to
            <select className={input} value={provider} onChange={e=>setProvider(e.target.value)}>
              {Object.keys(destinations).map((key,i)=><option key={key} value={key}>{['Disconnected','Signed webhook','HubSpot','Zoho CRM','Sell.Do','LeadSquared','Google Sheets'][i]}</option>)}
            </select>
          </label>
          {destinations[provider] && <label key={provider}>{destinations[provider]}<input required name="destination" className={input} defaultValue={provider===c.provider?c.destination:''}/></label>}
          {provider!=='off' && <>
            <label key={'token'+provider}>{provider==='webhook'?'Signing secret (24+ characters)':provider==='leadsquared'?'Access key and secret separated by a colon':'Access token'}
              <input required name="token" type="password" autoComplete="new-password" className={input} placeholder="Re-enter on save"/></label>
            <label key={'map'+provider}>Field mapping (JSON)
              <textarea name="mapping" className={input} defaultValue={JSON.stringify(provider===c.provider?c.mapping:{})}/>
              <span className="text-xs text-tx-secondary">{'Example {"summary":"Description","budget":"Budget"}. Sheets uses key order.'}</span>
            </label>
          </>}
          <label>Inbound CRM key (32+ characters)
            <input name="inbound_key" type="password" minLength={32} required={data.inbound} autoComplete="new-password" className={input} placeholder={data.inbound?'Re-enter to keep inbound updates enabled':'Optional'} />
          </label>
          <p className="self-center text-tx-secondary">Changing the destination, credentials or mapping stops pending deliveries to the previous configuration.</p>
          <button className={button+' justify-self-end'}>Save connection settings</button>
        </fieldset>
      </form>
      <form key={'recording'+version} onSubmit={e=>{
        e.preventDefault();
        const form=new FormData(e.currentTarget);
        void run('/recording',{archive:form.has('archive'),downloads:form.has('downloads'),retention:Number(form.get('retention'))});
      }}>
        <fieldset className="mt-4 grid gap-4 md:grid-cols-2" disabled={busy}>
          <div className="md:col-span-2 border-t border-portal-border pt-4">
            <h3 className="font-semibold">Recording archive</h3>
            {!!data.recording_failures && <p role="alert" className="mt-2 text-amber-900">
              {data.recording_failures} {data.recording_failures === 1 ? 'recording' : 'recordings'} could not be saved. Review affected calls in Calls.
            </p>}
            {data.low_disk && <p role="alert" className="mt-2 text-amber-900">Low disk space. Local recording storage pauses below 1.5 GB free. Contact your administrator.</p>}
            {data.low_disk === null && <p role="status">Recording storage capacity is unavailable.</p>}
            <p className="mt-1 text-tx-secondary">{data.bucket?'Private S3':'Encrypted server storage'} · LiveKit historical import {data.cloud?'configured':'unavailable'}</p>
            {data.cloud && c.archive && <button type="button" className={button} onClick={()=>run('/import')}>Import eligible LiveKit calls from the last {Math.min(c.retention,30)} days</button>}
            <div className="mt-3 flex flex-wrap items-center gap-5">
              <label><input name="archive" type="checkbox" defaultChecked={c.archive}/> Archive and announce recording</label>
              <label><input name="downloads" type="checkbox" defaultChecked={c.downloads}/> Offer downloads to managers</label>
              <label>Keep for <input name="retention" type="number" min="1" max="365" required className="w-16 rounded border border-portal-border-strong p-1" defaultValue={c.retention}/> days</label>
            </div>
          </div>
          <p className="self-center text-tx-secondary">Enable only for calls authorized for recording. Recording changes keep pending CRM deliveries.</p>
          <button className={button+' justify-self-end'}>Save recording settings</button>
        </fieldset>
      </form>
    </>}
  </section>;
}
