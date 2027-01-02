import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {windows,clock,conflictingRange,isFullHour,lengthSeconds,requestRanges,dayLabel,hourLabel,grown,lastRecorded,nextLook} from './timeline.mjs';
import './style.css';
import Checkout from './Checkout';
import ReplaySelection from './ReplaySelection';
import Cart from './Cart';
import Finder,{type Court,type Window} from './Finder';
import {Icon,Mark,Wordmark} from './icons';
import {Notice,Skeleton} from './Feedback';
import {contentState,friendlyError} from './feedback.mjs';
import PlayChips from './PlayChips';
import {cartMode,editCart,forgetPermanentCarts,fullHourOffer,readCart,saveCart} from './cart.mjs';
import {passHeader,rememberPass} from './editPass.mjs';
import ExtraTime from './ExtraTime';
import {fetchPreviewWithRetry} from './previewRetry.mjs';
import {STORAGE_KEY,checkoutConfig,paymentNotice,type PaymentConfig} from './checkout.mjs';
import {NO_SITE,browserStorage,siteConfig,type Site} from './site.mjs';
import Atendimento from './Atendimento';
import {Instagram} from './Support';
import Tutorial,{Welcome} from './Tutorial';
import {firstVisit,rememberVisit} from './tutorial.mjs';
import {recordingSelection} from './selection.mjs';
import {tick,useStep,useWide,type Step} from './steps';

type Segment={start:string;end:string};
type Range={start:number;end:number};
type Quote={price_cents:number;duration_seconds:number};
type Mode='replay'|'full_hour';
const money=(cents:number)=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100);
const elapsed=(s:number)=>`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,'0')}`;
const stepNames:Record<Step,string>={find:'Encontrar',cut:'Cortar',pay:'Pagar'};

