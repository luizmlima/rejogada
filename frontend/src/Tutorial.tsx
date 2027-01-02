import {useEffect,useRef,useState} from 'react';
import EditorTimeline from './EditorTimeline';
import PlayChips from './PlayChips';
import {Icon} from './icons';
import {clock} from './timeline.mjs';
import {editorPriceCents} from './editorBuffer.mjs';
import {DEMO_SECONDS,DEMO_START,demoFrame,demoPlays,steps} from './tutorial.mjs';

type Range={start:number;end:number};
const DURATION=60,CUT={start:12,end:42};
const money=(cents:number)=>new Intl.NumberFormat('pt-BR',{style:'currency',currency:'BRL'}).format(cents/100);
const length=(s:number)=>`${Math.floor(s/60)}:${String(s%60).padStart(2,'0')}`;
const time=(n:number)=>clock(DEMO_START+Math.round(n)*1000);

/** First visit only, beside the page and never over a task under way. */
export function Welcome({onShow,onClose}:{onShow:()=>void;onClose:()=>void}){
 useEffect(()=>{const key=(e:KeyboardEvent)=>{if(e.key==='Escape')onClose();};window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key);},[onClose]);
 return <section className="welcome" aria-labelledby="welcome-title"><div><h2 id="welcome-title">Primeira vez por aqui?</h2><p>Aprenda a encontrar e recortar suas melhores jogadas.</p></div>
  <div className="welcomeActions"><button type="button" className="primary" onClick={onShow}>Mostrar como funciona</button><button type="button" className="quiet" onClick={onClose}>Já sei utilizar</button></div></section>;
}

/** The editor's own controls with a made-up minute: no video, request or real selection. */
export default function Tutorial({onClose}:{onClose:()=>void}){
 const dialog=useRef<HTMLDialogElement>(null),title=useRef<HTMLHeadingElement>(null);
 const [step,setStep]=useState(0),[position,setPosition]=useState(4),[range,setRange]=useState<Range>(CUT),[plays,setPlays]=useState<Range[]>(demoPlays),[play,setPlay]=useState(0),[touched,setTouched]=useState(false);
 useEffect(()=>{const el=dialog.current!,before=document.activeElement as HTMLElement|null;el.showModal();return()=>{el.close();before?.focus?.();};},[]);
 useEffect(()=>{title.current?.focus({preventScroll:true});},[step]);
 function go(next:number){setStep(next);setTouched(false);setPosition(4);setRange(CUT);setPlays(demoPlays());setPlay(0);}
 // Shown once per step, and it stops as soon as the visitor tries it.
 useEffect(()=>{
  if(touched)return;
  const show=(s:number)=>{const f=demoFrame(step,s);if(f.position!==undefined)setPosition(f.position);if(f.end!==undefined)setRange({...CUT,end:f.end});if(f.play!==undefined)setPlay(f.play);};
  if(window.matchMedia('(prefers-reduced-motion:reduce)').matches){show(DEMO_SECONDS);return;}
  let frame=0,begun=0;const run=(now:number)=>{begun||=now;const s=(now-begun)/1000;show(s);if(s<DEMO_SECONDS)frame=requestAnimationFrame(run);};
  frame=requestAnimationFrame(run);return()=>cancelAnimationFrame(frame);
 },[step,touched]);
 const last=step===steps.length-1,seconds=range.end-range.start,touch=()=>setTouched(true);
 return <dialog ref={dialog} className="tutorial" aria-labelledby="tutorial-title" aria-describedby="tutorial-text" onCancel={e=>{e.preventDefault();onClose();}} onClick={e=>{if(e.target===dialog.current)onClose();}}>
  <div className="stage tutorialBody" data-tutorial={step}>
   <div className="tutorialHead"><span className="tutorialCount" aria-label={`Passo ${step+1} de ${steps.length}`}>{steps.map((s,i)=><i key={s.title} className={i<=step?'on':undefined}/>)}</span><button type="button" className="iconButton" aria-label="Fechar tutorial" onClick={onClose}><Icon name="close"/></button></div>
   <h2 id="tutorial-title" ref={title} tabIndex={-1}>{steps[step].title}</h2><p id="tutorial-text">{steps[step].text}</p>
   <div className="tutorialDemo" key={step}>
    {step<2?<>
     {step===1&&<div className="selectionSummary"><span><strong>{length(seconds)}</strong><small>{time(range.start)} – {time(range.end)}</small></span><b>{money(editorPriceCents(range))}</b></div>}
     <EditorTimeline duration={DURATION} range={range} saved={[]} position={step?range.start:position} buffered={[]} visible cutting={step===1} time={time} onSeek={n=>{touch();if(step===0)setPosition(n);}} onDragStart={touch} onDragging={()=>{}} onRange={r=>{touch();setRange(r);}} onRelease={r=>setRange(r)} pictures={()=><span className="demoPictures"/>}/></>
    :<><PlayChips cart={plays} edited={play} draft={null} drafting={false} recordings={plays} onPlay={r=>{touch();setPlay(plays.indexOf(r));}} onDraft={()=>{}}/>
     <div className="demoTotal"><span>{plays.length} {plays.length===1?'jogada':'jogadas'}</span><b>{money(plays.reduce((sum,r)=>sum+editorPriceCents({start:r.start/1000,end:r.end/1000}),0))}</b></div>
     <button type="button" className="quiet" disabled={plays.length<2} aria-label={`Excluir jogada ${play+1} do exemplo`} onClick={()=>{touch();setPlays(plays.filter((_,i)=>i!==play));setPlay(0);}}><Icon name="trash"/>Excluir</button></>}
   </div>
   <div className="tutorialActions">{step>0&&<button type="button" onClick={()=>go(step-1)}>Voltar</button>}<button type="button" className="primary" onClick={()=>last?onClose():go(step+1)}>{last?'Começar':'Avançar'}</button></div>
  </div></dialog>;
}
