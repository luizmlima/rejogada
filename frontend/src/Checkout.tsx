import {useEffect,useRef,useState,type ReactNode} from 'react';
import DownloadFiles,{type DownloadFile} from './DownloadFiles';
import {Notice,Skeleton} from './Feedback';
import {friendlyError} from './feedback.mjs';
import {readSaved,saveEntry,requestOrder,startPix,simulatePayment,requestFiles,reserveEntry,openOrder,paymentNotice,payBlock,STORAGE_KEY,type PaymentConfig} from './checkout.mjs';
import PixFields from './PixFields';
import ExtraTime from './ExtraTime';
import {Icon} from './icons';
import {tick} from './steps';
import Recovery from './Recovery';
import Support from './Support';
import AcceptedTerms,{type Acceptance} from './AcceptedTerms';
import {readPending} from './emailRecovery.mjs';
import {browserStorage,type Site} from './site.mjs';
import {codeFromHash,recoverOrder} from './orderRecovery.mjs';
import {historyDetails,rememberStatus} from './library.mjs';
import {createVisiblePolling} from './visiblePolling.mjs';
import {awaitDownload,downloadStates,orderToResume,timeLeft} from './autoDownload.mjs';

type Mode='replay'|'full_hour';
type Delivery='combined'|'individual'|'both';
type Quality='original'|'social';
type Body={mode:Mode;delivery:Delivery;quality?:Quality;ranges:{start:string;end:string}[]};
type Entry={token:string;court:string;body:Body;id:string|null;lastStatus?:string};
type Pix={reason?:'refused'|'not_created';state:string;expires_at?:string;qr_code?:string|null;qr_code_base64?:string|null};
type Order={acceptance?:Acceptance;payment_source?:string;refund_state?:string;refund_at?:string|null;quality?:Quality;pix?:Pix|null;id:string;court:string;mode:Mode;delivery:Delivery;price_cents:number;duration_seconds:number;status:string;download_expires_at?:string|null;payment_expires_at?:string|null};
type Props={court:string;mode:Mode;ranges:Body['ranges'];quote:{price_cents:number;duration_seconds:number}|null;held:boolean;revision:number;libraryRequest:number;payment:PaymentConfig|null;site:Site;wide:boolean;children:ReactNode;closeRequest:number;onOpen:(open:boolean,library:boolean)=>void;onShow:(replace?:boolean)=>void;onNew:(clear:boolean)=>void};
const money=(cents:number)=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100);
const labels:Record<Delivery,string>={combined:'Vídeo compilado',individual:'Vídeos individuais',both:'Receber ambos'};
const descriptions:Record<Delivery,string>={combined:'Todas as jogadas em um único arquivo.',individual:'Um arquivo para cada jogada.',both:'Vídeo compilado e arquivos separados.'};
const statuses:Record<string,string>={pending_payment:'Aguardando pagamento',paid:'Pagamento confirmado',processing:'Processando vídeos',ready:'Disponível para download',failed:'Falha no processamento',expired:'Pedido expirado'};
/** Unlocking the phone, coming back to the page or recovering the connection. */
function onReturn(changed:()=>void){
 document.addEventListener('visibilitychange',changed);window.addEventListener('online',changed);window.addEventListener('pageshow',changed);
 return()=>{document.removeEventListener('visibilitychange',changed);window.removeEventListener('online',changed);window.removeEventListener('pageshow',changed);};
}
/** Said once, right before the button that pays. */
const deadline=<p className="deadlineNote">Seus vídeos ficarão disponíveis para download por 2 horas após estarem prontos.</p>;
class StorageFailure extends Error{cause:unknown;constructor(cause:unknown){super('storage');this.cause=cause;}}
export default function Checkout({court,mode,ranges,quote,held,revision,libraryRequest,closeRequest,payment,site,wide,children,onOpen,onShow,onNew}:Props){
 const [entries,setEntries]=useState<Entry[]>([]),[active,setActive]=useState<Entry|null>(null),[order,setOrder]=useState<Order|null>(null),[delivery,setDelivery]=useState<Delivery>('combined'),[busy,setBusy]=useState(false),[error,setError]=useState(''),[storageOk,setStorageOk]=useState(false),[showHistory,setShowHistory]=useState(false);
 const [quality,setQuality]=useState<Quality>('original');
 const [recoveryMessage,setRecoveryMessage]=useState('');
 const testEnabled=!!payment?.test_payments,pixLive=!!payment?.pix_production,pixEnabled=pixLive||!!payment?.pix_sandbox;
 const [email,setEmail]=useState(''),[agreed,setAgreed]=useState(false),[paidWith,setPaidWith]=useState('');
 useEffect(()=>{setEmail('');setAgreed(false);setPaidWith('');},[active?.token]);
 const [loadingLinks,setLoadingLinks]=useState(false),[transferring,setTransferring]=useState(false);
 const downloading=loadingLinks||transferring;
 const expiryLabel=order?.download_expires_at?new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Fortaleza',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(order.download_expires_at)):null;
 const left=timeLeft(order?.download_expires_at);
 const paymentExpiry=order?.pix?.expires_at??order?.payment_expires_at;
 const paymentExpiryLabel=paymentExpiry?new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Fortaleza',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(paymentExpiry)):null;
 const [files,setFiles]=useState<DownloadFile[]>([]);
 const inFlight=useRef(false),creating=useRef(false),filesInFlight=useRef(false);
 const [copied,setCopied]=useState(false);
 // With Pix, submitting is the purchase itself: the order exists only from then on.
 const canSubmit=!!quote&&!held&&ranges.length>0&&!busy&&storageOk&&!active&&!payBlock(payment,quote.price_cents,email,agreed);
 const open=!!active||showHistory;
 useEffect(()=>{onOpen(open,showHistory);},[open,showHistory,onOpen]);
 useEffect(()=>{if(closeRequest)setShowHistory(false);},[closeRequest]);
 useEffect(()=>{if(!copied)return;const timer=window.setTimeout(()=>setCopied(false),4000);return()=>window.clearTimeout(timer);},[copied]);
 const previousRevision=useRef(revision);
 // Changing the selection returns to checkout; saved orders remain in history.
 useEffect(()=>{
   if(previousRevision.current===revision||busy||downloading)return;
   previousRevision.current=revision;setShowHistory(false);
   if(active){setActive(null);setOrder(null);setFiles([]);setError('');}
 },[revision,busy,downloading,active]);
 useEffect(()=>{setFiles([]);},[active?.id]);
 useEffect(()=>{if(order&&order.status!=='ready')setFiles([]);},[order?.status]);
 useEffect(()=>{if(libraryRequest){setShowHistory(true);onShow();}},[libraryRequest,onShow]);
 // Keep only the last server-confirmed status. The actual order is always rechecked on open.
 useEffect(()=>{if(!active?.id||order?.id!==active.id)return;const token=active.token;const write=()=>{const saved=readSaved(localStorage);const next=rememberStatus(saved,token,order);if(next!==saved){localStorage.setItem(STORAGE_KEY,JSON.stringify(next));setEntries(next);}};void Promise.resolve().then(()=>typeof navigator.locks?.request==='function'?navigator.locks.request('arena-replay-order-reserve',write):write()).catch(()=>{});},[active?.id,active?.token,order?.id,order?.status]);
 useEffect(()=>{if(order&&['pending_payment','paid','processing'].includes(order.status))try{awaitDownload(localStorage,order.id);}catch{/* storage blocked: the button remains */}},[order?.id,order?.status]);
 useEffect(()=>{if(active?.id&&order?.id===active.id&&order.status==='ready')void getFiles(active);},[active?.id,order?.id,order?.status]);
 useEffect(()=>{
   if(!active?.id||!order||(!['pending_payment','paid','processing','ready'].includes(order.status)&&!(order.status==='failed'&&['queued','submitted'].includes(order.refund_state??'')))||downloading)return;
   const polling=createVisiblePolling({
     interval:order.status==='pending_payment'&&pixEnabled?5000:order.status==='ready'||order.status==='failed'?60000:order.status==='pending_payment'?15000:5000,
     visible:()=>!document.hidden,
     poll:async signal=>{if(inFlight.current)return;const next:Order=await requestOrder(active,(path,init)=>fetch(path,{...init,signal}));if(!signal.aborted)setOrder(current=>current?.id===next.id?next:current);}
   });
   const changed=()=>polling.visibilityChanged();
   const stopListening=onReturn(changed);polling.start();
   return()=>{stopListening();polling.stop();};
 },[active?.id,order?.status,order?.refund_state,downloading,pixEnabled]);
 // A saved order that could not be read is read again as soon as the connection returns.
 useEffect(()=>{if(!active?.id||order||busy||!error)return;return onReturn(()=>{if(!document.hidden&&navigator.onLine)void load(active);});},[active,order,busy,error]);
 async function pay(entry:Entry){
   if(inFlight.current||!testEnabled||!order||payBlock(payment,order.price_cents,email,agreed))return;inFlight.current=true;setBusy(true);setError('');
   try{const next:Order=await simulatePayment(entry,fetch,email.trim(),payment?.documents??null);setPaidWith(email.trim());setOrder(next);}
   catch(e){setError(friendlyError(e,'payment'));}
   finally{inFlight.current=false;setBusy(false);}
 }
 // The server accepts one charge per order; repeating this never creates another.
 async function requestPix(entry:Entry,buyer:string){
   try{setOrder(await startPix(entry,fetch,pixLive?buyer.trim():null,payment?.documents??null));setPaidWith(buyer.trim());setEmail('');}
   catch(e){
     let current:Order|null=null;try{current=await requestOrder(entry);setOrder(current);}catch{}
     setEmail(buyer);setAgreed(true);
     setError(e instanceof Error&&e.message.startsWith('428:')?friendlyError(e,'payment'):current&&!current.pix?'O Pix ainda não foi gerado. Confira o e-mail e tente novamente neste mesmo pedido.':'Não foi possível confirmar a criação do Pix. Consulte o mesmo pedido; não crie outra cobrança.');
   }
 }
 async function payPix(entry:Entry){
   if(inFlight.current||!order||payBlock(payment,order.price_cents,email,agreed))return;inFlight.current=true;setBusy(true);setError('');
   try{await requestPix(entry,email);}
   finally{inFlight.current=false;setBusy(false);}
 }
 async function copyPix(value:string){try{await navigator.clipboard.writeText(value);setError('');setCopied(true);tick();}catch{setError('Não foi possível copiar automaticamente. Selecione o código para copiar.');}}
 async function getFiles(entry:Entry){
   if(downloading||filesInFlight.current)return;filesInFlight.current=true;setLoadingLinks(true);setError('');
   try{setFiles(await requestFiles(entry));}
   catch(e){setError(friendlyError(e,'files'));try{const next:Order=await requestOrder(entry);if(next.status==='expired'){setOrder(next);setFiles([]);setError('');}}catch{/* Atualização manual disponível. */}}
   finally{filesInFlight.current=false;setLoadingLinks(false);}
 }
 async function persist(entry:Entry){const write=()=>saveEntry(localStorage,readSaved(localStorage),entry);const next:Entry[]=typeof navigator.locks?.request==='function'?await navigator.locks.request('arena-replay-order-reserve',write):write();setEntries(next);}
 async function load(entry:Entry,resumed=false){
   if(inFlight.current||downloading)return;inFlight.current=true;setBusy(true);setError('');setActive(entry);setOrder(null);setFiles([]);
   try {const result:Order=await requestOrder(entry);
     // Opened by itself, an abandoned checkout only gets in the way.
     if(resumed&&result.status==='expired'&&!result.download_expires_at&&!result.pix?.reason){setActive(null);await persist({...entry,lastStatus:result.status});return;}
     const updated={...entry,id:result.id,lastStatus:result.status};setOrder(result);setActive(updated);await persist(updated);}
   catch(e){if(resumed&&e instanceof Error&&e.message.startsWith('404:'))setActive(null);else setError(friendlyError(e,'order'));}
   finally{inFlight.current=false;setBusy(false);}
 }
 // The phone may discard the page while it is locked or in the bank's app: the
 // purchase under way is shown again, as the server has it now.
 useEffect(()=>{try{const saved:Entry[]=readSaved(localStorage);setEntries(saved);setStorageOk(true);
   const entry=codeFromHash(window.location.hash)?undefined:orderToResume(saved,downloadStates(localStorage));
   if(entry){void load(entry,true);onShow(true);}
   // The tab was discarded while the customer read the code in the e-mail.
   else if(!codeFromHash(window.location.hash)&&typeof readPending(browserStorage('sessionStorage'))==='object'&&readPending(browserStorage('sessionStorage'))){setShowHistory(true);onShow(true);}}catch{setError('Não foi possível acessar os pedidos locais. Permita o armazenamento do navegador para comprar.');}},[]);
 async function recover(value:string){
   if(inFlight.current||creating.current||filesInFlight.current||downloading)return;
   inFlight.current=true;setBusy(true);setError('');setRecoveryMessage('');
   try{const {order:found,entry}=await recoverOrder(value);setActive(entry);setOrder(found);setFiles([]);setShowHistory(false);
     if(codeFromHash(window.location.hash))window.history.replaceState(window.history.state,'',window.location.pathname+window.location.search+'#meus-videos');
     try{await persist(entry);}catch{setRecoveryMessage('Pedido recuperado. Este navegador não conseguiu guardar o pedido: salve o vídeo antes de sair.');}
   }catch(e){setError(e instanceof Error?e.message:'Não foi possível recuperar o pedido.');setShowHistory(true);}
   finally{inFlight.current=false;setBusy(false);}
 }
 useEffect(()=>{const handle=()=>{const code=codeFromHash(window.location.hash);if(!code)return;setShowHistory(true);void recover(code);
  // Replace, never push: the private code must not remain in an earlier history entry.
  onShow(true);};handle();window.addEventListener('hashchange',handle);return()=>window.removeEventListener('hashchange',handle);},[onShow]);
 async function renewFile(file:DownloadFile,signal:AbortSignal){
   if(!active?.id)throw new Error('Pedido indisponível.');
   const updated:DownloadFile[]=await requestFiles(active,(path,init)=>fetch(path,{...init,signal}));
   const match=updated.find(f=>f.name===file.name&&f.size_bytes===file.size_bytes);
   if(!match)throw new Error('O arquivo mudou ou está indisponível.');
   if(!signal.aborted)setFiles(updated);return match.url;
 }
 async function create(replaceToken:string|null=null){
   if(!quote||!ranges.length||!court||inFlight.current||creating.current||!storageOk||(active&&!replaceToken))return;
   creating.current=true;inFlight.current=true;setBusy(true);setError('');
   try {
     const body:Body={mode,delivery:mode==='full_hour'?'combined':delivery,ranges,quality};
     const reserve=async(replaced:string|null):Promise<Entry>=>{
       const write=()=>reserveEntry(localStorage,court,body,undefined,replaced??replaceToken);
       let result;
       try{result=typeof navigator.locks?.request==='function'?await navigator.locks.request('arena-replay-order-reserve',write):write();}
       catch(e){throw new StorageFailure(e);}
       setEntries(result.entries);setActive(result.entry);setOrder(null);setFiles([]);return result.entry;
     };
     // Captured now: the form is unmounted as soon as an order becomes active.
     const buyer=email,consent=agreed;
     const {entry,order:opened}:{entry:Entry;order:Order}=await openOrder(reserve,requestOrder);
     const updated={...entry,id:opened.id,lastStatus:opened.status};
     setOrder(opened);setActive(updated);
     try{await persist(updated);}catch(e){throw new StorageFailure(e);}
     if(pixEnabled&&opened.status==='pending_payment'&&!opened.pix&&!payBlock(payment,opened.price_cents,buyer,consent))await requestPix(updated,buyer);
     else if(testEnabled){setEmail(buyer);setAgreed(consent);}
   }catch(e){setError(e instanceof StorageFailure?friendlyError(e.cause,'storage'):friendlyError(e,'order'));}
   finally{inFlight.current=false;creating.current=false;setBusy(false);}
 }
 const sameSelection=!!active&&active.court===court&&active.body.mode===mode&&JSON.stringify(active.body.ranges)===JSON.stringify(ranges);
 const bought=!!order&&['paid','processing','ready'].includes(order.status);
 function newPurchase(){if(inFlight.current||creating.current||downloading)return;const clear=bought&&sameSelection;setActive(null);setFiles([]);setOrder(null);setError('');setShowHistory(false);onNew(clear);}
 const chosenDelivery=mode==='full_hour'?'combined':delivery;
 const pix=order?.status==='pending_payment'&&pixEnabled?order.pix:null;
 const title=order?statuses[order.status]??order.status:busy?'Consultando pedido…':active?.id?'Pedido salvo, consulta indisponível':'Pedido pendente de envio';
 const refundText=!order||order.status!=='failed'?'':order.refund_state==='simulated'?'Não foi possível preparar os vídeos. Reembolso simulado registrado; nenhuma cobrança real foi realizada.'
  :order.refund_state==='confirmed'?(order.payment_source==='pix_live'?'Reembolso confirmado pelo Mercado Pago.':'Reembolso confirmado no ambiente de teste. Nenhum dinheiro real foi movimentado.')
  :['queued','submitted'].includes(order.refund_state??'')?(order.payment_source==='pix_live'?'Não foi possível preparar os vídeos. O reembolso está em verificação.':'Não foi possível preparar os vídeos. O reembolso de teste está em verificação.')
  :'Não foi possível preparar os vídeos após novas tentativas. Peça a entrega ou o reembolso no Atendimento.';

 return <div id="checkout" className="checkout" aria-busy={busy}>
  {showHistory&&<section id="meus-videos" className="videoLibrary" aria-label="Meus vídeos">
   <div className="panelHead"><h2>Meus vídeos</h2><button type="button" className="iconButton" aria-label="Fechar Meus vídeos" onClick={()=>{setShowHistory(false);if(!active&&!ranges.length)onNew(false);}}><Icon name="close"/></button></div>
   {entries.length===0?<div className="cartEmpty"><strong>Nenhum pedido neste aparelho</strong><p>Suas compras aparecem aqui assim que você pagar.</p></div>:<ul className="libraryList">{entries.map(e=>{const info=historyDetails(e);return <li key={e.token}><button type="button" className="libraryItem" disabled={busy||downloading} onClick={()=>{setShowHistory(false);if(e.id)void load(e);else{setActive(e);setOrder(null);setFiles([]);setError('');}}}>
    <span><strong>{e.court.replace('court0','Quadra ')} · {e.body.mode==='full_hour'?'Hora completa':info.count===1?'1 jogada':`${info.count} jogadas`}</strong><small>{info.date} · {info.duration}</small><small>{info.status}</small></span><Icon name="next"/></button></li>;})}</ul>}
   {site.recovery&&<Recovery onBusy={setTransferring}/>}
   <Support href={site.instagram}/>
  </section>}
  {active?<section className="orderSummary" aria-label="Pedido" hidden={showHistory}>
   <div className="orderHead">{order?.status==='ready'&&<span className="readyBadge"><Icon name="check"/></span>}<h2>{title}</h2>{order&&<p><strong>{money(order.price_cents)}</strong> · {order.court.replace('court0','Quadra ')} · pedido {order.id.slice(0,8)}</p>}</div>
   {!order&&(busy?<Skeleton kind="order" label="Consultando pedido…"/>:<>{!active.id&&!error&&<ExtraTime starts={active.body.ranges.map(r=>Date.parse(r.start))}/>}<p>A seleção original foi guardada neste aparelho. Você pode tentar novamente sem duplicar o pedido.</p><button type="button" className="primary" onClick={()=>void load(active)}>{active.id?'Consultar novamente':'Tentar envio'}</button></>)}
   {order?.status==='pending_payment'&&pixEnabled&&<>
    {!pixLive&&<Notice kind="info">Homologação Mercado Pago. Não pague o QR Code. A aprovação de teste é automática. Apenas pedidos de R$ 50,00 são aceitos nesta etapa.</Notice>}
    {!pix?<>{payment&&<PixFields payment={payment} site={site} agreed={agreed} onAgree={setAgreed} cents={order.price_cents} email={email} onEmail={setEmail} disabled={busy}/>}{deadline}<button type="button" className="primary" disabled={busy||!!payBlock(payment,order.price_cents,email,agreed)} onClick={()=>void payPix(active)}>{busy?'Gerando Pix…':pixLive?'Pagar com Pix':'Gerar Pix de teste'}</button></>
    :pix.state==='pending'?<div className="pix">
      {pix.qr_code&&<><button type="button" className={copied?'primary copied':'primary'} onClick={()=>void copyPix(pix.qr_code!)}><Icon name={copied?'check':'copy'}/><span aria-live="polite">{copied?'Código copiado':pixLive?'Copiar código Pix':'Copiar código de teste'}</span></button>
      <p>{pixLive?'Abra o app do seu banco, escolha Pix Copia e Cola e confirme. A confirmação é automática, mesmo com o celular bloqueado.':'Código de teste, não pagar.'}</p>
      <textarea aria-label={pixLive?'Pix Copia e Cola':'Pix Copia e Cola de teste'} readOnly value={pix.qr_code} rows={2} onFocus={e=>e.target.select()}/></>}
      {pix.qr_code_base64&&<details className="fold pixQr" open={wide||!pix.qr_code}><summary>Pagar com QR Code</summary><img alt={pixLive?'QR Code Pix':'QR Code de teste, não pagar'} src={'data:image/png;base64,'+pix.qr_code_base64} width="200" height="200"/></details>}
      <p className="waiting" role="status"><span className="lightSpinner" aria-hidden="true"/>Aguardando o pagamento{pixLive&&paymentExpiryLabel?`. Pague até ${paymentExpiryLabel} (horário da arena).`:'…'}</p>
     </div>
    :<Notice kind="info">{pix.state==='review'?'Cobrança em revisão. Não crie outra cobrança.':'Consultando pagamento…'}</Notice>}
   </>}
   {order?.status==='pending_payment'&&!pixEnabled&&<>{testEnabled&&payment&&<PixFields payment={payment} site={site} agreed={agreed} onAgree={setAgreed} cents={order.price_cents} email={email} onEmail={setEmail} disabled={busy}/>}{deadline}<button type="button" className="primary" disabled={busy||!testEnabled||!!payBlock(payment,order.price_cents,email,agreed)} onClick={()=>void pay(active)}>{busy?'Confirmando…':testEnabled?'Simular pagamento':'Pagamento indisponível'}</button><small>{paymentNotice(payment)}{paymentExpiryLabel?` Prazo para pagamento: ${paymentExpiryLabel} (horário da arena).`:''}</small></>}
   {order&&(['paid','processing'].includes(order.status)||order.status==='ready'&&loadingLinks&&!files.length)&&<>
    {/* Only states the server reports. Polling keeps its own pace: the animation is CSS. */}
    <div className="progress" aria-hidden="true"/>
    <ol className="orderSteps" aria-label="Etapas do pedido"><li className="done">Pagamento confirmado</li>
     <li className={order.status==='ready'?'done':'working'}>{order.status==='paid'?'Na fila para preparar':order.status==='processing'?'Preparando seus vídeos…':'Vídeo pronto'}{order.status==='processing'&&<small>Recortando e finalizando os arquivos</small>}</li>
     <li className={order.status==='ready'?'working':'waiting'}>{order.status==='ready'?'Liberando o download…':'Disponível para download'}</li></ol>
    {order.status!=='ready'&&<p role="status"><strong>Pode guardar o celular e continuar jogando.</strong> O vídeo é preparado na arena, mesmo com esta página fechada. Quando voltar, abra o site neste aparelho{site.recovery&&<> ou, em outro, use Recuperar compra com {paidWith?<strong className="address">{paidWith}</strong>:'o e-mail do pagamento'}</>}. Depois de pronto, ele fica disponível por 2 horas.</p>}</>}
   {order?.status==='ready'&&<>
    <p role="status">{expiryLabel?`Salve no aparelho até ${expiryLabel} (horário da arena)${left?`: ${left==='1 min'?'resta':'restam'} ${left}`:''}.`:'Disponível por 2 horas após a preparação. Salve no aparelho.'}</p>
    {files.length>0?<DownloadFiles key={order.id} orderId={order.id} files={files} onBusy={setTransferring} renewFile={renewFile}/>:loadingLinks?null:<button type="button" className="primary" disabled={busy} onClick={()=>void getFiles(active)}>Consultar arquivos</button>}
   </>}
   {order?.status==='expired'&&<>
    <Notice kind="info">{order.download_expires_at?'O prazo de 2 horas para baixar este vídeo terminou. Arquivos já salvos no aparelho não são afetados.':order.pix?.reason==='refused'?'O pagamento foi recusado. Nada foi cobrado. Você pode tentar de novo com um novo pedido.':order.pix?.reason==='not_created'?'O Pix não pôde ser gerado. Nada foi cobrado. Confira o e-mail e crie um novo pedido.':'O prazo para pagamento terminou. Nenhum vídeo foi liberado. Você pode criar um novo pedido.'}</Notice>
    {quote&&sameSelection&&active.body.delivery===chosenDelivery&&(active.body.quality??'original')===quality&&<>{(pixEnabled||testEnabled)&&payment&&<PixFields payment={payment} site={site} agreed={agreed} onAgree={setAgreed} cents={quote.price_cents} email={email} onEmail={setEmail} disabled={busy}/>}{deadline}<button type="button" className="primary" disabled={busy||downloading||!!payBlock(payment,quote.price_cents,email,agreed)} onClick={()=>{if(window.confirm('Criar um novo pedido para esta seleção expirada?'))void create(active.token);}}>Criar novo pedido</button></>}
   </>}
   {refundText&&<Notice kind="error">{refundText}</Notice>}
   {order&&<details className="fold"><summary>Detalhes do pedido</summary><dl><dt>Entrega</dt><dd>{labels[order.delivery]}</dd><dt>Qualidade</dt><dd>{order.quality==='social'?'Otimizada para redes sociais':'Alta qualidade'}</dd><dt>Duração</dt><dd>{order.duration_seconds} s</dd><dt>Total confirmado</dt><dd>{money(order.price_cents)}</dd></dl>{order.acceptance&&<AcceptedTerms acceptance={order.acceptance}/>}<button type="button" disabled={busy||downloading} onClick={()=>void load(active)}>Atualizar status</button></details>}
   {recoveryMessage&&<small role="status">{recoveryMessage}</small>}
   {error&&<Notice kind="error">{error}</Notice>}
   <button type="button" className="quiet" disabled={busy||downloading} onClick={newPurchase}>{bought?'Fazer nova compra':'Voltar à seleção'}</button>
   <Support href={site.instagram} order={order?.id}/>
  </section>:!showHistory&&<>{children}
   {ranges.length>0&&<form id="arena-checkout-form" className="checkoutForm" onSubmit={e=>{e.preventDefault();void create();}}>
    {quote&&(pixEnabled||testEnabled)&&payment&&<PixFields payment={payment} site={site} agreed={agreed} onAgree={setAgreed} cents={quote.price_cents} email={email} onEmail={setEmail} disabled={busy}/>}
    <details className="fold purchaseOptions"><summary>Opções de entrega <span>{chosenDelivery==='combined'?'Vídeo único':labels[chosenDelivery]} · {quality==='social'?'redes sociais':'alta qualidade'}</span></summary>
     <fieldset className="deliveryOptions"><legend>Como deseja receber?</legend>{(mode==='full_hour'?(['combined'] as Delivery[]):(['combined','individual','both'] as Delivery[])).map(option=><label key={option} className="deliveryOption"><input type="radio" name="delivery" value={option} checked={chosenDelivery===option} onChange={()=>setDelivery(option)}/><span><strong>{labels[option]}</strong><small>{descriptions[option]}</small></span></label>)}</fieldset>
     <fieldset className="deliveryOptions"><legend>Qualidade do vídeo (mesmo preço)</legend><label className="deliveryOption"><input type="radio" name="quality" checked={quality==='original'} onChange={()=>setQuality('original')}/><span><strong>Alta qualidade</strong><small>Resolução da gravação original. Arquivo maior.</small></span></label><label className="deliveryOption"><input type="radio" name="quality" checked={quality==='social'} onChange={()=>setQuality('social')}/><span><strong>Otimizada para redes sociais</strong><small>Até 720p, MP4 mais leve para compartilhar.</small></span></label></fieldset>
    </details>
    {deadline}
    <button type="submit" className="primary checkoutSubmit" disabled={!canSubmit}>{busy?'Preparando pagamento…':pixLive?'Pagar com Pix':pixEnabled?'Pagar com Pix de teste':!payment||testEnabled?'Continuar para pagamento':'Pagamento indisponível'}</button>
    <small>{paymentNotice(payment)}</small>
   </form>}</>}
  {error&&(!active||showHistory)&&<Notice kind="error">{error}</Notice>}
 </div>;
}
