import {useEffect,useRef,useState,type ReactNode} from 'react';
import {ageNotices,clock} from './timeline.mjs';
import EditorTimeline from './EditorTimeline';
import {Icon} from './icons';
import {trimMarker} from './selection.mjs';
import {tick} from './steps';
import {friendlyError} from './feedback.mjs';
import {fetchPreviewWithRetry} from './previewRetry.mjs';
import Filmstrip from './Filmstrip';
import ExtraTime from './ExtraTime';
import {scrubSchedule,scrubTarget} from './scrub.mjs';
import {canStart,fragments} from './fragments.mjs';
import {previewSession,releaseVideo} from './previewSession.mjs';
import {nextEditorBlock,selectedPosition,editorPriceCents,bufferedIntervals,avcCodec,seekSelection,startCut,playbackBounds,editorBufferTarget,editorDiscard,blockStart,wholeBlock,loadedAhead,finishedCut,seekBlock,blockAhead} from './editorBuffer.mjs';
type Range={start:number;end:number};
type Which='start'|'end';
// Longer than every wait the server admits; then the visitor may try again.
const BLOCK_TIMEOUT_MS=150000;
const JUMP_SETTLE_MS=300;
type Props={court:string;window:Range;range:Range;cart:Range[];place:string;visible:boolean;cutting:boolean;onPlace:()=>void;onMove:(range:Range)=>void;onRange:(range:Range)=>void;actions:(begin:()=>void,show:(range:Range)=>void)=>ReactNode;requestPreview:(court:string,start:number,end:number,signal:AbortSignal,onBusy?:(waiting:boolean)=>void,ahead?:boolean)=>Promise<{url:string;local_url?:string}>};
const elapsed=(s:number)=>`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,'0')}`;
const money=(cents:number)=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100);
function eventDone(target:EventTarget,success:string,failure:string,signal:AbortSignal){return new Promise<void>((resolve,reject)=>{
 if(signal.aborted){reject(new DOMException('Aborted','AbortError'));return;}
 const clean=()=>{target.removeEventListener(success,ok);target.removeEventListener(failure,bad);signal.removeEventListener('abort',abort);};
 const ok=()=>{clean();resolve();},bad=()=>{clean();reject(new Error('Não foi possível preparar o vídeo.'));},abort=()=>{clean();reject(new DOMException('Aborted','AbortError'));};
 target.addEventListener(success,ok,{once:true});target.addEventListener(failure,bad,{once:true});signal.addEventListener('abort',abort,{once:true});
});}
export default function ReplaySelection({court,window:recording,range,cart,place,visible,cutting,onPlace,onMove,onRange,actions,requestPreview}:Props){
 // An hour being recorded grows while it is open, but never under a finger.
 const [dragging,setDragging]=useState<Which|null>(null),[scrubbing,setScrubbing]=useState(false);
 const length=useRef(0);if(!dragging&&!scrubbing)length.current=Math.floor((recording.end-recording.start)/1000);
 const duration=length.current;
 const video=useRef<HTMLVideoElement>(null),owner=useRef(Symbol('editor'));
 const bounds=playbackBounds(range,cutting,duration);
 const rangeRef=useRef(bounds),cuttingRef=useRef(cutting),requestRef=useRef(requestPreview);rangeRef.current=bounds;cuttingRef.current=cutting;requestRef.current=requestPreview;
 const [position,setPosition]=useState(cutting?range.start:0),[playing,setPlaying]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[loadedRanges,setLoadedRanges]=useState<number[][]>([]);
 const [crowded,setCrowded]=useState(false),[opened,setOpened]=useState(false);
 const controls=useRef<{toggle:()=>void;pause:()=>void;hold:()=>void;edit:(r:Range,which:Which,final:boolean,late?:boolean)=>void;seek:(r:Range,n:number)=>void;grow:(n:number)=>void}>({toggle:()=>{},pause:()=>{},hold:()=>{},edit:()=>{},seek:()=>{},grow:()=>{}});
 useEffect(()=>{
  const v=video.current!;
  let total=duration,disposed=false,active=false,restart=true,initial=true,position=cuttingRef.current?rangeRef.current.start:0,pending:AbortController|null=null;
  let source:MediaSource|null=null,buffer:SourceBuffer|null=null,mime='',url='',native=false,nativePage:Range|null=null;
  let frame=0,scheduled=false,loadMs=0,waitMs=0;
  // Moment a handle asked for, and the block being loaded.
  let aim:number|null=null,loading:Range|null=null,forHandle=false,receiving=false;
  // Repeated distant jumps: the first loads at once, the next ones only when they stop.
  let lastJump=-Infinity,settled=0,settling=0;
  // Blocks used lately: the ones worth keeping when memory runs out.
  let recent:number[]=[];
  // Blocks given up halfway: what arrived stays and is used.
  let partial:Range[]=[];
  const used=(at:number)=>{const block=blockStart(at);recent=[block,...recent.filter(b=>b!==block)].slice(0,8);};
  const scrub=scrubSchedule();
  const covers=(block:Range|null,at:number)=>!!block&&at>=block.start&&at<block.end;
  const saveData=()=>Boolean((navigator as Navigator & {connection?:{saveData?:boolean}}).connection?.saveData);
  const updateLoaded=()=>setLoadedRanges(native?(nativePage?[[nativePage.start,nativePage.end]]:[]):buffer?bufferedIntervals(buffer.buffered):[]);
  const MSE=(window as typeof window & {ManagedMediaSource?:typeof MediaSource}).ManagedMediaSource??window.MediaSource;
  const inMemory=(at:number)=>native?covers(nativePage,at):!!buffer&&bufferedIntervals(buffer.buffered).some(([a,b])=>a<=at+.04&&b>at);
  const replaceUrl=(next:string)=>{releaseVideo(v);if(url)URL.revokeObjectURL(url);url=next;if(next)v.src=next;};
  const positionNow=()=>native&&nativePage?nativePage.start+v.currentTime:v.currentTime;
  // A block already prepared and on its way is kept: whoever pauses to cut needs it next.
  // One still waiting on the server is dropped, and nothing new is asked while paused.
  function pause(drop=false){active=false;initial=false;v.pause();if(drop||!receiving||native)pending?.abort();setPlaying(false);setBusy(false);}
  function resetBuffer(){source=null;buffer=null;mime='';nativePage=null;replaceUrl('');partial=[];setLoadedRanges([]);}
  function close(){pause(true);scrub.clear();restart=true;resetBuffer();previewSession.release(owner.current);}
  function stopAtEnd(){const end=rangeRef.current.end;pause();restart=true;position=end;setPosition(end);if(native&&nativePage)v.currentTime=Math.min(v.duration||0,Math.max(0,end-nativePage.start));else if(source&&v.readyState)v.currentTime=end;}
  function fail(e:unknown){if(disposed)return;pause(true);setError(friendlyError(e,'preview'));}
  function schedule(){if(scheduled||disposed)return;scheduled=true;queueMicrotask(()=>{scheduled=false;void pump();});}
  async function showWhole(data:Uint8Array<ArrayBuffer>[],part:Range,signal:AbortSignal){
    nativePage=part;const loaded=eventDone(v,'loadedmetadata','error',signal);replaceUrl(URL.createObjectURL(new Blob(data,{type:'video/mp4'})));await loaded;if(signal.aborted)return;v.currentTime=Math.max(0,position-part.start);
  }
  async function append(data:Uint8Array<ArrayBuffer>,type:string,part:Range,signal:AbortSignal){
    // A player that stopped working, or that cannot change format, starts again.
    if(source&&(v.error||source.readyState!=='open'||mime!==type&&typeof buffer?.changeType!=='function'))resetBuffer();
    if(!source){source=new MSE();const opened=eventDone(source,'sourceopen','sourceclose',signal);replaceUrl(URL.createObjectURL(source));await opened;if(signal.aborted)return;source.duration=total;buffer=source.addSourceBuffer(type);mime=type;}
    if(!buffer||!source||source.readyState!=='open')throw new Error('Player indisponível.');
    if(buffer.updating)await eventDone(buffer,'updateend','error',signal);
    if(signal.aborted)return;
    if(mime!==type){buffer.changeType(type);mime=type;}
    if(source.duration<part.end)source.duration=total;
    if(buffer.timestampOffset!==part.start)buffer.timestampOffset=part.start;
    const appended=eventDone(buffer,'updateend','error',signal);buffer.appendBuffer(data);await appended;
  }
  async function discard(parts:number[][],signal:AbortSignal){
    for(const [from,to] of parts){if(!buffer)return;const done=eventDone(buffer,'updateend','error',signal);buffer.remove(from,to);await done;}
  }
  // Pausing before playback starts rejects play(): that is not a failure.
  function play(){void v.play().catch(e=>{if(active&&(e as Error)?.name!=='AbortError')fail(e);});}
  /** After each piece: show the wanted moment as soon as it is here, and start playing
   * once there is enough video for it to go on. */
  function arrived(enough:boolean,target:number|null,had:boolean){
    updateLoaded();
    if(scrub.target!==null){
      if(!active&&inMemory(scrub.target)&&!(had&&target===scrub.target)){scrub.move(scrub.target,{loaded:true,final:true});follow();setBusy(false);}
      return;
    }
    if(!inMemory(position))return;
    if((restart||v.paused)&&Math.abs(v.currentTime-position)>.15)v.currentTime=position;
    if(!active)setBusy(false);
    else if(v.paused&&enough){restart=false;setBusy(false);play();}
  }
  async function pump(){
    if(disposed||pending||document.hidden||(!active&&!initial&&aim===null)||(initial&&!active&&performance.now()<settled))return;
    settled=0;
    const handle=active||initial?null:aim;aim=null;
    const bounds=rangeRef.current;
    const current=Math.max(bounds.start,Math.min(bounds.end,position));
    const loaded=native?(nativePage?[[nativePage.start,nativePage.end]]:[]):buffer?bufferedIntervals(buffer.buffered):[];
    // Native fallback loads only when the previous block finishes; MSE prefetches while playing.
    if(native&&active&&nativePage&&current<nativePage.end-.08&&current>=nativePage.start&&!restart)return;
    // Whole clock blocks for a handle: they are the ones already prepared and shared.
    // The same for a jump: clipped at the cut, it would be encoded for this visitor alone.
    const next=handle!==null?(inMemory(handle)?null:seekBlock({start:0,end:total},handle)):nextEditorBlock(initial?{start:0,end:total}:bounds,current,loaded,active,initial,editorBufferTarget(loadMs,saveData(),waitMs));
    if(!next){initial=false;return;}
    const part=wholeBlock(next,partial);
    const controller=new AbortController();pending=controller;receiving=false;loading=part;forHandle=handle!==null;
    const limit=setTimeout(()=>{if(pending===controller)fail(new Error('Tempo esgotado.'));},BLOCK_TIMEOUT_MS);
    const wasInitial=initial;initial=false;
    const started=performance.now(),onBusy=()=>{if(pending===controller)setCrowded(true);};
    if(handle!==null||!loaded.some(([a,b])=>a<=current+.1&&b>current+.1))setBusy(true);
    try{
      const result=await requestRef.current(court,recording.start+part.start*1000,recording.start+part.end*1000,controller.signal,onBusy,handle===null&&blockAhead(current,loaded));
      receiving=true;waitMs=performance.now()-started;
      // Until the last piece arrives; it stays here if this download is given up.
      partial=[part,...partial.filter(p=>p.start!==part.start)].slice(0,8);
      const signal=controller.signal;
      let feeding=false;
      async function receive(path:string){
        const response=await fetchPreviewWithRetry(path,{signal,referrerPolicy:'no-referrer'},undefined,undefined,undefined,onBusy);if(!response.ok)throw new Error(`HTTP ${response.status}`);
        const whole:Uint8Array<ArrayBuffer>[]=[],begun=performance.now();let type='';
        for await(const piece of fragments(response)){
          if(signal.aborted||disposed)return;
          if(!type){type=`video/mp4; codecs="${avcCodec(piece)}"`;if(!native&&(!MSE||!MSE.isTypeSupported(type)))native=true;}
          // Without MediaSource the browser needs the complete file.
          if(native){whole.push(piece);continue;}
          const target=scrub.target,had=target!==null&&inMemory(target);
          feeding=true;await append(piece,type,part,signal);feeding=false;
          if(signal.aborted||disposed)return;
          const now=buffer?bufferedIntervals(buffer.buffered):[];
          arrived(canStart(loadedAhead(now,position),loadedAhead(now,part.start),performance.now()-begun),target,had);
        }
        if(native)await showWhole(whole,part,signal);
      }
      try{await receive(result.url);}catch(e){if(!result.local_url||signal.aborted||feeding)throw e;await receive(result.local_url);}
      if(signal.aborted||disposed)return;
      receiving=false;partial=partial.filter(p=>p.start!==part.start);
      const elapsedLoad=performance.now()-started;loadMs=loadMs===0?elapsedLoad:loadMs*.7+elapsedLoad*.3;updateLoaded();setOpened(true);
      if(native){
        if(!active&&scrub.target!==null&&inMemory(scrub.target)){scrub.move(scrub.target,{loaded:true,final:true});follow();}
        if(active){if(restart||wasInitial){v.currentTime=Math.max(0,position-part.start);restart=false;}if(v.paused)play();}
      }else if(buffer){
        // Everything of this block is here: nothing else to wait for.
        arrived(true,scrub.target,true);
        used(part.start);if(cuttingRef.current)used(rangeRef.current.start);used(position);
        await discard(editorDiscard(bufferedIntervals(buffer.buffered),position,recent),signal);updateLoaded();
      }
      if(!active&&wasInitial)setPosition(position);
    }catch(e){
      if(source&&!buffer){source=null;mime='';replaceUrl('');}
      if(native&&v.readyState===0){nativePage=null;replaceUrl('');}
      if(!controller.signal.aborted&&!disposed)fail(e);
    }
    finally{clearTimeout(limit);if(pending===controller){pending=null;loading=null;forHandle=false;receiving=false;if(!disposed){setBusy(false);setCrowded(false);if(active||initial)schedule();}}}
  }
  function tick(){
    if(disposed)return;
    follow();
    if(!active)return;
    if(!v.paused)position=positionNow();
    const bounds=rangeRef.current;
    // HAVE_FUTURE_DATA = 3: below it, a playing element has nothing left to show.
    const starved=!pending&&!v.paused&&!v.seeking&&v.readyState<3;
    if(finishedCut(bounds,position,starved&&!native&&buffer?bufferedIntervals(buffer.buffered):[],starved&&!native)){stopAtEnd();return;}
    setPosition(Math.floor(Math.max(bounds.start,Math.min(bounds.end,position))));
    // Playing faster than the block arrives: say so instead of looking frozen.
    if(pending&&!v.paused&&!v.seeking)setBusy(v.readyState<3);
    schedule();
  }
  function loop(){tick();if(!disposed)frame=requestAnimationFrame(loop);}
  function toggle(){
    if(active){pause();return;}
    if(disposed||document.hidden)return;
    scrub.clear();aim=null;previewSession.claim(owner.current,close);setError('');
    const bounds=rangeRef.current;position=selectedPosition(bounds,position,restart&&cuttingRef.current);setPosition(position);
    active=true;initial=false;setPlaying(true);
    const ready=native?nativePage&&position>=nativePage.start&&position<nativePage.end-.04:buffer&&bufferedIntervals(buffer.buffered).some(([a,b])=>a<=position+.1&&b>position+.04);
    if(ready){v.currentTime=native&&nativePage?position-nativePage.start:position;restart=false;used(position);play();}
    // The block on its way may not hold the beginning of the cut: that one goes first.
    else if(pending&&!covers(loading,position))pending.abort();
    schedule();
  }
  // A handle uses the same player: seek at once inside the loaded video, or load
  // one block when the finger leaves. It never starts playback.
  function edit(next:Range,which:Which,final:boolean,late=false){
    // Released by the keyboard after a pause: playing or jumping meanwhile replaced it.
    if(late&&scrub.target===null)return;
    if(active)pause();
    const target=scrubTarget(next,which),loaded=inMemory(target.at);
    if(settled){settled=0;initial=false;clearTimeout(settling);}  // the handle replaces a jump still waiting
    rangeRef.current=next;restart=true;position=target.second;setPosition(position);setError('');
    scrub.move(target.at,{loaded,final});
    // The definitive point does not wait for a block it does not need, and
    // nobody else depends on it: the server finishes only what already started.
    if(loaded)setBusy(false);
    if(final&&pending){if(covers(loading,target.at)){if(!loaded)setBusy(true);}else if(forHandle||!loaded)pending.abort();}
    follow();
  }
  function show(at:number){v.currentTime=native&&nativePage?Math.max(0,at-nativePage.start):at;}
  function follow(){
    const at=scrub.target;if(at===null||active)return;
    const now=performance.now();
    if(scrub.seekDue(now,v.seeking))show(at);
    else if(scrub.stalled(now,v.seeking))show(Math.max(0,at-.1));
    if(scrub.fetchDue(!!pending)){aim=at;schedule();}
  }
  function seek(next:Range,at:number){
    pause();scrub.clear();previewSession.claim(owner.current,close);rangeRef.current=next;position=at;restart=false;setPosition(at);setError('');
    const ready=native?nativePage&&at>=nativePage.start&&at<nativePage.end-.04:buffer&&bufferedIntervals(buffer.buffered).some(([a,b])=>a<=at+.04&&b>at+.04);
    if(ready){used(at);v.currentTime=native&&nativePage?at-nativePage.start:at;return;}
    // A distant jump keeps the loaded blocks, and the last picture stays on screen
    // until the new moment arrives. If it is already on its way, just wait for it.
    if(pending&&!pending.signal.aborted&&covers(loading,at)){setBusy(true);return;}
    pending?.abort();
    initial=true;
    const now=performance.now();settled=now-lastJump<JUMP_SETTLE_MS?now+JUMP_SETTLE_MS:0;lastJump=now;
    clearTimeout(settling);if(settled)settling=window.setTimeout(()=>{settled=0;schedule();},JUMP_SETTLE_MS);else schedule();
  }
  // The last block ended with the recording of that moment: what follows is asked as the
  // whole block, already prepared for everyone, and not as a piece for this visitor.
  function grow(next:number){
    const last={start:blockStart(total),end:Math.min(next,blockStart(total)+30)};
    if(next>total&&last.start<total)partial=[last,...partial.filter(p=>p.start!==last.start)].slice(0,8);
    total=next;
  }
  controls.current={toggle,pause,hold:()=>{if(active)pause();},edit,seek,grow};
  const ended=()=>{if(!active)return;if(native&&nativePage){position=nativePage.end;if(position>=rangeRef.current.end-.04)stopAtEnd();else{restart=true;schedule();}}else stopAtEnd();};
  const mediaError=()=>{if(!disposed&&v.error)fail(new Error('Falha na reprodução.'));};
  const hidden=()=>{if(document.hidden)close();};
  const pagehide=()=>close();
  v.addEventListener('ended',ended);v.addEventListener('error',mediaError);document.addEventListener('visibilitychange',hidden);window.addEventListener('pagehide',pagehide);
  frame=requestAnimationFrame(loop);previewSession.claim(owner.current,close);schedule();
  return()=>{disposed=true;clearTimeout(settling);cancelAnimationFrame(frame);v.removeEventListener('ended',ended);v.removeEventListener('error',mediaError);document.removeEventListener('visibilitychange',hidden);window.removeEventListener('pagehide',pagehide);pending?.abort();releaseVideo(v);if(url)URL.revokeObjectURL(url);previewSession.release(owner.current);};
 },[court,recording.start]);
 useEffect(()=>{controls.current.grow(duration);},[duration]);
 // Leaving the cutting step pauses playback but keeps the loaded blocks.
 useEffect(()=>{if(!visible)controls.current.pause();},[visible]);
 // Desktop shortcuts. Form fields, buttons and sliders keep their own keys.
 const keys=useRef<(e:KeyboardEvent)=>void>(()=>{});
 keys.current=e=>{
  if(!visible||e.ctrlKey||e.metaKey||e.altKey||(e.target instanceof Element&&e.target.closest('input,textarea,select,button,a,summary,dialog,video')))return;
  const key=e.key.toLowerCase();
  if(key===' '){e.preventDefault();controls.current.toggle();return;}
  if(key==='i'&&!cutting){begin();return;}
  if((key==='i'||key==='o')&&cutting){const next=trimMarker(range,key==='i'?'start':'end',position,{start:0,end:duration});if(next.start!==range.start||next.end!==range.end)change(next,key==='i'?'start':'end',true);return;}
  if(key==='arrowleft'||key==='arrowright'){e.preventDefault();const at=position+(key==='arrowleft'?-1:1)*(e.shiftKey?5:1);if(cutting)controls.current.seek(range,Math.max(range.start,Math.min(range.end-1,at)));else navigate(at);}
 };
 useEffect(()=>{const handle=(e:KeyboardEvent)=>keys.current(e);window.addEventListener('keydown',handle);return()=>window.removeEventListener('keydown',handle);},[]);
 function change(next:Range,which:Which,final=false){controls.current.edit(next,which,final);onRange(next);}
 // Until this is called nothing is selected: the visitor is only watching.
 function begin(){tick();change(startCut(position,duration),'start',true);}
 function navigate(at:number){
  if(!cutting){controls.current.seek(bounds,Math.max(0,Math.min(duration-1,Math.round(at))));return;}
  const target=seekSelection(range,at,duration);controls.current.seek(target.range,target.position);onMove(target.range);}
 // The last picture stays while another part loads; before the first there is none.
 const picture=loadedRanges.length>0;
 const time=(n:number)=>clock(recording.start+Math.round(n)*1000);
 const saved=cart.map(r=>({start:(r.start-recording.start)/1000,end:(r.end-recording.start)/1000}));
 return <div className="replaySelection">
  <button type="button" className="place" onClick={onPlace}><span>{place}</span><b>Trocar</b></button>
  <div className={`player replayPlayer${busy?' loading':''}`} onClick={()=>controls.current.toggle()}>
   <video ref={video} playsInline muted preload="none" disableRemotePlayback aria-label="Vídeo da jogada"/>
   {!playing&&!busy&&!dragging&&!error&&<span className="playGlyph" aria-hidden="true"><Icon name="play"/></span>}
   {dragging&&<span className="dragTime" aria-hidden="true"><small>{dragging==='start'?'Início':'Fim'}</small>{time(range[dragging])}</span>}
   {busy&&<div className={picture?'playerOverlay overPicture':'playerOverlay'} role="status"><span className="replaySpinner" aria-hidden="true"/><span>{crowded?'Muita gente assistindo agora. Seu vídeo abre em instantes, sem precisar tocar.':picture?'Carregando este trecho':'Carregando vídeo'}</span></div>}
  </div>
  {error&&<p className="error" role="alert">{error} Toque em reproduzir para tentar novamente.</p>}
  <div className="editorTransport"><button type="button" className="editorPlay" aria-label={playing?'Pausar':'Reproduzir'} onClick={()=>controls.current.toggle()}><Icon name={playing?'pause':'play'}/></button><strong>{time(position)}</strong>
   {cutting?<div className="selectionSummary" aria-live="polite"><span><strong>{elapsed(range.end-range.start)}</strong><small>{time(range.start)} – {time(range.end)}</small></span><b>{money(editorPriceCents(range,range.end-range.start===3600))}</b></div>:<span className="rate">R$ 5 por minuto</span>}</div>
  <EditorTimeline duration={duration} range={range} saved={saved} position={position} buffered={loadedRanges} visible={visible} cutting={cutting} time={time} onDragging={setDragging} onScrubbing={setScrubbing} onSeek={navigate} onDragStart={()=>controls.current.hold()} onRange={change} onRelease={(r,which,late)=>controls.current.edit(r,which,true,late)}
   pictures={(scroller,rail)=><Filmstrip court={court} start={recording.start/1000} duration={duration} ready={opened} scroller={scroller} rail={rail}/>}/>
  <p className="hint trimHint">{cutting?'Arraste as pontas para ajustar a jogada.':'Encontre o momento na barra e comece o recorte.'}<span className="keyHint">{cutting?<><kbd>I</kbd> início <kbd>O</kbd> fim <kbd>Espaço</kbd> reproduz</>:<><kbd>←</kbd><kbd>→</kbd> navegar <kbd>I</kbd> recortar <kbd>Espaço</kbd> reproduz</>}</span></p>
  <ExtraTime starts={error?[]:[recording.start+(cutting?range.start:position)*1000]}>{ageNotices(recording).map(text=><p className="hint ageNotice" key={text}>{text}</p>)}</ExtraTime>
  {actions(begin,r=>controls.current.seek(r,r.start))}
 </div>;
}
