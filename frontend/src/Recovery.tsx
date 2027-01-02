import {useEffect,useRef,useState} from 'react';
import DownloadFiles,{type DownloadFile} from './DownloadFiles';
import {Notice} from './Feedback';
import {validEmail} from './checkout.mjs';
import {friendlyError} from './feedback.mjs';
import {historyDetails} from './library.mjs';
import {browserStorage} from './site.mjs';
import {timeLeft} from './autoDownload.mjs';
import {createVisiblePolling} from './visiblePolling.mjs';
import {EMPTY,SEND_FAILED,closeRecovery,codeFailed,confirmCode,onlyDigits,readPending,recoveredFiles,recoveredOrders,requestCode,savePending} from './emailRecovery.mjs';

type Order={id:string;court:string;mode:string;status:string;ranges:{start:string;end:string}[];download_expires_at?:string|null;refund_state?:string};
type Pending={challenge:string;until:number;again:number};
const hour=new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Fortaleza',hour:'2-digit',minute:'2-digit',hourCycle:'h23'});
const text=(e:unknown,other:string)=>e instanceof Error&&'wait' in e?e.message:other;

function Purchase({order,onBusy}:{order:Order;onBusy:(busy:boolean)=>void}){
 const [files,setFiles]=useState<DownloadFile[]>([]),[error,setError]=useState('');
 const info=historyDetails({body:{ranges:order.ranges},id:order.id,lastStatus:order.status}),left=timeLeft(order.download_expires_at);
 const load=(signal?:AbortSignal):Promise<DownloadFile[]>=>recoveredFiles(order.id,signal);
 const get=()=>{setError('');load().then(setFiles).catch(e=>setError(friendlyError(e,'files')));};
 useEffect(()=>{if(order.status==='ready')get();},[order.id,order.status]);
 async function renew(file:DownloadFile,signal:AbortSignal){
  const updated=await load(signal),match=updated.find(f=>f.name===file.name&&f.size_bytes===file.size_bytes);
  if(!match)throw new Error('O arquivo mudou ou está indisponível.');
  if(!signal.aborted)setFiles(updated);return match.url;
 }
 return <li className="recovered">
  <p><strong>{order.court.replace('court0','Quadra ')} · {order.mode==='full_hour'?'Hora completa':info.count===1?'1 jogada':`${info.count} jogadas`}</strong><small>{info.date} · {info.duration}</small></p>
  {order.status==='ready'?<>
    {order.download_expires_at&&<p role="status">Baixe até {hour.format(new Date(order.download_expires_at))}{left?` (${left==='1 min'?'resta':'restam'} ${left})`:''}.</p>}
    {files.length>0&&<DownloadFiles orderId={order.id} files={files} onBusy={onBusy} renewFile={renew}/>}
    {error&&<Notice kind="error" onRetry={get}>{error}</Notice>}</>
   :order.status==='failed'?<p role="status">{order.refund_state==='confirmed'||order.refund_state==='simulated'?'Não foi possível preparar os vídeos. O valor foi reembolsado.':'Não foi possível preparar os vídeos. O reembolso está em verificação.'}</p>
   :<p className="waiting" role="status"><span className="lightSpinner" aria-hidden="true"/>{order.status==='paid'?'Na fila para preparar':'Preparando seus vídeos…'}</p>}
 </li>;
}

