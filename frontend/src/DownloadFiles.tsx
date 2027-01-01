import {useEffect,useRef,useState} from 'react';
import {Notice} from './Feedback';
import {Icon} from './icons';
import {canBuffer,formatBytes,formatRemaining,transfer} from './download.mjs';
import {downloadError} from './feedback.mjs';
import {canPrepareShare,canShareFile,shareFile} from './share.mjs';
import {automaticFile,claimDownload,markSaved} from './autoDownload.mjs';
import {ticketExpiry,ticketExpired} from './library.mjs';
export type DownloadFile={name:string;url:string;size_bytes?:number;local_url?:string};
type Progress={received:number;total:number;rate:number;remaining:number};
type Result={name:string;url:string;file:File};
type Writable={write:(data:Uint8Array)=>Promise<void>;close:()=>Promise<void>;abort:()=>Promise<void>};
type Picker=(options:{suggestedName:string;types:{description:string;accept:Record<string,string[]>}[]})=>Promise<{createWritable:()=>Promise<Writable>}>;
function diskPicker(){return (window as unknown as {showSaveFilePicker?:Picker}).showSaveFilePicker;}
const label=(name:string)=>name==='hora-completa.mp4'?'Hora completa':name==='melhores-momentos.mp4'?'Melhores momentos':name.replace(/jogada-(\d+)\.mp4/,'Jogada $1');
export default function DownloadFiles({orderId,files,onBusy,renewFile}:{orderId:string;files:DownloadFile[];onBusy:(value:boolean)=>void;renewFile:(file:DownloadFile,signal:AbortSignal)=>Promise<string>}){
 const [current,setCurrent]=useState<string|null>(null),[progress,setProgress]=useState<Progress|null>(null),[message,setMessage]=useState(''),[error,setError]=useState(''),[result,setResult]=useState<Result|null>(null);
 const [renewing,setRenewing]=useState(false),[renewFailed,setRenewFailed]=useState(false);
 const [sharing,setSharing]=useState(false),[now,setNow]=useState(()=>Date.now());
 const shareInProgress=useRef(false);
 const running=useRef<AbortController|null>(null),objectUrl=useRef<string|null>(null),mounted=useRef(true);
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;running.current?.abort();if(objectUrl.current)URL.revokeObjectURL(objectUrl.current);};},[]);
 useEffect(()=>{setNow(Date.now());const timer=window.setInterval(()=>setNow(Date.now()),5000);return()=>window.clearInterval(timer);},[files]);
 const expiry=files.map(f=>ticketExpiry(f.url)).filter((v):v is number=>v!==null).sort((a,b)=>a-b)[0];
 const picker=typeof window!=='undefined'&&window.isSecureContext&&typeof diskPicker()==='function';
 const saved=()=>{try{markSaved(localStorage,orderId);}catch{/* optional */}};
 // Once, in one tab, with the page in view. If the browser refuses, nothing insists.
 useEffect(()=>{
   const attempt=async()=>{
     const file=automaticFile(files,navigator);
     if(!file||document.hidden||ticketExpired(file.url)||typeof navigator.locks?.request!=='function')return;
     const mine=await navigator.locks.request('arena-replay-download',()=>!document.hidden&&claimDownload(localStorage,orderId)).catch(()=>false);
     if(!mine)return;
     const link=document.createElement('a');link.href=file.url;link.download=file.name;link.referrerPolicy='no-referrer';
     document.body.append(link);link.click();link.remove();
     if(mounted.current)setMessage('Pedimos ao navegador para baixar o vídeo. Se o download não aparecer, toque em Salvar vídeo.');
   };
   const visible=()=>void attempt();
   visible();document.addEventListener('visibilitychange',visible);return()=>document.removeEventListener('visibilitychange',visible);
 },[files,orderId]);
 async function begin(file:DownloadFile,toDisk:boolean,forShare=false){
   if(running.current||shareInProgress.current||!file.size_bytes||(!toDisk&&!canBuffer(file.size_bytes)))return;
   const controller=new AbortController();running.current=controller;saved();onBusy(true);setCurrent(file.name);setProgress({received:0,total:file.size_bytes,rate:0,remaining:Infinity});setError('');setMessage('');setResult(null);
   if(objectUrl.current){URL.revokeObjectURL(objectUrl.current);objectUrl.current=null;}
   let writable:Writable|undefined;
   const chunks:Uint8Array<ArrayBuffer>[]=[];
   try{
     if(toDisk){const choose=diskPicker();if(!choose)throw new Error('Use o download do navegador.');const handle=await choose.call(window,{suggestedName:file.name,types:[{description:'Vídeo MP4',accept:{'video/mp4':['.mp4']}}]});controller.signal.throwIfAborted();writable=await handle.createWritable();}
     const url=ticketExpired(file.url)?await renewFile(file,controller.signal):file.url;
     await transfer(url,file.size_bytes,controller.signal,async chunk=>{if(writable)await writable.write(chunk);else chunks.push(new Uint8Array(chunk));},p=>{if(mounted.current)setProgress(p);},undefined,undefined,()=>renewFile(file,controller.signal));
     if(writable){await writable.close();writable=undefined;if(mounted.current)setMessage('Vídeo salvo com sucesso.');}
     else if(mounted.current){const prepared=new File(chunks,file.name,{type:'video/mp4'});const url=URL.createObjectURL(prepared);objectUrl.current=url;setResult({name:file.name,url,file:prepared});setMessage(forShare&&canShareFile(prepared,navigator)?'Vídeo pronto. Toque em Enviar agora.':'Transferência concluída. Toque em Salvar vídeo para finalizar.');}
   }catch(e){if(writable)await writable.abort().catch(()=>{});if(mounted.current){if(controller.signal.aborted||(e instanceof DOMException&&e.name==='AbortError'))setMessage('Download cancelado. Você pode tentar novamente.');else setError(downloadError(e));}}
   finally{running.current=null;if(mounted.current){setCurrent(null);setProgress(null);onBusy(false);}}
 }
 // Temporary links last ten minutes; renew them while the page is being viewed.
 async function refreshLinks(quietly:boolean){
   if(running.current||shareInProgress.current||!files.length)return;
   const controller=new AbortController();running.current=controller;setRenewing(true);onBusy(true);setError('');
   try{await renewFile(files[0],controller.signal);if(mounted.current&&!quietly)setMessage('Link renovado. Toque em Salvar vídeo.');}
   catch(e){if(mounted.current&&!controller.signal.aborted){setRenewFailed(true);if(!quietly)setError(downloadError(e));}}
   finally{running.current=null;if(mounted.current){setRenewing(false);onBusy(false);}}
 }
 const expired=expiry!==undefined&&expiry<=now;
 useEffect(()=>{setRenewFailed(false);},[files]);
 useEffect(()=>{if(expired&&!renewFailed&&!document.hidden)void refreshLinks(true);},[expired,renewFailed,now]);
 async function sharePrepared(file:File){
   if(running.current||shareInProgress.current)return;shareInProgress.current=true;setSharing(true);onBusy(true);setError('');setMessage('');
   try{await shareFile(file,navigator);if(mounted.current)setMessage('Compartilhamento concluído pelo sistema.');}
   catch(e){if(mounted.current){if(e instanceof DOMException&&e.name==='AbortError')setMessage('Compartilhamento cancelado.');else setError('Não foi possível compartilhar pelo site. Salve o vídeo e envie pelo aplicativo.');}}
   finally{shareInProgress.current=false;if(mounted.current){setSharing(false);onBusy(false);}}
 }
 return <div className="downloadFiles">
   {files.map(file=>{const active=current===file.name,small=canBuffer(file.size_bytes),managed=!!file.size_bytes&&(small||picker),prepared=result?.name===file.name?result:null,blocked=!!current||sharing||renewing,stale=!prepared&&ticketExpired(file.url,now);
    return <article key={file.name} className="downloadCard">
     <p className="downloadName"><strong>{label(file.name)}</strong><small>MP4 · {file.size_bytes?formatBytes(file.size_bytes):'Tamanho indisponível'}</small></p>
     {active&&progress?<div className="transferProgress"><div className="transferLine"><strong>{progress.received===progress.total?'Finalizando…':'Baixando vídeo…'}</strong><b>{Math.min(100,Math.floor(progress.received/progress.total*100))}%</b></div><progress aria-label="Progresso do download" value={progress.received} max={progress.total}/><div className="transferLine"><small>{formatBytes(progress.received)} de {formatBytes(progress.total)}{progress.rate>0?` · ${formatBytes(progress.rate)}/s`:''}</small><small>{formatRemaining(progress.remaining)}</small></div><button type="button" onClick={()=>running.current?.abort()}>Cancelar</button></div>:<>
     <div className="downloadActions">
      {/* A prepared copy is already on the device: saving it transfers nothing. */}
      <a className="button primary nativeDownload" href={blocked||stale?undefined:prepared?.url??file.url} download={file.name} aria-disabled={blocked||stale} referrerPolicy="no-referrer" onClick={e=>{if(blocked||(!prepared&&ticketExpired(file.url))){e.preventDefault();if(!blocked)void refreshLinks(false);}else saved();}}><Icon name="download"/>{renewing?'Renovando link…':'Salvar vídeo'}</a>
      {prepared&&canShareFile(prepared.file,navigator)?<button type="button" className="shareVideo" disabled={blocked} onClick={()=>void sharePrepared(prepared.file)}><Icon name="share"/>{sharing?'Abrindo…':'Enviar agora'}</button>:!prepared&&canPrepareShare(file.size_bytes,navigator,window.isSecureContext)?<button type="button" className="shareVideo" disabled={blocked} onClick={()=>void begin(file,false,true)}><Icon name="share"/>Compartilhar</button>:null}
     </div>
     {stale&&renewFailed&&<button type="button" disabled={blocked} onClick={()=>void refreshLinks(false)}>Renovar link</button>}
     {(managed||file.local_url)&&<details className="fold"><summary>Problemas para baixar?</summary><p>O download aparece na lista do navegador. Em arquivos grandes, prefira Wi-Fi. Baixar de novo não gera nova cobrança.</p>{managed&&<button type="button" disabled={blocked} onClick={()=>void begin(file,picker)}>Baixar com progresso</button>}{file.local_url&&!stale&&<a className="button" href={blocked?undefined:file.local_url} aria-disabled={blocked} download={file.name} referrerPolicy="no-referrer" onClick={saved}>Baixar pelo servidor da arena</a>}</details>}</>}
   </article>;})}
   {message&&<Notice kind="info">{message}</Notice>}{error&&<Notice kind="error">{error}</Notice>}
 </div>;
}
