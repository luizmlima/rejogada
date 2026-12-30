import {useEffect,useRef,useState} from 'react';
import DownloadFiles,{type DownloadFile} from './DownloadFiles';
import {Notice,Skeleton} from './Feedback';
import {friendlyError} from './feedback.mjs';
import {readSaved,saveEntry,requestOrder,startPix,simulatePayment,requestFiles,reserveEntry,openOrder,paymentNotice,pixBlock,STORAGE_KEY,type PaymentConfig} from './checkout.mjs';
import PixFields from './PixFields';

import {codeFromHash,recoveryLink,recoverOrder} from './orderRecovery.mjs';
import {historyDetails,rememberStatus} from './library.mjs';
import {createVisiblePolling} from './visiblePolling.mjs';

type Mode='replay'|'full_hour';
type Delivery='combined'|'individual'|'both';
type Quality='original'|'social';
type Body={mode:Mode;delivery:Delivery;quality?:Quality;ranges:{start:string;end:string}[]};
type Entry={token:string;court:string;body:Body;id:string|null;lastStatus?:string};
type Pix={state:string;expires_at?:string;qr_code?:string|null;qr_code_base64?:string|null};
type Order={payment_source?:string;refund_state?:string;refund_at?:string|null;quality?:Quality;pix?:Pix|null;id:string;court:string;mode:Mode;delivery:Delivery;price_cents:number;duration_seconds:number;status:string;download_expires_at?:string|null;payment_expires_at?:string|null};
type Props={court:string;mode:Mode;ranges:Body['ranges'];quote:{price_cents:number;duration_seconds:number}|null;libraryRequest:number;payment:PaymentConfig|null;onCheckoutVisible:(visible:boolean)=>void};
const money=(cents:number)=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100);
const labels:Record<Delivery,string>={combined:'Vídeo compilado',individual:'Vídeos individuais',both:'Receber ambos'};
const descriptions:Record<Delivery,string>={combined:'Todas as jogadas em um único arquivo.',individual:'Um arquivo para cada jogada.',both:'Vídeo compilado e arquivos separados.'};
const statuses:Record<string,string>={pending_payment:'Aguardando pagamento',paid:'Pagamento confirmado',processing:'Processando vídeos',ready:'Disponível para download',failed:'Falha no processamento',expired:'Pedido expirado'};
class StorageFailure extends Error{cause:unknown;constructor(cause:unknown){super('storage');this.cause=cause;}}
export default function Checkout({court,mode,ranges,quote,libraryRequest,payment,onCheckoutVisible}:Props){
 const [entries,setEntries]=useState<Entry[]>([]),[active,setActive]=useState<Entry|null>(null),[order,setOrder]=useState<Order|null>(null),[delivery,setDelivery]=useState<Delivery>('combined'),[busy,setBusy]=useState(false),[error,setError]=useState(''),[storageOk,setStorageOk]=useState(false),[showHistory,setShowHistory]=useState(false);
 const [quality,setQuality]=useState<Quality>('original');
 const [recoverCode,setRecoverCode]=useState(''),[recoveryMessage,setRecoveryMessage]=useState('');
 const testEnabled=!!payment?.test_payments,pixLive=!!payment?.pix_production,pixEnabled=pixLive||!!payment?.pix_sandbox;
 const [email,setEmail]=useState('');
 useEffect(()=>{setEmail('');},[active?.token]);
 const [loadingLinks,setLoadingLinks]=useState(false),[transferring,setTransferring]=useState(false);
 const downloading=loadingLinks||transferring;
 const expiryLabel=order?.download_expires_at?new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Fortaleza',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(order.download_expires_at)):null;
 const paymentExpiry=order?.pix?.expires_at??order?.payment_expires_at;
 const paymentExpiryLabel=paymentExpiry?new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Fortaleza',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(paymentExpiry)):null;
 const [files,setFiles]=useState<DownloadFile[]>([]);
 const inFlight=useRef(false),creating=useRef(false),filesInFlight=useRef(false);
 const historyRef=useRef<HTMLElement>(null);
 const formRef=useRef<HTMLFormElement>(null);
 const [formVisible,setFormVisible]=useState(false);
 // With Pix, submitting is the purchase itself: the order exists only from then on.
 const canSubmit=!!quote&&ranges.length>0&&!busy&&storageOk&&!active&&(testEnabled||!pixBlock(payment,quote.price_cents,email));
 useEffect(()=>{
   const form=formRef.current;
   if(!form||typeof IntersectionObserver==='undefined'){setFormVisible(false);return;}
   const observer=new IntersectionObserver(([entry])=>setFormVisible(entry.isIntersecting),{rootMargin:'0px 0px -100px 0px'});
   observer.observe(form);return()=>{observer.disconnect();setFormVisible(false);};
 },[!!active,ranges.length>0]);
 useEffect(()=>{onCheckoutVisible(formVisible&&!active&&ranges.length>0);},[formVisible,!!active,ranges.length>0,onCheckoutVisible]);
 const selectionKey=JSON.stringify([court,mode,ranges]);
 const previousSelection=useRef(selectionKey);
 // Selecting new clips returns to checkout; saved orders remain in history.
 useEffect(()=>{
   if(previousSelection.current===selectionKey||busy||downloading)return;
   previousSelection.current=selectionKey;
   if(ranges.length&&active){setActive(null);setOrder(null);setFiles([]);setError('');setShowHistory(false);}
 },[selectionKey,busy,downloading,active,ranges.length]);
 useEffect(()=>{setFiles([]);},[active?.id]);
 useEffect(()=>{if(order&&order.status!=='ready')setFiles([]);},[order?.status]);
 useEffect(()=>{if(libraryRequest){setShowHistory(true);historyRef.current?.scrollIntoView({block:'start'});}},[libraryRequest]);
 // Keep only the last server-confirmed status. The actual order is always rechecked on open.
 useEffect(()=>{if(!active?.id||order?.id!==active.id)return;const token=active.token;const write=()=>{const saved=readSaved(localStorage);const next=rememberStatus(saved,token,order);if(next!==saved){localStorage.setItem(STORAGE_KEY,JSON.stringify(next));setEntries(next);}};void Promise.resolve().then(()=>typeof navigator.locks?.request==='function'?navigator.locks.request('arena-replay-order-reserve',write):write()).catch(()=>{});},[active?.id,active?.token,order?.id,order?.status]);
 useEffect(()=>{if(active?.id&&order?.id===active.id&&order.status==='ready')void getFiles(active);},[active?.id,order?.id,order?.status]);
 useEffect(()=>{
   if(!active?.id||!order||(!['pending_payment','paid','processing','ready'].includes(order.status)&&!(order.status==='failed'&&['queued','submitted'].includes(order.refund_state??'')))||downloading)return;
   const polling=createVisiblePolling({
     interval:order.status==='pending_payment'&&pixEnabled?5000:order.status==='ready'||order.status==='failed'?60000:order.status==='pending_payment'?15000:5000,
     visible:()=>!document.hidden,
     poll:async signal=>{if(inFlight.current)return;const next:Order=await requestOrder(active,(path,init)=>fetch(path,{...init,signal}));if(!signal.aborted)setOrder(current=>current?.id===next.id?next:current);}
   });
   const changed=()=>polling.visibilityChanged();
   document.addEventListener('visibilitychange',changed);polling.start();
   return()=>{document.removeEventListener('visibilitychange',changed);polling.stop();};
 },[active?.id,order?.status,order?.refund_state,downloading,pixEnabled]);
 async function pay(entry:Entry){
   if(inFlight.current||!testEnabled)return;inFlight.current=true;setBusy(true);setError('');
   try{const next:Order=await simulatePayment(entry);setOrder(next);}
   catch(e){setError(friendlyError(e,'payment'));}
   finally{inFlight.current=false;setBusy(false);}
 }
 // The server accepts one charge per order; repeating this never creates another.
 async function requestPix(entry:Entry,buyer:string){
   try{setOrder(await startPix(entry,fetch,pixLive?buyer.trim():null));setEmail('');}
   catch{
     let current:Order|null=null;try{current=await requestOrder(entry);setOrder(current);}catch{}
     setEmail(buyer);
     setError(current&&!current.pix?'O Pix ainda não foi gerado. Confira o e-mail e tente novamente neste mesmo pedido.':'Não foi possível confirmar a criação do Pix. Consulte o mesmo pedido; não crie outra cobrança.');
   }
 }
 async function payPix(entry:Entry){
   if(inFlight.current||!order||pixBlock(payment,order.price_cents,email))return;inFlight.current=true;setBusy(true);setError('');
   try{await requestPix(entry,email);}
   finally{inFlight.current=false;setBusy(false);}
 }
 async function copyPix(value:string){try{await navigator.clipboard.writeText(value);}catch{setError('Não foi possível copiar automaticamente. Selecione o código para copiar.');}}
 async function getFiles(entry:Entry){
   if(downloading||filesInFlight.current)return;filesInFlight.current=true;setLoadingLinks(true);setError('');
   try{setFiles(await requestFiles(entry));}
   catch(e){setError(friendlyError(e,'files'));try{const next:Order=await requestOrder(entry);if(next.status==='expired'){setOrder(next);setFiles([]);setError('');}}catch{/* Atualização manual disponível. */}}
   finally{filesInFlight.current=false;setLoadingLinks(false);}
 }
 async function persist(entry:Entry){const write=()=>saveEntry(localStorage,readSaved(localStorage),entry);const next:Entry[]=typeof navigator.locks?.request==='function'?await navigator.locks.request('arena-replay-order-reserve',write):write();setEntries(next);}
 async function load(entry:Entry){
   if(inFlight.current||downloading)return;inFlight.current=true;setBusy(true);setError('');setActive(entry);setOrder(null);setFiles([]);
   try {const result:Order=await requestOrder(entry);const updated={...entry,id:result.id,lastStatus:result.status};setOrder(result);setActive(updated);await persist(updated);}
   catch(e){setError(friendlyError(e,'order'));}
   finally{inFlight.current=false;setBusy(false);}
 }
 useEffect(()=>{try{const saved:Entry[]=readSaved(localStorage);setEntries(saved);setStorageOk(true);}catch{setError('Não foi possível acessar os pedidos locais. Permita o armazenamento do navegador para comprar.');}},[]);
 async function recover(value:string){
   if(inFlight.current||creating.current||filesInFlight.current||downloading)return;
   inFlight.current=true;setBusy(true);setError('');setRecoveryMessage('');
   try{const {order:found,entry}=await recoverOrder(value);setActive(entry);setOrder(found);setFiles([]);setShowHistory(false);setRecoverCode('');
     if(codeFromHash(window.location.hash))window.history.replaceState(null,'',window.location.pathname+window.location.search+'#meus-videos');
     try{await persist(entry);}catch{setRecoveryMessage('Pedido recuperado. Guarde o link ou código: o navegador não conseguiu salvar o histórico.');}
     historyRef.current?.scrollIntoView({block:'start'});
   }catch(e){setError(e instanceof Error?e.message:'Não foi possível recuperar o pedido.');setShowHistory(true);}
   finally{inFlight.current=false;setBusy(false);}
 }
 useEffect(()=>{const handle=()=>{const code=codeFromHash(window.location.hash);if(!code)return;setRecoverCode(code);setShowHistory(true);historyRef.current?.scrollIntoView({block:'start'});};handle();window.addEventListener('hashchange',handle);return()=>window.removeEventListener('hashchange',handle);},[]);
 async function copyRecovery(value:string){try{await navigator.clipboard.writeText(value);setRecoveryMessage('Copiado. Guarde em um local privado.');}catch{setRecoveryMessage('Selecione o texto para copiar.');}}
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
     const buyer=email;
     const {entry,order:opened}:{entry:Entry;order:Order}=await openOrder(reserve,requestOrder);
     const updated={...entry,id:opened.id,lastStatus:opened.status};
     setOrder(opened);setActive(updated);
     try{await persist(updated);}catch(e){throw new StorageFailure(e);}
     if(pixEnabled&&opened.status==='pending_payment'&&!opened.pix&&!pixBlock(payment,opened.price_cents,buyer))await requestPix(updated,buyer);
   }catch(e){setError(e instanceof StorageFailure?friendlyError(e.cause,'storage'):friendlyError(e,'order'));}
   finally{inFlight.current=false;creating.current=false;setBusy(false);}
 }
 function newPurchase(){if(inFlight.current||creating.current||downloading)return;setActive(null);setFiles([]);setOrder(null);setError('');setShowHistory(false);}
 return <div id="checkout" className="checkout" aria-busy={busy}>
   <section id="meus-videos" ref={historyRef} className="videoLibrary" aria-label="Meus vídeos">
     <button type="button" className="libraryToggle" aria-expanded={showHistory} aria-controls="saved-videos" onClick={()=>setShowHistory(v=>!v)}><span>Meus vídeos <small>({entries.length})</small></span><span aria-hidden="true">{showHistory?'−':'+'}</span></button>
     {showHistory&&<div id="saved-videos" className="orderHistory"><small>Compras e pedidos deste navegador. Abra um pedido ou use um código de recuperação.</small><label>Recuperar compra em outro aparelho<input type="text" value={recoverCode} onChange={e=>setRecoverCode(e.target.value)} placeholder="Código de recuperação" autoComplete="off" autoCapitalize="none" spellCheck={false} maxLength={36}/></label><button type="button" className="secondary" disabled={busy||downloading||!recoverCode.trim()} onClick={()=>void recover(recoverCode)}>Recuperar pedido</button>{entries.length===0?<Notice>Nenhum pedido salvo neste aparelho. Suas compras aparecerão aqui.</Notice>:entries.map(e=>{const info=historyDetails(e);return <button type="button" key={e.token} disabled={busy||downloading} onClick={()=>{setShowHistory(false);historyRef.current?.scrollIntoView({block:'start'});if(e.id)void load(e);else{setActive(e);setOrder(null);setFiles([]);setError('');}}}><span className="libraryItemTitle"><strong>{e.court.replace('court','Quadra ')} · {e.body.mode==='full_hour'?'Hora completa':'Replay'}</strong><span aria-hidden="true">›</span></span><small>{info.date} · {info.duration}</small><small>{e.id?'Último status: ':''}{info.status}</small></button>;})}</div>}
   </section>
   {active?<section className="orderSummary" aria-label="Pedido">
     <p className="eyebrow">SEU PEDIDO</p><h3>{order?statuses[order.status]??order.status:busy?'Consultando pedido…':active.id?'Pedido salvo · consulta indisponível':'Pedido pendente de envio'}</h3>
     {order?<><p className="orderNumber">Pedido {order.id.slice(0,8)}</p><details className="recoveryDetails"><summary>Guardar link ou código de recuperação</summary><small>Quem tiver o link ou código poderá abrir o pedido. Guarde em particular. Não é necessário criar conta.</small><label>Link privado<input readOnly value={recoveryLink(window.location.origin,active.token)} onFocus={e=>e.target.select()}/></label><button type="button" className="secondary" onClick={()=>void copyRecovery(recoveryLink(window.location.origin,active.token))}>Copiar link privado</button><label>Código<input readOnly value={active.token} onFocus={e=>e.target.select()}/></label><button type="button" className="secondary" onClick={()=>void copyRecovery(active.token)}>Copiar código</button>{recoveryMessage&&<small role="status">{recoveryMessage}</small>}</details><dl><dt>Quadra</dt><dd>{order.court.replace('court','')}</dd><dt>Entrega</dt><dd>{labels[order.delivery]}</dd><dt>Qualidade</dt><dd>{order.quality==='social'?'Otimizada para redes sociais':'Alta qualidade'}</dd><dt>Total confirmado</dt><dd>{money(order.price_cents)}</dd></dl>{order.status==='pending_payment'&&<>{pixEnabled?<>{pixLive?<Notice kind="info">Pagamento real por Pix via Mercado Pago. Confira o valor antes de pagar. Não é necessário criar conta.</Notice>:<Notice kind="info">Homologação Mercado Pago. Não pague o QR Code. A aprovação de teste é automática. Apenas pedidos de R$ 50,00 são aceitos nesta etapa.</Notice>}{!order.pix?<>{pixLive&&payment&&<PixFields payment={payment} cents={order.price_cents} email={email} onEmail={setEmail} disabled={busy}/>}<button className="primary" disabled={busy||!!pixBlock(payment,order.price_cents,email)} onClick={()=>void payPix(active)}>{busy?'Gerando Pix…':pixLive?'Pagar com Pix':'Gerar Pix de teste'}</button></>:order.pix.state==='pending'?<><p role="status">Aguardando confirmação do Mercado Pago…</p>{pixLive&&paymentExpiryLabel&&<small>Prazo para pagar: {paymentExpiryLabel} (horário da arena).</small>}{order.pix.qr_code_base64&&<img alt={pixLive?"QR Code Pix":"QR Code de teste, não pagar"} src={'data:image/png;base64,'+order.pix.qr_code_base64} style={{width:180,maxWidth:'100%',height:'auto'}}/>}{order.pix.qr_code&&<><textarea aria-label={pixLive?"Pix Copia e Cola":"Pix Copia e Cola de teste"} readOnly value={order.pix.qr_code} rows={3}/><button className="secondary" onClick={()=>void copyPix(order.pix!.qr_code!)}>{pixLive?'Copiar código Pix':'Copiar código de teste'}</button></>}</>:<Notice kind="info">{order.pix.state==='review'?'Cobrança em revisão. Não crie outra cobrança.':'Consultando pagamento…'}</Notice>}</>:<><button className="primary" disabled={busy||!testEnabled} onClick={()=>void pay(active)}>{busy?'Confirmando…':testEnabled?'Simular pagamento':'Pagamento indisponível'}</button><small>{paymentNotice(payment)}</small>{paymentExpiryLabel&&<small>Prazo para pagamento: {paymentExpiryLabel} (horário da arena).</small>}</>}</>}
     {['paid','processing','ready'].includes(order.status)&&<ol className="orderSteps" aria-label="Etapas do pedido"><li className="done">Pagamento confirmado</li><li className={order.status==='ready'?'done':order.status==='processing'?'working':'waiting'}>{order.status==='paid'?'Aguardando processamento':order.status==='ready'?'Vídeos preparados':'Preparando seus vídeos…'}</li><li className={order.status==='ready'?'done':'waiting'}>Disponível para download</li></ol>}{['paid','processing'].includes(order.status)&&<small role="status">Você pode sair e voltar pelo menu Meus vídeos.</small>}
     {order.status==='ready'&&<><p className="selectionHint" role="status">{expiryLabel?`Baixe até ${expiryLabel} (horário da arena).`:'Disponível por 2 horas após a preparação.'} Salve o vídeo no seu aparelho.</p><button className="primary" disabled={downloading||busy} onClick={()=>void getFiles(active)}>{loadingLinks?'Consultando arquivos…':files.length?'Renovar links de download':'Consultar arquivos'}</button>{loadingLinks&&files.length===0&&<Skeleton kind="files" label="Consultando arquivos…"/>}{!loadingLinks&&files.length===0&&!error&&<small>Consulte os arquivos para baixar seus vídeos.</small>}{files.length>0&&<DownloadFiles key={order.id} files={files} onBusy={setTransferring} renewFile={renewFile}/>}</>}
     {order.status==='expired'&&<Notice kind="info">{order.download_expires_at?'O prazo de 2 horas para baixar este vídeo terminou. Arquivos já salvos no aparelho não são afetados.':'O prazo para pagamento terminou. Nenhum vídeo foi liberado. Você pode criar um novo pedido.'}</Notice>}{order.status==='expired'&&quote&&active.court===court&&JSON.stringify(active.body.ranges)===JSON.stringify(ranges)&&active.body.mode===mode&&active.body.delivery===(mode==='full_hour'?'combined':delivery)&&(active.body.quality??'original')===quality&&<>{pixLive&&payment&&<PixFields payment={payment} cents={quote.price_cents} email={email} onEmail={setEmail} disabled={busy}/>}<button type="button" className="primary" disabled={busy||downloading||!(testEnabled||!pixBlock(payment,quote.price_cents,email))} onClick={()=>{if(window.confirm('Criar um novo pedido para esta seleção expirada?'))void create(active.token);}}>Criar novo pedido</button></>}{order.status==='failed'&&<Notice kind="error">{order.refund_state==='simulated'?'Não foi possível preparar os vídeos. Reembolso simulado registrado; nenhuma cobrança real foi realizada.':order.refund_state==='confirmed'?(order.payment_source==='pix_live'?'Reembolso confirmado pelo Mercado Pago.':'Reembolso confirmado no ambiente de teste. Nenhum dinheiro real foi movimentado.'):['queued','submitted'].includes(order.refund_state??'')?(order.payment_source==='pix_live'?'Não foi possível preparar os vídeos. O reembolso está em verificação. Guarde seu código de recuperação.':'Não foi possível preparar os vídeos. O reembolso de teste está em verificação. Guarde seu código de recuperação.'):'Não foi possível preparar os vídeos após novas tentativas. Guarde o código do pedido e procure a administração da arena para resolver a entrega ou o reembolso.'}</Notice>}</>:busy?<Skeleton kind="order" label="Consultando pedido…"/>:<><small>A seleção original foi guardada neste aparelho. Você pode tentar novamente sem duplicar o pedido.</small><button className="primary" disabled={busy} onClick={()=>void load(active)}>{busy?'Consultando…':active.id?'Consultar novamente':'Tentar envio'}</button></>}
     {order&&<button className="secondary" disabled={busy||downloading} onClick={()=>void load(active)}>Atualizar status</button>}
     <button className="quiet" disabled={busy||downloading} onClick={newPurchase}>Voltar à seleção / nova compra</button>
   </section>:<form id="arena-checkout-form" ref={formRef} className={formVisible?'checkoutForm mobileActionVisible':'checkoutForm'} onSubmit={e=>{e.preventDefault();void create();}}>
     {ranges.length>0&&<fieldset className="deliveryOptions"><legend>Como deseja receber?</legend>{(mode==='full_hour'?(['combined'] as Delivery[]):(['combined','individual','both'] as Delivery[])).map(option=><label key={option} className="deliveryOption"><input type="radio" name="delivery" value={option} checked={(mode==='full_hour'?'combined':delivery)===option} onChange={()=>setDelivery(option)}/><span><strong>{labels[option]}</strong><small>{descriptions[option]}</small></span></label>)}</fieldset>}
     {ranges.length>0&&<fieldset className="deliveryOptions"><legend>Qualidade do vídeo (mesmo preço)</legend><label className="deliveryOption"><input type="radio" name="quality" checked={quality==='original'} onChange={()=>setQuality('original')}/><span><strong>Alta qualidade</strong><small>Resolução da gravação original. Arquivo maior.</small></span></label><label className="deliveryOption"><input type="radio" name="quality" checked={quality==='social'} onChange={()=>setQuality('social')}/><span><strong>Otimizada para redes sociais</strong><small>Até 720p, MP4 mais leve para compartilhar.</small></span></label></fieldset>}
     {ranges.length>0&&quote&&pixLive&&payment&&<PixFields payment={payment} cents={quote.price_cents} email={email} onEmail={setEmail} disabled={busy}/>}
     <button type="submit" className="primary checkoutSubmit" disabled={!canSubmit}>{busy?'Preparando pagamento…':pixLive?'Pagar com Pix':pixEnabled?'Pagar com Pix de teste':!payment||testEnabled?'Continuar para pagamento':'Pagamento indisponível'}</button><small>Os vídeos ficam disponíveis para download por 2 horas após ficarem prontos. O valor é confirmado pelo servidor. Pedidos idênticos salvos neste aparelho são recuperados automaticamente. {paymentNotice(payment)}</small>
   </form>}
   {error&&<Notice kind="error">{error}</Notice>}
   <small className="orderPrivacy">Nenhuma conta necessária. Guarde o link privado ou o código para recuperar a compra em outro aparelho.</small>
 </div>;
}