/** E-mail, code, purchases: one thing at a time, without an account. */
export default function Recovery({onBusy}:{onBusy:(busy:boolean)=>void}){
 const [email,setEmail]=useState(''),[code,setCode]=useState(''),[pending,setPending]=useState<Pending|null>(null),[orders,setOrders]=useState<Order[]|null>(null);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[now,setNow]=useState(()=>Date.now()),[blocked,setBlocked]=useState(0);
 const working=useRef(false),codeInput=useRef<HTMLInputElement>(null),title=useRef<HTMLHeadingElement>(null);
 const wait=Math.max(0,Math.ceil(((pending?.again??blocked)-now)/1000));
 const preparing=!!orders?.some(o=>o.status==='paid'||o.status==='processing');
 useEffect(()=>{let gone=false;const saved=readPending(browserStorage('sessionStorage'));
  if(saved==='open')recoveredOrders().then((found:Order[]|null)=>{if(gone)return;if(found)setOrders(found);else savePending(browserStorage('sessionStorage'),null);}).catch(()=>{});
  else if(saved)setPending(saved as Pending);
  return()=>{gone=true;};},[]);
 useEffect(()=>{if(!wait)return;const timer=window.setTimeout(()=>setNow(Date.now()),1000);return()=>clearTimeout(timer);},[wait,now]);
 // Sending happens apart: only a failure is worth saying.
 useEffect(()=>{if(!pending)return;const id=pending.challenge;
  const timers=[2000,9000,18000].map(ms=>window.setTimeout(()=>void codeFailed(id).then(failed=>{if(failed)setPending(p=>{if(p?.challenge!==id)return p;savePending(browserStorage('sessionStorage'),null);setError(SEND_FAILED);return null;});}),ms));
  codeInput.current?.focus();return()=>timers.forEach(clearTimeout);},[pending?.challenge]);
 useEffect(()=>{if(!orders)return;title.current?.focus();},[orders===null]);
 useEffect(()=>{if(!orders?.length)return;
  const polling=createVisiblePolling({interval:preparing?5000:60000,visible:()=>!document.hidden,poll:async signal=>{const next:Order[]|null=await recoveredOrders(signal);if(signal.aborted)return;if(next)setOrders(next);else{savePending(browserStorage('sessionStorage'),null);setOrders(null);setError('Por segurança, confirme seu e-mail novamente.');}}});
  const changed=()=>polling.visibilityChanged();document.addEventListener('visibilitychange',changed);polling.start();
  return()=>{document.removeEventListener('visibilitychange',changed);polling.stop();};},[!!orders?.length,preparing]);
 async function run(task:()=>Promise<void>,other:string){
  if(working.current)return;working.current=true;setBusy(true);setError('');
  try{await task();}catch(e){setError(text(e,other));const wait=(e as {wait?:number}).wait;if(wait){const until=Date.now()+wait*1000;setNow(Date.now());setBlocked(until);setPending(p=>p&&{...p,again:until});}}
  finally{working.current=false;setBusy(false);}
 }
 const send=()=>run(async()=>{const next=await requestCode(email);setNow(Date.now());setCode('');savePending(browserStorage('sessionStorage'),next);setPending(next);},SEND_FAILED);
 const confirm=(value:string)=>run(async()=>{if(!pending)return;
  try{const found:Order[]=await confirmCode(pending.challenge,value);savePending(browserStorage('sessionStorage'),'open');setPending(null);setCode('');setEmail('');setOrders(found);}
  catch(e){setCode('');codeInput.current?.focus();throw e;}},'Não foi possível confirmar o código. Tente novamente.');
 function restart(){savePending(browserStorage('sessionStorage'),null);setPending(null);setCode('');setError('');if(orders){setOrders(null);void closeRecovery();}}
 return <section className="recovery" data-open={!!(orders||pending)} aria-labelledby="recovery-title" aria-busy={busy}>
  <h3 id="recovery-title" tabIndex={-1} ref={title}>{orders?'Suas compras':'Recuperar compra'}</h3>
  {orders?<>
    {orders.length?<ul className="recoveredList">{orders.map(o=><Purchase key={o.id} order={o} onBusy={onBusy}/>)}</ul>
     :<div className="cartEmpty" role="status"><strong>Nenhum vídeo disponível</strong><p>{EMPTY}</p></div>}
    <button type="button" className="quiet" onClick={restart}>Usar outro e-mail</button></>
  :pending?<form onSubmit={e=>{e.preventDefault();void confirm(code);}}>
    <p>{email?<>Enviamos um código para <strong>{email.trim()}</strong>.</>:'Enviamos um código para o seu e-mail.'} Vale por 5 minutos.</p>
    <label>Código de 6 dígitos<input ref={codeInput} className="codeInput" type="text" inputMode="numeric" autoComplete="one-time-code" maxLength={11} value={code} disabled={busy} onChange={e=>{const value=onlyDigits(e.target.value);setCode(value);if(value.length===6&&code.length<6)void confirm(value);}}/></label>
    <button type="submit" className="primary" disabled={busy||code.length!==6}>{busy?'Confirmando…':'Confirmar'}</button>
    <div className="recoveryMore"><button type="button" className="quiet" disabled={busy||wait>0} onClick={()=>{if(validEmail(email))void send();else restart();}}>{wait?`Reenviar em ${wait} s`:'Reenviar código'}</button><button type="button" className="quiet" disabled={busy} onClick={restart}>Trocar e-mail</button></div>
    <small>Não chegou? Veja o spam e confira o e-mail digitado.</small></form>
  :<form onSubmit={e=>{e.preventDefault();void send();}}>
    <label>E-mail usado no pagamento<input type="email" autoComplete="email" maxLength={254} value={email} disabled={busy} onChange={e=>setEmail(e.target.value)} placeholder="seu@email.com"/></label>
    <button type="submit" disabled={busy||wait>0||!validEmail(email)}>{busy?'Enviando…':wait&&wait<=60?`Aguarde ${wait} s`:'Receber código'}</button></form>}
  {error&&<Notice kind="error">{error}</Notice>}
 </section>;
}
