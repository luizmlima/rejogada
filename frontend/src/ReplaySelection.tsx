import {useEffect,useRef,useState,type ReactNode} from 'react';
import {clock} from './timeline.mjs';
import EditorTimeline from './EditorTimeline';
import {Icon} from './icons';
import {trimMarker} from './selection.mjs';
import {tick} from './steps';
import {friendlyError} from './feedback.mjs';
import {fetchPreviewWithRetry} from './previewRetry.mjs';
import Filmstrip from './Filmstrip';
import {frames,strips} from './editorImages';
import {stripPath,tileAt} from './filmstrip.mjs';
import {framePath,scrubSchedule,scrubTarget} from './scrub.mjs';
import {previewSession,releaseVideo} from './previewSession.mjs';
import {nextEditorBlock,selectedPosition,editorPriceCents,bufferedIntervals,avcCodec,seekSelection,startCut,playbackBounds,editorBufferTarget,editorEvictBefore,finishedCut,seekBlock} from './editorBuffer.mjs';
type Range={start:number;end:number};
type Which='start'|'end';
const MODE:string=(import.meta as unknown as {env:Record<string,string>}).env.VITE_SCRUB??'video';
/** A picture over the video: the exact frame, or the nearest one of the timeline until it arrives. */
type Still={url:string;index?:number};
type Props={court:string;window:Range;range:Range;cart:Range[];place:string;visible:boolean;cutting:boolean;onPlace:()=>void;onMove:(range:Range)=>void;onRange:(range:Range)=>void;actions:(begin:()=>void)=>ReactNode;requestPreview:(court:string,start:number,end:number,signal:AbortSignal,kind?:'still')=>Promise<{url:string;local_url?:string}>};
const elapsed=(s:number)=>`${Math.floor(s/60)}:${String(Math.floor(s%60)).padStart(2,'0')}`;
const money=(cents:number)=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100);
function eventDone(target:EventTarget,success:string,failure:string,signal:AbortSignal){return new Promise<void>((resolve,reject)=>{
 if(signal.aborted){reject(new DOMException('Aborted','AbortError'));return;}
 const clean=()=>{target.removeEventListener(success,ok);target.removeEventListener(failure,bad);signal.removeEventListener('abort',abort);};
 const ok=()=>{clean();resolve();},bad=()=>{clean();reject(new Error('Não foi possível preparar o vídeo.'));},abort=()=>{clean();reject(new DOMException('Aborted','AbortError'));};
 target.addEventListener(success,ok,{once:true});target.addEventListener(failure,bad,{once:true});signal.addEventListener('abort',abort,{once:true});
});}
export default function ReplaySelection({court,window:recording,range,cart,place,visible,cutting,onPlace,onMove,onRange,actions,requestPreview}:Props){
 const duration=Math.floor((recording.end-recording.start)/1000);
 const video=useRef<HTMLVideoElement>(null),owner=useRef(Symbol('editor'));
 const bounds=playbackBounds(range,cutting,duration);
 const rangeRef=useRef(bounds),cuttingRef=useRef(cutting),requestRef=useRef(requestPreview);rangeRef.current=bounds;cuttingRef.current=cutting;requestRef.current=requestPreview;
 const [position,setPosition]=useState(0),[playing,setPlaying]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[loadedRanges,setLoadedRanges]=useState<number[][]>([]);
 const [dragging,setDragging]=useState<Which|null>(null),[still,setStill]=useState<Still|null>(null),[opened,setOpened]=useState(false);
 const controls=useRef<{toggle:()=>void;pause:()=>void;hold:()=>void;edit:(r:Range,which:Which,final:boolean)=>void;seek:(r:Range,n:number)=>void}>({toggle:()=>{},pause:()=>{},hold:()=>{},edit:()=>{},seek:()=>{}});
 useEffect(()=>{
  const v=video.current!;
  let disposed=false,active=false,restart=true,initial=true,position=0,pending:AbortController|null=null;
  let source:MediaSource|null=null,buffer:SourceBuffer|null=null,mime='',url='',native=false,nativePage:Range|null=null;
  let frame=0,evicting=false,scheduled=false,loadMs=0;
  let covered=false,wanted='',released=false,aim:number|null=null,aimed:Range|null=null;
  const scrub=scrubSchedule(),origin=recording.start/1000;
  const saveData=()=>Boolean((navigator as Navigator & {connection?:{saveData?:boolean}}).connection?.saveData);
  const updateLoaded=()=>setLoadedRanges(native?(nativePage?[[nativePage.start,nativePage.end]]:[]):buffer?bufferedIntervals(buffer.buffered):[]);
  const MSE=(window as typeof window & {ManagedMediaSource?:typeof MediaSource}).ManagedMediaSource??window.MediaSource;
  const inMemory=(at:number)=>native?!!nativePage&&at>=nativePage.start&&at<nativePage.end:!!buffer&&bufferedIntervals(buffer.buffered).some(([a,b])=>a<=at+.04&&b>at);
  const cover=(next:Still|null)=>{covered=!!next;setStill(next);};
  function forget(){scrub.clear();aim=null;if(wanted){frames.cancel(wanted);wanted='';}}
  const replaceUrl=(next:string)=>{releaseVideo(v);if(url)URL.revokeObjectURL(url);url=next;if(next)v.src=next;};
  const positionNow=()=>native&&nativePage?nativePage.start+v.currentTime:v.currentTime;
  function pause(){active=false;initial=false;v.pause();pending?.abort();setPlaying(false);setBusy(false);}
  function resetBuffer(){source=null;buffer=null;mime='';nativePage=null;evicting=false;replaceUrl('');setLoadedRanges([]);}
  function close(){pause();forget();restart=true;resetBuffer();previewSession.release(owner.current);}
  function stopAtEnd(){const end=rangeRef.current.end;pause();restart=true;position=end;setPosition(end);if(native&&nativePage)v.currentTime=Math.min(v.duration||0,Math.max(0,end-nativePage.start));else if(source&&v.readyState)v.currentTime=end;}
  function fail(e:unknown){if(disposed)return;pause();setError(friendlyError(e,'preview'));}
  function schedule(){if(scheduled||disposed)return;scheduled=true;queueMicrotask(()=>{scheduled=false;void pump();});}
  async function append(data:ArrayBuffer,part:Range,signal:AbortSignal){
    const type=`video/mp4; codecs="${avcCodec(data)}"`;
    if(!native&&(!MSE||!MSE.isTypeSupported(type)))native=true;
    if(native){nativePage=part;const loaded=eventDone(v,'loadedmetadata','error',signal);replaceUrl(URL.createObjectURL(new Blob([data],{type:'video/mp4'})));await loaded;if(signal.aborted)return;v.currentTime=Math.max(0,position-part.start);return;}
    if(!source){source=new MSE();const opened=eventDone(source,'sourceopen','sourceclose',signal);replaceUrl(URL.createObjectURL(source));await opened;if(signal.aborted)return;source.duration=duration;buffer=source.addSourceBuffer(type);mime=type;}
    if(!buffer||!source||source.readyState!=='open')throw new Error('Player indisponível.');
    if(buffer.updating)await eventDone(buffer,'updateend','error',signal);
    if(signal.aborted)return;
    if(mime!==type){if(typeof buffer.changeType!=='function')throw new Error('O formato da gravação mudou.');buffer.changeType(type);mime=type;}
    buffer.timestampOffset=part.start;
    const appended=eventDone(buffer,'updateend','error',signal);buffer.appendBuffer(data);await appended;
    if(signal.aborted)return;
    if(Math.abs(v.currentTime-position)>.15&&(restart||v.paused))v.currentTime=position;
  }
  async function pump(){
    if(disposed||pending||evicting||document.hidden||(!active&&!initial&&aim===null))return;
    const handle=!active&&aim!==null;
    const bounds=rangeRef.current;
    const current=Math.max(bounds.start,Math.min(bounds.end,position));
    const loaded=native?(nativePage?[[nativePage.start,nativePage.end]]:[]):buffer?bufferedIntervals(buffer.buffered):[];
    // Native fallback loads only when the previous block finishes; MSE prefetches while playing.
    if(native&&active&&nativePage&&current<nativePage.end-.08&&current>=nativePage.start&&!restart)return;
    const part=handle?(inMemory(aim!)?null:seekBlock({start:0,end:duration},aim!)):nextEditorBlock(bounds,current,loaded,active,initial,editorBufferTarget(loadMs,saveData()));
    if(!part){initial=false;aim=null;return;}
    const controller=new AbortController();pending=controller;aimed=active?null:part;
    const wasInitial=initial;initial=false;
    const started=performance.now();
    if(handle||!loaded.some(([a,b])=>a<=current+.1&&b>current+.1))setBusy(true);
    try{
      const result=await requestRef.current(court,recording.start+part.start*1000,recording.start+part.end*1000,controller.signal);
      async function read(path:string){const response=await fetchPreviewWithRetry(path,{signal:controller.signal,referrerPolicy:'no-referrer'});if(!response.ok)throw new Error(`HTTP ${response.status}`);return response.arrayBuffer();}
      let data:ArrayBuffer;
      try{data=await read(result.url);}catch(e){if(!result.local_url||controller.signal.aborted)throw e;data=await read(result.local_url);}
      if(controller.signal.aborted||disposed)return;
      await append(data,part,controller.signal);if(controller.signal.aborted||disposed)return;
      const elapsedLoad=performance.now()-started;loadMs=loadMs===0?elapsedLoad:loadMs*.7+elapsedLoad*.3;updateLoaded();setOpened(true);
      // A handle's block may not hold the start of the cut: play waits for its own.
      if(aim!==null&&!active&&inMemory(aim)){show(aim);aim=null;}
      if(active&&handle&&!inMemory(position)){/* pumped below */}
      else if(active){if(restart||wasInitial){v.currentTime=native?Math.max(0,position-part.start):position;restart=false;}if(v.paused)await v.play();}
      else if(wasInitial){setPosition(position);}
    }catch(e){
      if(source&&!buffer){source=null;mime='';replaceUrl('');}
      if(native&&v.readyState===0){nativePage=null;replaceUrl('');}
      if(!controller.signal.aborted&&!disposed)fail(e);
    }
    finally{if(pending===controller){pending=null;aimed=null;if(!disposed){setBusy(false);if(active||initial||aim!==null)schedule();}}}
  }
  // Show the handle's moment with what is already here; ask for one picture only
  // when the finger rests or leaves. Video is never transferred by a handle.
  function show(at:number){if(native&&nativePage)v.currentTime=Math.min(at-nativePage.start,Math.max(0,(v.duration||0)-.01));else v.currentTime=at;}
  function follow(){
    const target=scrub.target;if(!target)return;
    const now=performance.now();
    if(scrub.seekDue(now,v.seeking))show(target.at);
    if(scrub.fetchDue(now)){
      if(MODE==='video'||MODE==='hybrid'&&released){aim=target.at;schedule();return;}
      const path=framePath(court,origin,target);
      if(wanted&&wanted!==path)frames.cancel(wanted);
      wanted=path;
      void frames.load(path).then(async url=>{
        // Decode before swapping, and drop an answer that lost its turn.
        const image=new Image();image.src=url;await image.decode();
        if(!disposed&&scrub.target&&framePath(court,origin,scrub.target)===path)cover({url});
      }).catch(()=>{/* the nearest picture stays */}).finally(()=>{if(wanted===path)wanted='';});
    }
  }
  function tick(){
    if(disposed)return;
    follow();
    if(!active)return;
    if(covered&&!v.paused&&!v.seeking&&v.readyState>=2){forget();cover(null);}
    if(!v.paused)position=positionNow();
    const bounds=rangeRef.current;
    // HAVE_FUTURE_DATA = 3: below it, a playing element has nothing left to show.
    const starved=!pending&&!v.paused&&!v.seeking&&v.readyState<3;
    if(finishedCut(bounds,position,starved&&!native&&buffer?bufferedIntervals(buffer.buffered):[],starved&&!native)){stopAtEnd();return;}
    setPosition(Math.floor(Math.max(bounds.start,Math.min(bounds.end,position))));
    // Keep the previous block for quick review, then evict older data.
    const before=editorEvictBefore(position);
    if(buffer&&!pending&&!evicting&&!buffer.updating&&buffer.buffered.length&&buffer.buffered.start(0)<before-.5){
      evicting=true;const b=buffer;const done=()=>{if(disposed||buffer!==b)return;evicting=false;updateLoaded();schedule();};b.addEventListener('updateend',done,{once:true});try{b.remove(0,before);}catch{b.removeEventListener('updateend',done);evicting=false;}
    }
    schedule();
  }
  function loop(){tick();if(!disposed)frame=requestAnimationFrame(loop);}
  function toggle(){
    if(active){pause();return;}
    aim=null;
    if(disposed||document.hidden)return;
    previewSession.claim(owner.current,close);setError('');
    const bounds=rangeRef.current;position=selectedPosition(bounds,position,restart&&cuttingRef.current);setPosition(position);
    active=true;initial=false;setPlaying(true);
    const ready=native?nativePage&&position>=nativePage.start&&position<nativePage.end-.04:buffer&&bufferedIntervals(buffer.buffered).some(([a,b])=>a<=position+.1&&b>position+.04);
    if(ready){v.currentTime=native&&nativePage?position-nativePage.start:position;restart=false;
     // Pausing before playback starts rejects play(): that is not a failure.
     void v.play().catch(e=>{if(active&&(e as Error)?.name!=='AbortError')fail(e);});}
    schedule();
  }
  function edit(next:Range,which:Which,final:boolean){
    const target=scrubTarget(next,which);released=final;aim=null;initial=false;
    // A block on its way still serves every position inside it.
    if(active||pending&&!(aimed&&target.at>=aimed.start&&target.at<aimed.end))pause();
    if(aimed&&pending)aim=target.at;
    const path=framePath(court,origin,target),loaded=inMemory(target.at),ready=MODE==='video'||loaded?undefined:frames.peek(path);
    rangeRef.current=next;restart=true;position=target.second;setPosition(position);setError('');setOpened(true);
    scrub.move(target,{loaded,cached:!!ready,final,now:performance.now()});
    if(ready)cover({url:ready});
    else if(!loaded){
      const near=tileAt(origin+target.second-(target.before?1:0)),url=strips.peek(stripPath(court,near.unit,origin+duration));
      if(url)cover({url,index:near.index});
    }
    if(final)follow();
  }
  function seek(next:Range,at:number){
    pause();forget();cover(null);previewSession.claim(owner.current,close);rangeRef.current=next;position=at;restart=false;setPosition(at);setError('');
    const ready=native?nativePage&&at>=nativePage.start&&at<nativePage.end-.04:buffer&&bufferedIntervals(buffer.buffered).some(([a,b])=>a<=at+.04&&b>at+.04);
    if(ready){v.currentTime=native&&nativePage?at-nativePage.start:at;return;}
    // A distant jump discards the old MSE window, without touching the source recording.
    resetBuffer();initial=true;schedule();
  }
  controls.current={toggle,pause,hold:()=>{if(active||!aimed)pause();},edit,seek};
  const ended=()=>{if(!active)return;if(native&&nativePage){position=nativePage.end;if(position>=rangeRef.current.end-.04)stopAtEnd();else{restart=true;schedule();}}else stopAtEnd();};
  // The video shows the handle's moment: uncover it, unless the target moved on.
  const seeked=()=>{if(covered&&!active&&scrub.target&&inMemory(scrub.target.at)&&Math.abs(positionNow()-scrub.target.at)<.05)cover(null);};
  const mediaError=()=>{if(!disposed&&v.error)fail(new Error('Falha na reprodução.'));};
  const hidden=()=>{if(document.hidden)close();};
  const pagehide=()=>close();
  v.addEventListener('seeked',seeked);v.addEventListener('ended',ended);v.addEventListener('error',mediaError);document.addEventListener('visibilitychange',hidden);window.addEventListener('pagehide',pagehide);
  frame=requestAnimationFrame(loop);previewSession.claim(owner.current,close);schedule();
  return()=>{disposed=true;forget();cancelAnimationFrame(frame);v.removeEventListener('seeked',seeked);v.removeEventListener('ended',ended);v.removeEventListener('error',mediaError);document.removeEventListener('visibilitychange',hidden);window.removeEventListener('pagehide',pagehide);pending?.abort();releaseVideo(v);if(url)URL.revokeObjectURL(url);previewSession.release(owner.current);};
 },[court,recording.start,recording.end,duration]);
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
 const time=(n:number)=>clock(recording.start+Math.round(n)*1000);
 const saved=cart.map(r=>({start:(r.start-recording.start)/1000,end:(r.end-recording.start)/1000}));
 return <div className="replaySelection">
  <button type="button" className="place" onClick={onPlace}><span>{place}</span><b>Trocar</b></button>
  <div className="player replayPlayer" onClick={()=>controls.current.toggle()}>
   <video ref={video} playsInline muted preload="none" disableRemotePlayback aria-label="Vídeo da jogada"/>
   {still&&(still.index===undefined?<img className="frameExact" src={still.url} alt=""/>:<span className="frameNear" aria-hidden="true"><i style={{backgroundImage:`url(${still.url})`,backgroundPosition:`${100*still.index/11}% 0`}}/></span>)}
   {!playing&&!busy&&!dragging&&!error&&<span className="playGlyph" aria-hidden="true"><Icon name="play"/></span>}
   {dragging&&<span className="dragTime" aria-hidden="true"><small>{dragging==='start'?'Início':'Fim'}</small>{time(range[dragging])}</span>}
   {busy&&<div className="playerOverlay" role="status"><span className="replaySpinner" aria-hidden="true"/><span>Carregando vídeo</span></div>}
  </div>
  {error&&<p className="error" role="alert">{error} Toque em reproduzir para tentar novamente.</p>}
  <div className="editorTransport"><button type="button" className="editorPlay" aria-label={playing?'Pausar':'Reproduzir'} onClick={()=>controls.current.toggle()}><Icon name={playing?'pause':'play'}/></button><strong>{time(position)}</strong>
   {cutting?<div className="selectionSummary" aria-live="polite"><span><strong>{elapsed(range.end-range.start)}</strong><small>{time(range.start)} – {time(range.end)}</small></span><b>{money(editorPriceCents(range,range.end-range.start===3600))}</b></div>:<span className="rate">R$ 5 por minuto</span>}</div>
  <EditorTimeline duration={duration} range={range} saved={saved} position={position} buffered={loadedRanges} visible={visible} cutting={cutting} time={time} onDragging={setDragging} onSeek={navigate} onDragStart={()=>controls.current.hold()} onRange={change} onRelease={(r,which)=>controls.current.edit(r,which,true)}
   pictures={(scroller,rail)=><Filmstrip court={court} start={recording.start/1000} duration={duration} ready={opened} scroller={scroller} rail={rail}/>}/>
  <p className="hint trimHint">{cutting?'Arraste as pontas para ajustar a jogada.':'Encontre o momento na barra e comece o recorte.'}<span className="keyHint">{cutting?<><kbd>I</kbd> início <kbd>O</kbd> fim <kbd>Espaço</kbd> reproduz</>:<><kbd>←</kbd><kbd>→</kbd> navegar <kbd>I</kbd> recortar <kbd>Espaço</kbd> reproduz</>}</span></p>
  {actions(begin)}
 </div>;
}
