import {clock,dayLabel,hourLabel} from './timeline.mjs';
import {Skeleton} from './Feedback';
import {Icon} from './icons';

export type Court={id:string;name:string};
export type Window={start:number;end:number;day:string;hour:string};
type Props={courts:Court[];court:string;days:string[];day:string;hours:Window[];active:number|null;loading:boolean;courtsLoading:boolean;
 onCourt:(id:string)=>void;onDay:(day:string)=>void;onHour:(start:number)=>void;onRefresh:()=>void};
/** Step 1: which court, which day, which hour. */
export default function Finder({courts,court,days,day,hours,active,loading,courtsLoading,onCourt,onDay,onHour,onRefresh}:Props){
 return <section className="finder" id="step-find" tabIndex={-1} aria-label="Encontrar partida">
  <div className="finderIntro"><h1>Encontre sua partida</h1><p>Escolha a quadra e o horário. Recorte a jogada e leve o vídeo.</p></div>
  {courtsLoading?<Skeleton kind="courts" label="Carregando quadras…"/>:courts.length>0&&<div className="courts" role="group" aria-label="Quadra">{courts.map(c=>
   <button type="button" key={c.id} className={court===c.id?'court chosen':'court'} aria-label={c.name} aria-pressed={court===c.id} onClick={()=>onCourt(c.id)}>
    <span className="courtWord">Quadra</span><strong>{Number(c.id.slice(-2))}</strong>
    <svg viewBox="0 0 120 70" aria-hidden="true"><path className="courtFloor" d="M38 16h44l32 52H6z"/><path d="M38 16h44l32 52H6z"/><path className="courtNet" d="M18 20v26M102 20v26M18 22h84M18 32h84M34 22v10M50 22v10M70 22v10M86 22v10"/></svg>
   </button>)}</div>}
  {days.length>0&&<div className="finderWhen">
   <h2 className="finderLabel">Quando</h2>
   <div className="days" role="group" aria-label="Dia">{days.map(d=><button type="button" key={d} aria-pressed={day===d} onClick={()=>onDay(d)}>{dayLabel(d)}</button>)}</div>
   <div className="hours" role="group" aria-label="Horário">{hours.map(w=>{const label=hourLabel(w);return <button type="button" key={w.start} aria-pressed={active===w.start} aria-label={`Das ${clock(w.start)} às ${clock(w.end)}`} onClick={()=>onHour(w.start)}><strong>{label.title}</strong>{label.detail&&<small>{label.detail}</small>}</button>;})}</div>
  </div>}
  {!courtsLoading&&<button type="button" className="refresh" disabled={loading} aria-label="Atualizar gravações" title="Atualizar gravações" onClick={onRefresh}><Icon name="refresh"/><span>Atualizar</span></button>}
 </section>;
}
