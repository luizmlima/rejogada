// Arena timezone: America/Fortaleza (UTC-03:00 for the dates supported here).
const local = (ms) => new Date(ms - 3 * 3600000).toISOString();
export const dateKey = (ms) => local(ms).slice(0,10);
export const clock = (ms) => local(ms).slice(11,19);
export const iso = (ms) => new Date(ms).toISOString();
/** Recorded stretches in order, joined where they touch or overlap. */
function joined(segments){
  const merged=[];
  const sorted=segments.map(s=>({start:Date.parse(s.start),end:Date.parse(s.end)})).filter(s=>Number.isFinite(s.start)&&Number.isFinite(s.end)&&s.end>s.start).sort((a,b)=>a.start-b.start);
  for(const s of sorted){const last=merged.at(-1);if(last&&s.start<=last.end)last.end=Math.max(last.end,s.end);else merged.push({...s});}
  return merged;
}
export function windows(segments) {
  const out=[];
  for(const s of joined(segments)){let cursor=s.start;while(cursor<s.end){const boundary=(Math.floor(cursor/3600000)+1)*3600000;const stop=Math.min(boundary,s.end);const start=Math.ceil(cursor/1000)*1000;const end=Math.floor(stop/1000)*1000;if(end-start>=1000)out.push({start,end,day:dateKey(start),hour:clock(Math.floor(start/3600000)*3600000).slice(0,5)});cursor=stop;}}
  return out;
}
export const overlaps=(a,b)=>a.start<b.end&&b.start<a.end;
export const lengthSeconds=(ranges)=>ranges.reduce((total,r)=>total+(r.end-r.start)/1000,0);
export const requestRanges=(ranges)=>ranges.map(r=>({start:iso(r.start),end:iso(r.end)}));

// Only an exact, uninterrupted clock-hour is eligible for the discounted product.
export const isFullHour=(range)=>range.end-range.start===3600000 && range.start%3600000===0;
export const conflictingRange=(ranges,range)=>ranges.find(r=>overlaps(r,range));

const HOUR=3600000;
/** The list while a match is being recorded: it only grows. What the visitor already
 * sees never moves or disappears under an open cut, not even the oldest hour, whose
 * beginning leaves the 48-hour window little by little. The same list if nothing is new. */
export function grown(known,fresh){
  const before=joined(known),after=joined([...known,...fresh]);
  if(before.length===after.length&&before.every((s,i)=>s.start===after[i].start&&s.end===after[i].end))return known;
  return after.map(s=>({start:iso(s.start),end:iso(s.end)}));
}
export const lastRecorded=(segments)=>segments.reduce((last,s)=>Math.max(last,Date.parse(s.end)||0),0);
const LOOK=60000,RECORDING=10*60000;
/** Milliseconds until asking for the list again: once a minute while something is being
 * recorded. What has ended is not asked again and again (null); only whoever returns to
 * the page after a minute or more gets one look at once. */
export function nextLook(recordedUntil,looked,now=Date.now()){
  const left=Math.max(0,Math.min(LOOK,looked+LOOK-now));
  return now-recordedUntil<=RECORDING||left===0?left:null;
}
/** Quiet notices for an older recording, from its own times: no request, no timer. */
export function ageNotices(window,now=Date.now()){
  const leaves=window.start+48*HOUR,left=leaves-now;
  if(now-window.start<=24*HOUR)return [];
  const notices=['Gravação anterior a 24 horas. O carregamento de alguns trechos poderá demorar um pouco mais. Você pode selecionar e comprar suas jogadas normalmente.'];
  if(left<=2*HOUR)notices.push(left>5*60000?`Ela começa a sair do site às ${clock(leaves).slice(0,5)}. Faça seu pedido antes desse horário.`:'Ela está saindo do site. Faça seu pedido o quanto antes.');
  return notices;
}
const shortDay=new Intl.DateTimeFormat('pt-BR',{timeZone:'UTC',weekday:'short'});
/** "Hoje", "Ontem" or "sáb. 26/12", always in the arena's calendar. */
export function dayLabel(day,now=Date.now()){
  if(day===dateKey(now))return 'Hoje';
  if(day===dateKey(now-86400000))return 'Ontem';
  return `${shortDay.format(new Date(`${day}T12:00:00Z`))} ${day.slice(8,10)}/${day.slice(5,7)}`;
}
/** A whole clock-hour needs no detail; a partial one states what exists. */
export function hourLabel(window){
  return {title:`${Number(window.hour.slice(0,2))}h`,detail:isFullHour(window)?'':`${clock(window.start).slice(0,5)}–${clock(window.end).slice(0,5)}`};
}
