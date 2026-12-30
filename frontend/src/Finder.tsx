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
  <div className="finderIntro"><h1>Encontre sua partida</h1><p>Corte a jogada e leve o vídeo. R$ 5 por minuto, sem cadastro.</p></div>
  {courtsLoading?<Skeleton kind="courts" label="Carregando quadras…"/>:courts.length>0&&<div className="courts" role="group" aria-label="Quadra">{courts.map(c=>
   <button type="button" key={c.id} className={court===c.id?'court chosen':'court'} aria-label={c.name} aria-pressed={court===c.id} onClick={()=>onCourt(c.id)}>
    <svg viewBox="0 0 60 84" preserveAspectRatio="none" aria-hidden="true"><path d="M1 1h58v82H1zM1 42h58" vectorEffect="non-scaling-stroke"/></svg>
    <span className="courtWord">Quadra</span><strong>{Number(c.id.slice(-2))}</strong>
   </button>)}</div>}
  {days.length>0&&<div className="finderWhen">
   <div className="days" role="group" aria-label="Dia">{days.map(d=><button type="button" key={d} aria-pressed={day===d} onClick={()=>onDay(d)}>{dayLabel(d)}</button>)}</div>
   <div className="hours" role="group" aria-label="Horário">{hours.map(w=>{const label=hourLabel(w);return <button type="button" key={w.start} aria-pressed={active===w.start} aria-label={`Das ${clock(w.start)} às ${clock(w.end)}`} onClick={()=>onHour(w.start)}><strong>{label.title}</strong>{label.detail&&<small>{label.detail}</small>}</button>;})}</div>
  </div>}
  {!courtsLoading&&<button type="button" className="refresh" disabled={loading} aria-label="Atualizar gravações" title="Atualizar gravações" onClick={onRefresh}><Icon name="refresh"/><span>Atualizar</span></button>}
 </section>;
}
