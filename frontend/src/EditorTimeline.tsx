import {useEffect,useRef,useState,type ReactNode,type RefObject} from 'react';
import type {PointerEvent,KeyboardEvent} from 'react';
import {trimMarker} from './selection.mjs';
import {tick} from './steps';
type Range={start:number;end:number};
type Props={duration:number;range:Range;saved:Range[];position:number;buffered:number[][];onSeek:(n:number)=>void;visible:boolean;cutting:boolean;onDragging:(which:'start'|'end'|null)=>void;onScrubbing?:(on:boolean)=>void;time:(n:number)=>string;onRange:(r:Range,which:'start'|'end')=>void;onRelease:(r:Range,which:'start'|'end',late?:boolean)=>void;onDragStart:()=>void;pictures:(scroller:RefObject<HTMLDivElement|null>,rail:RefObject<HTMLDivElement|null>)=>ReactNode};
const KEY_SETTLE_MS=300;
export default function EditorTimeline({duration,range,saved,position,buffered,onSeek,time,onRange,onRelease,onDragStart,onDragging,onScrubbing,visible,cutting,pictures}:Props){
 const scroller=useRef<HTMLDivElement>(null),rail=useRef<HTMLDivElement>(null);
 const scrubbing=useRef(false),seekValue=useRef(position);
 const [scrub,setScrub]=useState<number|null>(null);
 const drag=useRef<{which:'start'|'end';id:number;x:number;offset:number;range:Range;frame:number}|null>(null);
 const settling=useRef(0);
 const keyed=useRef<{range:Range;which:'start'|'end'}|null>(null);
 useEffect(()=>()=>{if(drag.current)cancelAnimationFrame(drag.current.frame);},[]);
 const pct=(n:number)=>100*n/duration;
 const at=(x:number)=>{const rect=rail.current!.getBoundingClientRect();return Math.max(0,Math.min(duration,Math.round((x-rect.left)*duration/rect.width)));};
 function update(){const d=drag.current;if(!d)return;const next=trimMarker(d.range,d.which,at(d.x-d.offset),{start:0,end:duration});if(next.start!==d.range.start||next.end!==d.range.end){d.range=next;onRange(next,d.which);}}
 // One update per screen frame, however many pointer events arrive in between.
 function scrollDrag(){const d=drag.current,el=scroller.current;if(!d||!el)return;const r=el.getBoundingClientRect();const delta=d.x<r.left+28?-Math.min(20,Math.max(0,r.left+28-d.x)/2):d.x>r.right-28?Math.min(20,Math.max(0,d.x-r.right+28)/2):0;if(delta)el.scrollLeft+=delta;update();d.frame=requestAnimationFrame(scrollDrag);}
 function begin(e:PointerEvent<HTMLButtonElement>,which:'start'|'end'){clearTimeout(settling.current);keyed.current=null;if(!e.isPrimary||e.button!==0||!rail.current)return;e.stopPropagation();const r=rail.current.getBoundingClientRect();onDragStart();onDragging(which);tick();drag.current={which,id:e.pointerId,x:e.clientX,offset:e.clientX-r.left-r.width*range[which]/duration,range:{...range},frame:0};e.currentTarget.setPointerCapture(e.pointerId);drag.current.frame=requestAnimationFrame(scrollDrag);}
 function move(e:PointerEvent<HTMLButtonElement>){if(drag.current?.id!==e.pointerId)return;drag.current.x=e.clientX;}
 function finish(e:PointerEvent<HTMLButtonElement>){const d=drag.current;if(d?.id!==e.pointerId)return;cancelAnimationFrame(d.frame);update();drag.current=null;onDragging(null);onRelease(d.range,d.which);if(e.currentTarget.hasPointerCapture(e.pointerId))e.currentTarget.releasePointerCapture(e.pointerId);}
 function keyboard(e:KeyboardEvent<HTMLButtonElement>,which:'start'|'end'){const delta=e.key==='ArrowLeft'||e.key==='ArrowDown'?-1:e.key==='ArrowRight'||e.key==='ArrowUp'?1:0;if(!delta)return;e.preventDefault();clearTimeout(settling.current);onDragStart();const next=trimMarker(range,which,range[which]+delta*(e.shiftKey?5:1),{start:0,end:duration});keyed.current={range:next,which};onRange(next,which);}
 // Letting the key go is the same as releasing the handle, once the taps stop: each
 // tap of a sequence would otherwise ask for a block that only passed by.
 function keyUp(){clearTimeout(settling.current);settling.current=window.setTimeout(settle,KEY_SETTLE_MS);}
 useEffect(()=>()=>clearTimeout(settling.current),[]);
 function settle(){clearTimeout(settling.current);const k=keyed.current;if(!k)return;keyed.current=null;onRelease(k.range,k.which,true);}
 useEffect(()=>{const el=scroller.current, track=rail.current;if(!el||!track||drag.current)return;// Hidden steps lose their scroll offset, so this also runs when shown again.
  // Not when the recording grows: the visitor stays where they are looking.
  const x=track.offsetLeft+track.clientWidth*range.start/duration;if(x<el.scrollLeft+20||x>el.scrollLeft+el.clientWidth-60)el.scrollLeft=Math.max(0,x-60);},[range.start,visible,cutting]);
 // Continuous playback and jumps keep the playhead in view, but never pull the
 // strip back while the visitor is looking at another part of it.
 const lastPosition=useRef(position);
 useEffect(()=>{const el=scroller.current,track=rail.current,before=lastPosition.current;lastPosition.current=position;if(!el||!track||drag.current)return;
  const x=(n:number)=>track.offsetLeft+track.clientWidth*n/duration,shown=(n:number)=>x(n)>=el.scrollLeft+4&&x(n)<=el.scrollLeft+el.clientWidth-20;
  if(!shown(position)&&(shown(before)||Math.abs(position-before)>1))el.scrollLeft=Math.max(0,x(position)-60);},[position,duration]);
 const ticks=Array.from({length:Math.floor(duration/30)+1},(_,i)=>i*30);
 const minutes=(n:number)=>time(n).slice(0,5);
 return <div className={cutting?"editorTimeline cutting":"editorTimeline"} aria-label="Linha do tempo do vídeo">
  <div className="editorScroll" ref={scroller}><div className="editorWidth" style={{width:`max(100%, ${duration*5+88}px)`}}><div className="editorRail" ref={rail} onClick={e=>{if((e.target as HTMLElement).closest('button'))return;onSeek(at(e.clientX));}}>
   <div className="editorStrip" aria-hidden="true">{pictures(scroller,rail)}<span className="editorMarks" style={{backgroundSize:`${pct(5)}% 7px,${pct(30)}% 14px`}}/>{saved.filter(r=>r.end>0&&r.start<duration).map((r,i)=><span className="editorSaved" key={i} style={{left:`${pct(Math.max(0,r.start))}%`,width:`${pct(Math.min(duration,r.end)-Math.max(0,r.start))}%`}}/>)}</div>
   {cutting&&<span className="editorSelected" aria-hidden="true" style={{left:`${pct(range.start)}%`,width:`${pct(range.end-range.start)}%`}}/>}<span className="editorPlayhead" aria-hidden="true" style={{left:`${pct(position)}%`}}/>
   {cutting&&(['start','end'] as const).map(which=><button type="button" key={which} role="slider" aria-label={which==='start'?'Início da jogada':'Fim da jogada'} aria-valuemin={which==='start'?0:range.start+1} aria-valuemax={which==='start'?range.end-1:duration} aria-valuenow={range[which]} aria-valuetext={time(range[which])} aria-orientation="horizontal" className={`editorHandle editorHandle-${which}`} style={{left:`${pct(range[which])}%`}} onPointerDown={e=>begin(e,which)} onPointerMove={move} onPointerUp={finish} onPointerCancel={finish} onLostPointerCapture={finish} onKeyDown={e=>keyboard(e,which)} onKeyUp={keyUp} onBlur={keyUp}><span><svg viewBox="0 0 8 16" aria-hidden="true"><path d={which==='start'?'M6 2L2 8l4 6':'M2 2l4 6-4 6'}/></svg></span></button>)}
   <div className="editorTicks" aria-hidden="true">{ticks.map(n=><span key={n} style={{left:`${pct(n)}%`}}>{time(n)}</span>)}</div>
  </div></div></div>
  <div className="editorOverview"><small>{minutes(0)}</small><div className="editorOverviewBar"><div className="editorOverviewTrack" aria-hidden="true">{buffered.map(([a,b],i)=><span key={i} className="editorLoaded" style={{left:`${pct(a)}%`,width:`${pct(b-a)}%`}}/>)}{saved.filter(r=>r.end>0&&r.start<duration).map((r,i)=><span className="editorOverviewSaved" key={i} style={{left:`${pct(Math.max(0,r.start))}%`,width:`${pct(Math.min(duration,r.end)-Math.max(0,r.start))}%`}}/>)}{cutting&&<span className="editorOverviewSelection" style={{left:`${pct(range.start)}%`,width:`${pct(range.end-range.start)}%`}}/>}</div><span className="editorOverviewHead" aria-hidden="true" style={{left:`${pct(scrub??position)}%`}}>{scrub!==null&&<b>{time(scrub)}</b>}</span>
   <input type="range" aria-label="Buscar horário na gravação" min={0} max={duration} step={1} value={scrub??position} onPointerDown={e=>{scrubbing.current=true;onScrubbing?.(true);seekValue.current=Number(e.currentTarget.value);setScrub(seekValue.current);onDragStart();e.currentTarget.setPointerCapture(e.pointerId);}} onChange={e=>{const n=Number(e.target.value);seekValue.current=n;if(scrubbing.current)setScrub(n);else onSeek(n);}} onPointerUp={()=>{if(scrubbing.current){scrubbing.current=false;onScrubbing?.(false);setScrub(null);onSeek(seekValue.current);}}} onPointerCancel={()=>{scrubbing.current=false;onScrubbing?.(false);setScrub(null);}}/></div><small>{minutes(duration)}</small></div>
 </div>;
}
