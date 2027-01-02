import {useEffect,useRef} from 'react';
import {clock} from './timeline.mjs';
type Range={start:number;end:number};
const elapsed=(r:Range)=>{const s=Math.round((r.end-r.start)/1000);return `${Math.floor(s/60)}:${String(s%60).padStart(2,'0')}`;};
/** The plays of the purchase inside the editor: one touch opens any of them. */
export default function PlayChips({cart,edited,draft,drafting,recordings,onPlay,onDraft}:{cart:Range[];edited:number;draft:Range|null;drafting:boolean;recordings:Range[];onPlay:(r:Range)=>void;onDraft:()=>void}){
 const row=useRef<HTMLDivElement>(null);
 // Scrolls only this row, never the page.
 useEffect(()=>{const el=row.current,on=el?.querySelector<HTMLElement>('[aria-pressed=true]');if(!el||!on)return;
  const left=on.offsetLeft-el.offsetLeft;if(left<el.scrollLeft+12||left+on.offsetWidth>el.scrollLeft+el.clientWidth-12)el.scrollLeft=left-40;},[edited,drafting,cart.length]);
 return <div className="playChips" role="group" aria-label="Jogadas da compra" ref={row}>
  {cart.map((r,i)=><button type="button" key={r.start} aria-pressed={i===edited} aria-label={`Abrir jogada ${i+1}, ${clock(r.start)}, ${elapsed(r)}`} disabled={!recordings.some(w=>w.start<=r.start&&w.end>=r.end)} onClick={()=>onPlay(r)}><b>Jogada {i+1}</b><span>{elapsed(r)}</span></button>)}
  {draft&&<button type="button" aria-pressed={drafting} aria-label={`Corte atual, ${elapsed(draft)}`} onClick={()=>{if(!drafting)onDraft();}}><b>Atual</b><span>{elapsed(draft)}</span></button>}
 </div>;
}