async function api<T>(path:string,body?:unknown,signal?:AbortSignal,headers:Record<string,string>={},send:(path:string,init:RequestInit)=>Promise<Response>=fetch):Promise<T>{
 const r=await send(path,{signal,...(body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json',...headers},body:JSON.stringify(body)})});
 if(!r.ok){let detail='Falha na comunicação com o servidor.';try{const e=await r.json();if(typeof e.detail==='string')detail=e.detail;}catch{}throw new Error(`${r.status}: ${detail}`);}
 return r.json() as Promise<T>;
}
const editing48=(court:string,starts:number[])=>{try{return passHeader(sessionStorage,court,starts);}catch{return {};}};
async function requestPreview(id:string,start:number,end:number,signal:AbortSignal,onBusy?:(waiting:boolean)=>void,ahead=false){
 const result=await api<{url:string;local_url?:string;edit_pass?:string}>(`/api/courts/${id}/preview`,{start:new Date(start).toISOString(),end:new Date(end).toISOString(),...(ahead?{ahead}:{})},signal,editing48(id,[start]),
  (path,init)=>fetchPreviewWithRetry(path,init,undefined,undefined,undefined,onBusy));
 try{rememberPass(sessionStorage,id,start,result.edit_pass);}catch{/* storage blocked */}
 return result;
}

function App(){
 const wide=useWide();
 const [step,go]=useStep(wide);
 const [courts,setCourts]=useState<Court[]>([]),[court,setCourt]=useState('');
 const [courtsLoading,setCourtsLoading]=useState(true),[courtsError,setCourtsError]=useState(''),[courtsRetry,setCourtsRetry]=useState(0);
 const [segments,setSegments]=useState<Segment[]>([]),[day,setDay]=useState(''),[active,setActive]=useState<number|null>(null);
 const [loading,setLoading]=useState(true),[error,setError]=useState(''),[refresh,setRefresh]=useState(0);
 const [selection,setSelection]=useState<{key:string;range:Range|null;cut:boolean}>({key:'',range:null,cut:false});
 // The play of the purchase open in the editor, and the cut it left waiting.
 const [edit,setEdit]=useState<Range|null>(null),[draft,setDraft]=useState<Range|null>(null);
 const [cart,setCart]=useState<Range[]>([]),[cartNotice,setCartNotice]=useState(''),[cartRevision,setCartRevision]=useState(0);
 const [quoted,setQuoted]=useState<{key:string;value:Quote}|null>(null),[quoteError,setQuoteError]=useState(''),[quoteRetry,setQuoteRetry]=useState(0);
 const [selectionNotice,setSelectionNotice]=useState('');
 const looked=useRef(0),recorded=useRef(0);
 const [libraryRequest,setLibraryRequest]=useState(0),[orderOpen,setOrderOpen]=useState(false),[libraryOpen,setLibraryOpen]=useState(false),[closeRequest,setCloseRequest]=useState(0);
 const [payment,setPayment]=useState<PaymentConfig|null>(null);
 // A single available recording leaves nothing to choose after a court QR code.
 const [directLink,setDirectLink]=useState(false);
 const [openedKey,setOpenedKey]=useState('');

 const [site,setSite]=useState<Site>(NO_SITE);
 const [welcome,setWelcome]=useState(false),[tutorial,setTutorial]=useState(false);
 // Offered once. The preference is kept as soon as it is shown, whatever the answer.
 useEffect(()=>{if(firstVisit(browserStorage('localStorage'),STORAGE_KEY)&&!location.hash){setWelcome(true);rememberVisit(browserStorage('localStorage'));}},[]);
 const closeWelcome=useCallback(()=>setWelcome(false),[]);
 useEffect(()=>{siteConfig().then(setSite).catch(()=>{/* optional links only */});},[]);

 // The cart lasts for this visit (tab): it survives a reload, not a new session.
 useEffect(()=>{try{forgetPermanentCarts(localStorage);}catch{/* storage blocked */}},[]);
 // One source for every payment message; retry while the server is unreachable.
 useEffect(()=>{
  let stopped=false,timer=0;
  const load=()=>{checkoutConfig().then(c=>{if(!stopped)setPayment(c);}).catch(()=>{if(!stopped)timer=window.setTimeout(load,10000);});};
  load();return()=>{stopped=true;clearTimeout(timer);};
 },[]);

 const mode:Mode=cartMode(cart) as Mode;
 function restoreCart(id:string){setEdit(null);setDraft(null);try{setCart(readCart(sessionStorage,id));setCartNotice('');}catch{setCart([]);setCartNotice('Não foi possível recuperar a seleção neste aparelho.');}}
 function changeCart(next:Range[]){
  setCart(next);setCartRevision(n=>n+1);setSelectionNotice('');
  try{saveCart(sessionStorage,court,next);setCartNotice('');}catch{setCartNotice('Não foi possível salvar a seleção neste aparelho. Evite fechar a página.');}
 }
 const quoteKey=JSON.stringify([court,mode,cart]);
 const quote=quoted?.key===quoteKey?quoted.value:null;
 const all=useMemo<Window[]>(()=>windows(segments),[segments]);
 const days=useMemo(()=>[...new Set(all.map(w=>w.day))].reverse(),[all]);
 const shown=all.filter(w=>w.day===day);
 const selected=shown.find(w=>w.start===active);
 const duration=selected?(selected.end-selected.start)/1000:0;
 const selectionKey=selected?JSON.stringify([court,selected.start,refresh]):'';
 // Reset synchronously before mounting a new player: an effect would expose
 // the previous recording's range (or the empty state) to its first request.
 if(selection.key!==selectionKey)setSelection({key:selectionKey,range:null,cut:false});
 const {start:selectionStart,end:selectionEnd}=recordingSelection(selection,selectionKey,duration);
 // Opening a recording selects nothing; the visitor starts a cut explicitly.
 const cutting=selection.key===selectionKey&&selection.cut;
 const candidate=selected&&cutting?{start:selected.start+selectionStart*1000,end:selected.start+selectionEnd*1000}:null;
 const edited=candidate?cart.findIndex(r=>r.start===(edit??candidate).start&&r.end===(edit??candidate).end):-1;
 const others=edited<0?cart:cart.filter((_,i)=>i!==edited);
 const conflict=candidate?conflictingRange(others,candidate):undefined;
 // Changes to a play wait for one confirmation: a price is not asked per movement.
 const changed=!!candidate&&edited>=0&&(cart[edited].start!==candidate.start||cart[edited].end!==candidate.end);
 const change=changed&&selected?editCart(cart,edited,candidate,selected) as {ranges?:Range[];error?:string}:null;
 const hourCandidate=!!candidate&&isFullHour(candidate);
 const editing=wide||step==='cut';
 // On small screens no video is requested before an hour is chosen. Once open,
 // the player stays mounted: going to the payment and back downloads nothing.
 if(editing&&selectionKey&&openedKey!==selectionKey)setOpenedKey(selectionKey);

 useEffect(()=>{setSelectionNotice('');},[selectionStart,selectionEnd,cutting,active,court]);
 // The play was changed or removed elsewhere: the editor does not keep an old copy.
 useEffect(()=>{if(edit&&!cart.some(r=>r.start===edit.start&&r.end===edit.end))stopCut();},[cart,edit]);
 useEffect(()=>{
  const c=new AbortController();setCourtsLoading(true);setCourtsError('');
  api<Court[]>('/api/courts',undefined,c.signal).then(items=>{
   if(c.signal.aborted)return;setCourts(items);
   const linked=items.find(x=>x.id===new URLSearchParams(location.search).get('court'))?.id;
   const id=linked??items[0]?.id??'';
   if(id){restoreCart(id);setLoading(true);}else setLoading(false);
   setDirectLink(!!linked);setCourt(id);
  }).catch(e=>{if(!c.signal.aborted){setCourtsError(friendlyError(e,'courts'));setLoading(false);}}).finally(()=>{if(!c.signal.aborted)setCourtsLoading(false);});
  return()=>c.abort();
 },[courtsRetry]);
 useEffect(()=>{
  if(!court)return;
  const c=new AbortController();setLoading(true);setError('');setSegments([]);setDay('');setActive(null);
  api<{segments:Segment[]}>(`/api/courts/${court}/recordings?compact=true`,undefined,c.signal).then(r=>{if(!c.signal.aborted){looked.current=Date.now();setSegments(r.segments);}}).catch(e=>{if(!c.signal.aborted)setError(friendlyError(e,'recordings'));}).finally(()=>{if(!c.signal.aborted)setLoading(false);});
  return()=>c.abort();
 },[court,refresh]);
 // A match being recorded grows minute by minute, without touching the open cut. Only
 // the list is asked for, and only while it is on screen or its newest hour is open.
 recorded.current=lastRecorded(segments);
 const following=!!court&&!loading&&!error&&!orderOpen&&step!=='pay'&&(wide||step==='find'||!!selected&&selected===all.at(-1));
 useEffect(()=>{
  if(!following)return;
  const c=new AbortController();let timer=0;
  const wait=()=>{clearTimeout(timer);const left=nextLook(recorded.current,looked.current);if(left!==null&&!document.hidden&&!c.signal.aborted)timer=window.setTimeout(look,left);};
  function look(){
   looked.current=Date.now();
   api<{segments:Segment[]}>(`/api/courts/${court}/recordings?compact=true`,undefined,c.signal).then(r=>{if(!c.signal.aborted)setSegments(known=>grown(known,r.segments));}).catch(()=>{/* the list on screen stays valid; the next look tries again */}).finally(wait);
  }
  wait();document.addEventListener('visibilitychange',wait);
  return()=>{c.abort();clearTimeout(timer);document.removeEventListener('visibilitychange',wait);};
 },[following,court,refresh]);
 useEffect(()=>{if(days.length&&!days.includes(day))setDay(days[0]);},[days,day]);
 useEffect(()=>{if(!shown.some(w=>w.start===active))setActive(shown[0]?.start??null);},[day,all,active]);
 useEffect(()=>{if(!directLink||loading||!all.length)return;setDirectLink(false);if(all.length===1&&step==='find'&&!orderOpen)go('cut');},[directLink,loading,all,step,orderOpen,go]);
 useEffect(()=>{
  setQuoted(null);setQuoteError('');if(!cart.length||!court)return;
  const c=new AbortController();
  api<Quote>(`/api/courts/${court}/quote`,{mode,ranges:requestRanges(cart)},c.signal,editing48(court,cart.map(r=>r.start))).then(value=>{if(!c.signal.aborted)setQuoted({key:quoteKey,value});}).catch(e=>{if(!c.signal.aborted)setQuoteError(friendlyError(e,'quote'));});
  return()=>c.abort();
 },[cart,court,mode,quoteRetry]);

 function chooseCourt(id:string){if(id===court)return;settle();setDirectLink(false);setLoading(true);setError('');setSegments([]);setDay('');setActive(null);restoreCart(id);setCartRevision(n=>n+1);setQuoted(null);setCourt(id);}
 function refreshRecordings(){setLoading(true);setError('');setSegments([]);setDay('');setActive(null);setRefresh(v=>v+1);}
 function add(){
  if(!candidate||selectionEnd-selectionStart<1)return;
  if(conflict){setSelectionNotice('');return;}
  if(hourCandidate){
   if(cart.length){setSelectionNotice('Para comprar esta hora completa, remova as outras jogadas ou use o botão Hora completa para substituir a seleção.');return;}
   changeCart([candidate]);tick();return;
  }
  if(cart.length&&mode==='full_hour'){setSelectionNotice('Remova a hora completa antes de adicionar outras jogadas.');return;}
  if(cart.length>=30){setSelectionNotice('Limite de 30 trechos.');return;}
  if(lengthSeconds([...cart,candidate])>3600){setSelectionNotice('Limite total de 60 minutos.');return;}
  changeCart([...cart,candidate].sort((a,b)=>a.start-b.start));setEdit(candidate);setDraft(null);tick();
 }
 /** Keeps a valid change before leaving the play; false when it cannot be kept. */
 function settle(){
  if(!change)return true;
  if(!change.ranges||!candidate)return false;
  changeCart(change.ranges);setEdit(candidate);return true;
 }
 /** Opens a cut of this court in the editor, in whichever recording holds it. */
 function openCut(r:Range,play:boolean,show:(range:Range)=>void){
  const w=all.find(w=>w.start<=r.start&&w.end>=r.end);if(!w||!settle())return;
  if(play&&cutting&&edited<0)setDraft(candidate);
  if(!play)setDraft(null);
  const local={start:(r.start-w.start)/1000,end:(r.end-w.start)/1000};
  if(w.start===selected?.start)show(local);
  setDay(w.day);setActive(w.start);setSelection({key:JSON.stringify([court,w.start,refresh]),range:local,cut:true});setEdit(play?r:null);tick();
 }
 function removePlay(show:(range:Range)=>void){
  const next=cart.filter((_,i)=>i!==edited);
  if(draft&&selected&&draft.start>=selected.start&&draft.end<=selected.end){const local={start:(draft.start-selected.start)/1000,end:(draft.end-selected.start)/1000};show(local);setSelection({key:selectionKey,range:local,cut:true});setEdit(null);setDraft(null);}
  else stopCut();
  changeCart(next);tick();
 }
 function stopCut(){setEdit(null);setSelection(s=>({...s,cut:false}));}
 function takeHour(hour:Range){
  if(!isFullHour(hour))return;
  if(cart.length&&!window.confirm('Substituir a seleção atual por esta hora completa?'))return;
  changeCart([{start:hour.start,end:hour.end}]);tick();
 }
 const openOrder=useCallback((open:boolean,library:boolean)=>{setOrderOpen(open);setLibraryOpen(library);},[]);
 const showPayment=useCallback((replace?:boolean)=>go('pay',replace),[go]);
 // A step replaces the whole small screen: move keyboard and reader focus along.
 const shownStep=useRef(step);
 useEffect(()=>{if(shownStep.current===step)return;shownStep.current=step;if(!wide)document.getElementById(`step-${step}`)?.focus({preventScroll:true});},[step,wide]);

 const courtState=contentState(courtsLoading,courtsError,courts.length);
 const recordingState=contentState(loading,error,days.length);
 // The exact same cut is already in the purchase, whenever it was added.
 const added=edited>=0&&!changed;
 const hourTaken=mode==='full_hour'&&cart[0]?.start===selected?.start;
 const count=mode==='full_hour'?'1 hora':`${cart.length} ${cart.length===1?'jogada':'jogadas'}`;
 const offer=quote?fullHourOffer(cart,all,quote.price_cents) as Range|null:null;
 const reachable:Record<Step,boolean>={find:true,cut:!!selected,pay:cart.length>0||orderOpen};
 const place=selected?`${courts.find(c=>c.id===court)?.name??''} · ${dayLabel(selected.day)}, ${hourLabel(selected).detail||hourLabel(selected).title}`:'';

 return <div className="app" data-step={step}>
  <header className="topbar">
   <a className="brand" href="/" aria-label="Rejogada, início"><Mark/><Wordmark/></a>
   <nav className="steps" aria-label="Etapas">{(['find','cut','pay'] as Step[]).map(s=><button type="button" key={s} aria-current={step===s&&!(s==='pay'&&libraryOpen)?'step':undefined} disabled={!reachable[s]} onClick={()=>{if(!settle())return;if(s==='pay')setCloseRequest(n=>n+1);go(s);}}>{stepNames[s]}</button>)}</nav>
   <button type="button" className="libraryToggle" onClick={()=>setLibraryRequest(n=>n+1)}><Icon name="videos"/><span>Meus vídeos</span></button>
  </header>
  <main>
   <div className="stage">
    <Finder courts={courts} court={court} days={days} day={day} hours={shown} active={active} loading={courtState!=='ready'||loading} courtsLoading={courtState==='loading'}
     onCourt={chooseCourt} onDay={setDay} onHour={start=>{settle();setActive(start);go('cut');}} onRefresh={refreshRecordings}/>
    {(courtState!=='ready'||recordingState!=='ready')&&<div className="stageStatus">
     {courtState==='loading'?null:courtState==='error'?<Notice kind="error" onRetry={()=>setCourtsRetry(v=>v+1)}>{courtsError}</Notice>:courtState==='empty'?<Notice onRetry={()=>setCourtsRetry(v=>v+1)} retryLabel="Atualizar quadras"><strong>Nenhuma quadra disponível no momento.</strong></Notice>
      :recordingState==='loading'?<Skeleton kind="recordings" label="Consultando gravações…"/>:recordingState==='error'?<Notice kind="error" onRetry={refreshRecordings}>{error}</Notice>
      :<Notice onRetry={refreshRecordings} retryLabel="Atualizar gravações"><strong>Ainda não há gravações nesta quadra.</strong> Volte mais tarde ou escolha outra.</Notice>}
    </div>}
    {recordingState==='ready'&&selected&&(editing||openedKey===selectionKey)&&<section className="cutter" id="step-cut" tabIndex={-1} aria-label="Cortar jogada">
     <ReplaySelection key={`${court}:${selected.start}:${refresh}`} court={court} place={place} window={selected} visible={editing} range={{start:selectionStart,end:selectionEnd}} cart={others} cutting={cutting} onRange={r=>{if(edited>=0&&!edit)setEdit(cart[edited]);setSelection({key:selectionKey,range:r,cut:true});}} onMove={r=>{if(r.start===selectionStart&&r.end===selectionEnd)return;if(edited>=0){settle();setEdit(null);}setSelection({key:selectionKey,range:r,cut:cutting&&edited<0});}} onPlace={()=>go('find')} requestPreview={requestPreview} actions={(begin,show)=><div className="cutActions">
      {mode==='replay'&&cart.length>0&&<PlayChips cart={cart} edited={edited} draft={cutting&&edited<0?candidate:draft} drafting={cutting&&edited<0} recordings={all} onPlay={r=>{if(r.start!==cart[edited]?.start)openCut(r,true,show);}} onDraft={()=>{if(draft)openCut(draft,false,show);}}/>}
      {conflict&&<p id="overlap-warning" className="error" role="alert">Este trecho repete a jogada de {clock(conflict.start)} a {clock(conflict.end)}. Mova o corte para outro momento.</p>}
      {!conflict&&change?.error&&<p className="error" role="alert">{change.error}</p>}
      {!conflict&&hourCandidate&&edited<0&&<p className="hint" role="status">O corte cobre uma hora completa e será cobrado como hora inteira (R$ 50,00).</p>}
      {selectionNotice&&<Notice kind="info">{selectionNotice}</Notice>}
      {!cutting?<button type="button" className="primary" onClick={()=>{setDraft(null);begin();}}><Icon name="cut"/>Começar recorte</button>
       :changed?<button type="button" className="primary addClip" onClick={()=>{if(settle())tick();}} disabled={!change?.ranges} aria-describedby={conflict?'overlap-warning':undefined}>Salvar jogada {edited+1}</button>
       :<button type="button" className="primary addClip" onClick={add} disabled={added||!candidate||selectionEnd-selectionStart<1||!!conflict} aria-describedby={conflict?'overlap-warning':undefined}>{added?(mode==='full_hour'?'✓ Hora completa adicionada':'✓ Jogada adicionada'):hourCandidate?'Adicionar hora completa · R$ 50':'Adicionar jogada'}</button>}
      {cutting&&edited>=0&&mode==='replay'?<div className="editActions">
        {changed?<button type="button" className="quiet" onClick={()=>{const r=cart[edited],local={start:(r.start-selected.start)/1000,end:(r.end-selected.start)/1000};show(local);setSelection({key:selectionKey,range:local,cut:true});}}>Desfazer</button>
         :<button type="button" className="quiet" onClick={()=>{if(draft)openCut(draft,false,show);else stopCut();}}>{draft?'Voltar ao corte atual':'Procurar outra jogada'}</button>}
        <button type="button" className="quiet" aria-label={`Excluir jogada ${edited+1}`} onClick={()=>removePlay(show)}><Icon name="trash"/>Excluir</button></div>
       :cutting?<button type="button" className="quiet" onClick={()=>{setDraft(null);stopCut();}}>{added?'Procurar outra jogada':'Descartar recorte'}</button>
       :isFullHour(selected)&&(hourTaken?<p className="hint" role="status">✓ Hora completa na sua compra</p>:<button type="button" className="quiet wholeHour" onClick={()=>takeHour(selected)}>Levar a hora completa · R$ 50</button>)}
     </div>}/>
    </section>}
   </div>
   <aside id="step-pay" className="purchase" tabIndex={-1} aria-label="Compra">
    <Checkout court={court} mode={mode} ranges={requestRanges(cart)} quote={quote} held={changed} revision={cartRevision} libraryRequest={libraryRequest} closeRequest={closeRequest} payment={payment} site={site} wide={wide} onOpen={openOrder} onShow={showPayment}
     onNew={clear=>{if(clear)changeCart([]);go(!clear&&cart.length&&selected?'cut':'find');}}>
     <div className="purchaseHead"><h2>Sua compra</h2>{cart.length>0&&<span>{count}</span>}</div>
     {cartNotice&&<Notice kind="info">{cartNotice}</Notice>}
     <Cart court={court} cart={cart} mode={mode} recordings={all} onChange={changeCart} onAddMore={()=>{stopCut();go(selected?'cut':'find');}} requestPreview={requestPreview}/>
     {offer&&<div className="offer"><p>A hora completa custa <strong>R$ 50,00</strong> e inclui todas estas jogadas.</p><button type="button" onClick={()=>takeHour(offer)}>Trocar pela hora</button></div>}
     {cart.length>0&&<div className="total"><span>Total <small>{elapsed(lengthSeconds(cart))} de vídeo</small></span><strong className="price">{quote?money(quote.price_cents):quoteError?'—':<span className="lightSpinner" role="status" aria-label="Calculando preço"/>}</strong></div>}
     {changed&&<Notice kind="info">A jogada {edited+1} tem um ajuste aberto no editor. Salve ou desfaça antes de pagar.</Notice>}
     {!quoteError&&<ExtraTime starts={cart.map(r=>r.start)}/>}
     {quoteError&&<Notice kind="error" onRetry={()=>setQuoteRetry(n=>n+1)} retryLabel="Calcular novamente">{quoteError}</Notice>}
    </Checkout>
   </aside>
  </main>
  {!wide&&step!=='pay'&&cart.length>0&&<div className="mobileCartBar"><div key={cart.length} className="mobileCartInfo"><strong>{quote?money(quote.price_cents):quoteError?'Preço indisponível':'Calculando…'}</strong><small>{count} · {elapsed(lengthSeconds(cart))}</small></div><button type="button" onClick={()=>{if(settle())go('pay');}}>Continuar<Icon name="next"/></button></div>}
  {welcome&&!tutorial&&(wide||step==='find')&&!cart.length&&!orderOpen&&<Welcome onShow={()=>{setWelcome(false);setTutorial(true);}} onClose={closeWelcome}/>}
  {tutorial&&<Tutorial onClose={()=>setTutorial(false)}/>}
  <footer><nav className="footerLinks" aria-label="Ajuda"><button type="button" className="quiet" onClick={()=>setTutorial(true)}>Ver tutorial</button>{site.recovery&&<button type="button" className="quiet" onClick={()=>setLibraryRequest(n=>n+1)}>Recuperar compra</button>}<a href="/termos" target="_blank">Termos</a><a href="/privacidade" target="_blank">Privacidade</a><a href="/atendimento" target="_blank">Atendimento</a>{site.instagram&&<p className="support">Precisa de ajuda? <Instagram href={site.instagram}/></p>}</nav><details className="siteHelp"><summary>Como funciona?</summary>
   <p>Escolha a quadra e o horário, comece um recorte de 30 segundos, ajuste as pontas e adicione a jogada. Nada entra na compra sem esse toque. As gravações ficam disponíveis por 48 horas, em horários estimados da arena.</p>
   <p>R$ 5,00 por minuto, proporcional à duração: 30 segundos custam R$ 2,50. Hora completa: R$ 50,00. O valor é confirmado antes do pagamento.</p>
   <p>O vídeo comprado fica disponível por 2 horas depois de pronto. {site.recovery?'Em outro aparelho, use Recuperar compra com o e-mail do pagamento. ':''}Em caso de falha, use o Atendimento.</p>
   {site.tutorial_video&&<p><a href={site.tutorial_video} target="_blank" rel="noopener noreferrer">Assistir ao tutorial em vídeo</a></p>}
   <p>{paymentNotice(payment)}</p></details></footer>
 </div>;
}
createRoot(document.getElementById('root')!).render(location.pathname==='/atendimento'?<Atendimento/>:<App/>);
