// Proof, signed by the server, that this tab was already editing an hour before
// it left the site. The server decides; losing it only means the normal 48 hours.
import {clock} from './timeline.mjs';
export const PASS_KEY='arena-replay.edit.v1';
const HOUR=3600000,WINDOW=48*HOUR,GRACE=15*60000;
const hourOf=(ms)=>Math.floor(ms/HOUR);
function read(storage){
  try{const saved=JSON.parse(storage.getItem(PASS_KEY)??'{}');return saved&&typeof saved==='object'&&!Array.isArray(saved)?saved:{};}catch{return {};}
}
/** The first pass of an hour is the one that covers most: a later one never replaces it.
 * @param {Storage} storage @param {string} court @param {number} start @param {unknown} pass */
export function rememberPass(storage,court,start,pass,now=Date.now()){
  if(typeof pass!=='string'||!/^[\w.]{1,100}$/.test(pass))return;
  const saved=read(storage),key=`${court}:${hourOf(start)}`;
  if(saved[key])return;
  saved[key]=pass;
  for(const k of Object.keys(saved))if((Number(k.split(':')[1])+1)*HOUR+WINDOW+GRACE<now)delete saved[k];
  try{storage.setItem(PASS_KEY,JSON.stringify(saved));}catch{/* storage blocked: normal 48 hours */}
}
/** Oldest hours first: only they can need it. @param {Storage} storage @param {string} court @param {number[]} starts
 * @returns {Record<string,string>} */
export function passHeader(storage,court,starts){
  const saved=read(storage);
  const passes=[...new Set(starts.map(hourOf))].sort((a,b)=>a-b).map(h=>saved[`${court}:${h}`]).filter(p=>typeof p==='string').slice(0,4);
  return passes.length?{'X-Edit-Pass':passes.join(',')}:{};
}
/** Remaining time for the oldest moment being edited, in plain words, or ''.
 * @param {number[]} starts */
export function extraTime(starts,now=Date.now()){
  if(!starts.length)return '';
  const limit=Math.min(...starts)+WINDOW,left=limit+GRACE-now;
  if(now<limit)return '';
  if(left<=0)return 'O prazo para comprar este trecho terminou.';
  const minutes=Math.ceil(left/60000);
  return `Esta gravação já saiu do site. Você ainda tem ${minutes} ${minutes===1?'minuto':'minutos'} para fazer seu pedido, até ${clock(limit+GRACE).slice(0,5)}.`;
}
/** When the text above can change next, or null when it never will again. @param {number[]} starts */
export function nextChange(starts,now=Date.now()){
  if(!starts.length)return null;
  const limit=Math.min(...starts)+WINDOW,left=limit+GRACE-now;
  if(left<=0)return null;
  return now<limit?limit-now:left%60000||60000;
}
