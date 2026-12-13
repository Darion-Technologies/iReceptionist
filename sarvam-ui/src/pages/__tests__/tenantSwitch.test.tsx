import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { Link, MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { AppRoutes } from '../../App';
import * as api from '../../lib/api';
import { AdminPortalPage } from '../AdminPortalPage';

vi.mock('../../components/DashboardShell', () => ({
  DashboardShell: ({ children }: React.PropsWithChildren) => children,
}));
vi.mock('../../context/AuthContext', () => ({ useAuth: () => ({ authMe: null }) }));
vi.mock('../../components/portal/ClientTeamPanel', () => ({
  ClientTeamPanel: ({lastInviteUrl, onCreateInvite}: {lastInviteUrl:string; onCreateInvite:React.FormEventHandler}) =>
    <form onSubmit={onCreateInvite}><button>Invite</button>{lastInviteUrl}</form>,
}));
vi.mock('../../components/portal/ClientBillingPanel', () => ({
  ClientBillingPanel: ({subEmail, onSubEmailChange}: {subEmail:string; onSubEmailChange:(email:string)=>void}) =>
    <input aria-label="Billing" value={subEmail} onChange={e=>onSubEmailChange(e.target.value)} />,
}));

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

function deferred<T>() {
  let resolve!: (v:T)=>void;
  let reject!: (error:Error)=>void;
  const promise = new Promise<T>((yes,no)=>{resolve=yes;reject=no;});
  return {promise,resolve,reject};
}

it('clears the editor on switch and failure and ignores reversed responses', async () => {
  const alpha = {client_id:'alpha'};
  const beta = {client_id:'beta'};
  const late = deferred<typeof beta>();
  const failed = deferred<typeof beta>();
  const responses = [alpha, failed.promise, late.promise, alpha, beta];
  const fetch = vi.spyOn(api,'apiFetch').mockImplementation(async (url, init) => {
    if (url.endsWith('/overview')) return {...api.createEmptyAdminOverview(), clients:[alpha,beta], active_client_id:'alpha'};
    if (url.endsWith('/config') && !init?.method) return responses.shift();
    return [];
  });
  render(<MemoryRouter initialEntries={['/admin?section=config']}><AdminPortalPage/></MemoryRouter>);
  const editor = screen.getByLabelText('Client Configuration Editor');
  const save = screen.getByText('Save Config');
  await waitFor(()=>expect(editor).toHaveValue(JSON.stringify(alpha,null,2)));
  const choose = (id:string) => fireEvent.click(screen.getByRole('button',{name:new RegExp(id+'.yaml')}));
  choose('beta');
  expect(editor).toHaveValue('');
  expect(save).toBeDisabled();
  await act(async ()=>failed.reject(new Error('Load failed')));
  expect(editor).toBeDisabled();
  choose('beta');
  choose('alpha');
  await act(async ()=>late.resolve(beta));
  expect(editor).toHaveValue(JSON.stringify(alpha,null,2));
  choose('beta');
  await waitFor(()=>expect(editor).toHaveValue(JSON.stringify(beta,null,2)));
  fireEvent.click(save);
  expect(fetch).toHaveBeenCalledWith('/api/v1/clients/beta/config',{method:'PUT',body:JSON.stringify(beta)});
});

it.each(['team','usage'])('isolates pending invites and billing drafts on %s switches', async section => {
  const invite = deferred<{invite_url:string}>();
  vi.spyOn(api,'apiFetch').mockImplementation(async url => {
    if (url.endsWith('/dashboard')) return api.createEmptyDashboard(url.split('/')[4]);
    if (url.endsWith('/invites')) return invite.promise;
    return [];
  });
  render(<MemoryRouter initialEntries={['/client/alpha?section='+section]}>
    <Link to={'/client/beta?section='+section}>Switch</Link><AppRoutes/>
  </MemoryRouter>);
  if (section==='team') fireEvent.click(await screen.findByText('Invite'));
  else fireEvent.change(await screen.findByLabelText('Billing'),{target:{value:'alpha@example.org'}});
  fireEvent.click(screen.getByText('Switch'));
  await act(async ()=>invite.resolve({invite_url:'/alpha-only'}));
  if (section==='team') expect(screen.queryByText(/alpha-only/)).toBeNull();
  else expect(screen.getByLabelText('Billing')).toHaveValue('');
});

it.each(['older','deleted','inaccessible'])('resolves only the explicit %s call', async id => {
  const latest = {id:'new',client_id:'alpha',caller_number:'12345',started_at:new Date().toISOString(),status:'completed',room_name:'room',called_did:'',telephony_provider:'test'};
  const fetch = vi.spyOn(api,'apiFetch').mockImplementation(async url => {
    if (url.endsWith('/dashboard')) return {...api.createEmptyDashboard('alpha'),calls:[latest]};
    if (url.includes('/calls?')) return [latest];
    if (url.includes('/calls/'+id+'?')) {
      if (id==='deleted') throw new Error('Not found');
      return {...latest,id,client_id:id==='older'?'alpha':'beta',metadata:{recording_error:true}};
    }
    return [];
  });
  render(<MemoryRouter initialEntries={['/client/alpha?section=calls&call='+id]}><AppRoutes/></MemoryRouter>);
  if (id==='older') {
    expect(await screen.findByText(/recording could not be saved/i)).toBeInTheDocument();
    await waitFor(()=>expect(fetch.mock.calls.some(([url])=>url.endsWith('/older/transcript'))).toBe(true));
  } else {
    expect(await screen.findByText(/requested call is unavailable/i)).toBeInTheDocument();
    expect(fetch.mock.calls.some(([url])=>url.endsWith('/transcript'))).toBe(false);
  }
  expect(fetch.mock.calls.some(([url])=>url.endsWith('/new/transcript'))).toBe(false);
});
