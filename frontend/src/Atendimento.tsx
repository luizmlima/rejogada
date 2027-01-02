import {useEffect,useRef,useState} from 'react';
import {Mark,Wordmark} from './icons';
import {Notice} from './Feedback';
import {newOrderToken,readSaved} from './checkout.mjs';
import {historyDetails} from './library.mjs';
import {NO_SITE,browserStorage,siteConfig} from './site.mjs';
import {kinds,openTicket,orderFromHash,readTicket,saveProtocol,savedProtocols,type Ticket} from './atendimento.mjs';

type Entry={token:string;court:string;id:string};
const day=(value:string)=>new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Fortaleza',dateStyle:'short',timeStyle:'short'}).format(new Date(value));
function purchases():Entry[]{try{return readSaved(localStorage).filter((e:{id:string|null})=>e.id);}catch{return [];}}

/** Questions, complaints and cancellations, without an account or a contact address. */
export default function Atendimento(){
 const [orders]=useState(purchases),linked=orderFromHash(window.location.hash);
 const [order,setOrder]=useState(orders.some(o=>o.id===linked)?linked:''),[kind,setKind]=useState(linked?'reclamacao':'duvida');
 const [message,setMessage]=useState(''),[protocol,setProtocol]=useState('');
 const [tickets,setTickets]=useState<Ticket[]>([]),[fresh,setFresh]=useState(''),[kept,setKept]=useState(true);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[searchError,setSearchError]=useState('');
 const [instagram,setInstagram]=useState(NO_SITE.instagram);
 const key=useRef(newOrderToken()),done=useRef<HTMLHeadingElement>(null);
 const show=(ticket:Ticket)=>setTickets(list=>[ticket,...list.filter(t=>t.protocol!==ticket.protocol)]);
 useEffect(()=>{document.title='Atendimento | Rejogada';siteConfig().then(s=>setInstagram(s.instagram)).catch(()=>{});
  void Promise.allSettled(savedProtocols(browserStorage('localStorage')).map(p=>readTicket(p))).then(found=>setTickets(list=>[...list,...found.flatMap(f=>f.status==='fulfilled'&&!list.some(t=>t.protocol===f.value.protocol)?[f.value]:[])]));},[]);
 useEffect(()=>{if(fresh)done.current?.focus();},[fresh]);
 async function submit(){
  if(busy||!message.trim())return;setBusy(true);setError('');
  try{const ticket=await openTicket({key:key.current,kind,message:message.trim()},orders.find(o=>o.id===order)??null);
   setKept(saveProtocol(browserStorage('localStorage'),ticket.protocol));show(ticket);setFresh(ticket.protocol);setMessage('');key.current=newOrderToken();}
  catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 async function search(){
  if(busy||!protocol.trim())return;setBusy(true);setSearchError('');
  try{const ticket=await readTicket(protocol);saveProtocol(browserStorage('localStorage'),ticket.protocol);show(ticket);setProtocol('');}
  catch(e){setSearchError((e as Error).message);}finally{setBusy(false);}
 }
 return <div className="servicePage"><header className="topbar"><a className="brand" href="/" aria-label="Rejogada, início"><Mark/><Wordmark/></a></header>
  <main className="service"><h1>Atendimento</h1>
   {fresh?<div role="status"><h2 tabIndex={-1} ref={done}>Recebemos sua solicitação</h2><p>Protocolo <strong>{fresh}</strong>. A resposta aparece nesta página em até 5 dias.{kept?'':' Anote o protocolo: este navegador não conseguiu guardar.'}</p><button type="button" className="quiet" onClick={()=>setFresh('')}>Fazer outra solicitação</button></div>
   :<form onSubmit={e=>{e.preventDefault();void submit();}}>
    <label>Assunto<select value={kind} disabled={busy} onChange={e=>setKind(e.target.value)}>{kinds.map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>
    {orders.length>0&&<label>Compra<select value={order} disabled={busy} onChange={e=>setOrder(e.target.value)}><option value="">Nenhuma em especial</option>{orders.map(o=><option key={o.id} value={o.id}>{o.court.replace('court0','Quadra ')} · {historyDetails(o).date} · {o.id.slice(0,8)}</option>)}</select></label>}
    <label>Mensagem<textarea required maxLength={1500} value={message} disabled={busy} onChange={e=>setMessage(e.target.value)}/></label>
    {kind==='cancelamento'&&<small>Você pode desistir em até 7 dias após o pagamento, sem dar o motivo. Uma pessoa confere o pedido e faz o reembolso por Pix.</small>}
    {kind==='privacidade'&&<small>Para retirar um trecho, informe a quadra, o dia e o horário. Não é preciso ter comprado.</small>}
    {!order&&kind!=='privacidade'&&<small>Se já comprou, informe o número do pedido ou a quadra e o horário.</small>}
    {error&&<Notice kind="error">{error}</Notice>}
    <button type="submit" className="primary" disabled={busy||!message.trim()}>{busy?'Enviando…':'Enviar'}</button>
   </form>}
   {tickets.length>0&&<section aria-label="Suas solicitações"><h2>Suas solicitações</h2><ul className="requestList">{tickets.map(t=><li key={t.protocol}><strong>{kinds.find(k=>k[0]===t.kind)?.[1]??'Solicitação'}</strong><small>{day(t.created_at)} · protocolo {t.protocol}</small><p>{t.message}</p>{t.answer?<p className="reply"><small>Resposta de {day(t.answered_at!)}</small>{'\n'}{t.answer}</p>:<small>Aguardando resposta</small>}</li>)}</ul></section>}
   <details className="fold"><summary>Consultar por protocolo</summary><form onSubmit={e=>{e.preventDefault();void search();}}><label>Protocolo<input value={protocol} maxLength={20} autoCapitalize="characters" autoComplete="off" spellCheck={false} placeholder="XXXX-XXXX-XXXX" onChange={e=>setProtocol(e.target.value)}/></label>{searchError&&<Notice kind="error">{searchError}</Notice>}<button type="submit" disabled={busy||!protocol.trim()}>Consultar</button></form></details>
   <p><a href="/termos" target="_blank">Termos</a> · <a href="/privacidade" target="_blank">Privacidade</a>{instagram&&<> · <a href={instagram} target="_blank" rel="noopener noreferrer">Instagram</a></>}</p>
  </main></div>;
}
