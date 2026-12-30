import {useEffect,useRef,useState} from 'react';
import TrimSlider from './TrimSlider';
import {Notice,Skeleton} from './Feedback';
import {friendlyError} from './feedback.mjs';
import {clock,dateKey,dayLabel} from './timeline.mjs';
import {Icon} from './icons';
import {previewSession,releaseVideo,nextPreviewPage,previousReusableStart} from './previewSession.mjs';
import {createMediaRecovery,resumePosition} from './mediaRecovery.mjs';
import {editCart,previewClip} from './cart.mjs';
type Range={start:number;end:number};
type Props={court:string;cart:Range[];recordings:Range[];mode:'replay'|'full_hour';onChange:(ranges:Range[])=>void;onAddMore:()=>void;requestPreview:(court:string,start:number,end:number,signal:AbortSignal)=>Promise<{url:string;local_url?:string}>};
const elapsed=(s:number)=>`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,'0')}`;
export default function Cart({court,cart,recordings,mode,onChange,onAddMore,requestPreview}:Props){
 const [open,setOpen]=useState<number|null>(null),[editing,setEditing]=useState<number|null>(null),[draft,setDraft]=useState<Range|null>(null),[editScope,setEditScope]=useState<Range|null>(null),[preview,setPreview]=useState<{url:string;local_url?:string;revision:number}|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const pending=useRef<AbortController|null>(null),video=useRef<HTMLVideoElement>(null),owner=useRef(Symbol('cart')),revision=useRef(0),playing=useRef(false),intended=useRef(false);
 const recovery=useRef(createMediaRecovery()),resume=useRef<number|null>(null);
 const [part,setPart]=useState<Range|null>(null);
 function stopMedia(){intended.current=false;resume.current=null;playing.current=false;pending.current?.abort();pending.current=null;releaseVideo(video.current);previewSession.release(owner.current);}
 function close(){stopMedia();setPart(null);setOpen(null);setEditing(null);setDraft(null);setEditScope(null);setPreview(null);setBusy(false);setError('');}
 useEffect(()=>{const hidden=()=>{if(document.hidden)previewSession.stop();};const pagehide=()=>previewSession.stop();document.addEventListener('visibilitychange',hidden);window.addEventListener('pagehide',pagehide);return()=>{document.removeEventListener('visibilitychange',hidden);window.removeEventListener('pagehide',pagehide);stopMedia();};},[]);
 useEffect(()=>{const node=video.current;return()=>releaseVideo(node);},[preview?.revision]);
 const key=JSON.stringify(cart);
 useEffect(()=>{close();},[key,court]);
 async function watch(r:Range,at=r.start,retry?:{page:Range;offset:number}){
   close();setOpen(r.start);setBusy(true);const controller=new AbortController();pending.current=controller;
   if(!retry)recovery.current.reset();resume.current=retry?.offset??null;
   const range=retry?.page??previewClip(r,at);setPart(range);previewSession.claim(owner.current,close);
   try{const result=await requestPreview(court,range.start,range.end,controller.signal);if(!controller.signal.aborted){intended.current=true;setPreview({url:result.url,local_url:result.local_url,revision:++revision.current});}}
   catch(e){if(!controller.signal.aborted)setError(friendlyError(e,'preview'));}
   finally{if(pending.current===controller){pending.current=null;setBusy(false);}}
 }
 function mediaError(r:Range,v:HTMLVideoElement){
   if(v!==video.current||!v.hasAttribute('src')||!part)return;
   const offset=resumePosition(v.currentTime,(part.end-part.start)/1000);
   if(preview?.local_url){resume.current=offset;setPreview({url:preview.local_url,revision:++revision.current});return;}
   const at=recovery.current.retry(v.error?.code??0,intended.current,document.hidden,offset,(part.end-part.start)/1000);
   if(at!==null&&!pending.current){void watch(r,part.start,{page:part,offset:at});return;}
   intended.current=false;playing.current=false;resume.current=offset;setError('Não foi possível reproduzir esta prévia.');
 }
 function retryMedia(r:Range){if(part){recovery.current.reset();void watch(r,part.start,{page:part,offset:resume.current??0});}else void watch(r);}
 if(!cart.length)return <div className="cartEmpty"><strong>Nenhuma jogada ainda</strong><p>Encontre o momento no vídeo e comece um recorte. Ele só entra na compra quando você adicionar.</p><dl><dt>Por minuto</dt><dd>R$ 5,00</dd><dt>Hora completa</dt><dd>R$ 50,00</dd></dl></div>;
 return <><div className="cartClips">{cart.map((r,i)=>{
   const recording=recordings.find(w=>w.start<=r.start&&w.end>=r.end);
   const candidate=editing===r.start&&draft&&recording?editCart(cart,i,draft,recording):null;
   // The editor uses seconds relative to a local window, not epoch milliseconds.
   const scope=recording&&editScope?{start:(editScope.start-recording.start)/1000,end:(editScope.end-recording.start)/1000}:null;
   const offset=draft&&recording?{start:(draft.start-recording.start)/1000,end:(draft.end-recording.start)/1000}:null;
   const name=mode==='full_hour'?'Hora completa':`Jogada ${i+1}`;
   return <article className="cartClip" key={r.start}><div className="cartRow">
    <button type="button" className="cartPlay" aria-label={`${open===r.start?'Fechar prévia':'Conferir'}: ${name.toLowerCase()}`} aria-expanded={open===r.start} onClick={()=>open===r.start?close():void watch(r)}><Icon name={open===r.start?'close':'play'}/></button>
    <div className="cartWhat"><strong>{name} <span>{elapsed((r.end-r.start)/1000)}</span></strong><small>{dayLabel(dateKey(r.start))}, {clock(r.start)} – {clock(r.end)}</small></div>
    {mode==='replay'&&<button type="button" className="quiet" disabled={!recording} aria-label={`Editar ${name.toLowerCase()}`} aria-expanded={editing===r.start} onClick={()=>{if(editing===r.start){close();return;}close();setEditing(r.start);setDraft({...r});if(recording)setEditScope({start:Math.max(recording.start,r.start-30000),end:Math.min(recording.end,r.end+30000)});}}>Editar</button>}
    <button type="button" className="quiet cartRemove" aria-label={`Remover ${name.toLowerCase()}`} title="Remover" onClick={()=>{close();onChange(cart.filter((_,j)=>i!==j));}}><Icon name="trash"/></button></div>
   {open===r.start&&<div className="cartPreview">{busy&&<><Skeleton kind="video" label="Preparando prévia…"/><small>Se o servidor estiver ocupado, tentaremos novamente.</small></>}{error&&<Notice kind="error" onRetry={()=>retryMedia(r)}>{error}</Notice>}{preview&&!error&&<video key={preview.revision} ref={video} src={preview.url} controls playsInline muted autoPlay preload="none" onLoadedMetadata={e=>{if(e.currentTarget===video.current&&resume.current!==null)e.currentTarget.currentTime=resumePosition(resume.current,e.currentTarget.duration);}} onPlaying={e=>{if(e.currentTarget===video.current)resume.current=null;}} onPlay={e=>{if(e.currentTarget===video.current){intended.current=true;playing.current=true;}}} onPause={e=>{if(e.currentTarget===video.current&&!e.currentTarget.ended&&!e.currentTarget.error){intended.current=false;playing.current=false;}}} onEnded={e=>{if(e.currentTarget!==video.current)return;const next=nextPreviewPage(part,r,playing.current&&e.currentTarget.ended,30000,1000);intended.current=false;playing.current=false;if(next&&!pending.current&&!document.hidden)void watch(r,next.start);}} onError={e=>mediaError(r,e.currentTarget)}/>} {part&&r.end-r.start>30000&&<><small>Prévia: {clock(part.start)} – {clock(part.end)}. O próximo trecho carrega automaticamente se continuar assistindo.</small><div className="seekButtons"><button type="button" disabled={busy||part.start<=r.start} onClick={()=>void watch(r,previousReusableStart(r,part.start,30000))}>−30 s</button><button type="button" disabled={busy||part.end>=r.end} onClick={()=>void watch(r,part.end)}>+30 s</button></div></>}</div>}
   {editing===r.start&&draft&&recording&&scope&&offset&&editScope&&<div className="cartEdit">{(editScope.start!==recording.start||editScope.end!==recording.end)&&<button type="button" className="quiet" onClick={()=>setEditScope(recording)}>Ver bloco inteiro</button>}<TrimSlider range={offset} scope={scope} saved={cart.filter((_,j)=>j!==i).map(x=>({start:(x.start-recording.start)/1000,end:(x.end-recording.start)/1000}))} position={null} labelTime={n=>clock(recording.start+n*1000)} onRange={x=>setDraft({start:recording.start+x.start*1000,end:recording.start+x.end*1000})} onDragStart={()=>{}} onSeek={()=>{}}/><small>{clock(draft.start)} – {clock(draft.end)} · {elapsed((draft.end-draft.start)/1000)}</small><div className="cartFine">{(['start','end'] as const).map(which=><div key={which}><span>{which==='start'?'Início':'Fim'}</span>{[-1,1].map(d=><button type="button" key={d} aria-label={`${which==='start'?'Início':'Fim'} ${d>0?'+':'−'}1 segundo`} disabled={draft[which]+d*1000<editScope.start||draft[which]+d*1000>editScope.end|| (which==='start'?draft.start+d*1000>=draft.end:draft.end+d*1000<=draft.start)} onClick={()=>setDraft({...draft,[which]:draft[which]+d*1000})}>{d>0?'+':'−'}1 s</button>)}</div>)}</div>{candidate?.error&&<p className="error" role="alert">{candidate.error}</p>}<div className="cartEditActions"><button type="button" className="secondary" onClick={close}>Cancelar</button><button type="button" className="primary" disabled={!candidate?.ranges} onClick={()=>{if(candidate?.ranges){close();onChange(candidate.ranges);}}}>Salvar ajuste</button></div></div>}
   </article>;
 })}</div><div className="cartMore">{mode==='replay'&&<button type="button" className="quiet addMore" onClick={onAddMore}>+ Cortar outra jogada</button>}{cart.length>1&&<button className="quiet" type="button" onClick={()=>{if(window.confirm('Remover todas as jogadas desta quadra?')){close();onChange([]);}}}>Limpar seleção</button>}</div></>;
}
