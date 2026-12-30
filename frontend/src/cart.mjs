import {reusablePreviewPage} from './previewSession.mjs';
import {conflictingRange,isFullHour,lengthSeconds} from './timeline.mjs';
export const CART_KEY='arena-replay.cart.v1';
export function validCart(ranges,mode){
 if(!Array.isArray(ranges)||ranges.length>30||!['replay','full_hour'].includes(mode))return false;
 if(ranges.some(r=>!r||!Number.isSafeInteger(r.start)||!Number.isSafeInteger(r.end)||Math.abs(r.start)>8.64e15||Math.abs(r.end)>8.64e15||r.start%1000!==0||r.end%1000!==0||r.end-r.start<1000))return false;
 if(ranges.some((r,i)=>i>0&&r.start<ranges[i-1].end))return false;
 if(lengthSeconds(ranges)>3600)return false;
 return mode==='full_hour'?ranges.length===1&&isFullHour(ranges[0]):!(ranges.length===1&&isFullHour(ranges[0]));
}
export function cartMode(ranges){return ranges.length===1&&isFullHour(ranges[0])?'full_hour':'replay';}
/** Selections used to be permanent and reappeared on a later visit. Orders live
 * under another key and are never touched. */
export function forgetPermanentCarts(storage){
 try{for(let i=storage.length-1;i>=0;i--){const key=storage.key(i);if(key?.startsWith(CART_KEY+':'))storage.removeItem(key);}}catch{/* storage unavailable */}
}
export function readCart(storage,court){
 const raw=storage.getItem(CART_KEY+':'+court);
 if(raw===null)return [];
 const saved=JSON.parse(raw);
 if(!saved||!validCart(saved.ranges,saved.mode))throw new Error('Seleção local inválida.');
 return saved.ranges;
}
export function saveCart(storage,court,ranges){
 const mode=cartMode(ranges);
 if(!validCart(ranges,mode))throw new Error('Seleção inválida.');
 const key=CART_KEY+':'+court;
 if(!ranges.length)storage.removeItem(key);else storage.setItem(key,JSON.stringify({mode,ranges}));
}
export function editCart(ranges,index,next,recording){
 if(!ranges[index]||!recording||next.start<recording.start||next.end>recording.end)return {error:'Trecho fora da gravação disponível.'};
 const rest=ranges.filter((_,i)=>i!==index);
 if(conflictingRange(rest,next))return {error:'Este trecho se sobrepõe a outra jogada.'};
 const updated=[...rest,next].sort((a,b)=>a.start-b.start);
 if(rest.length&&isFullHour(next))return {error:'Uma hora completa deve ser comprada separadamente.'};
 const mode=cartMode(updated);
 if(!validCart(updated,mode))return {error:'Seleção inválida. Limite total: 60 minutos.'};
 return {ranges:updated,mode};
}
// Long purchases are inspected in sequential, on-demand 30-second pages.
export function previewClip(range,at=range.start){
 return reusablePreviewPage(range,at,30000,1000);
}
/** The whole hour is cheaper than these cuts: offer it, never apply it alone. */
export function fullHourOffer(ranges,recordings,cents){
 if(!ranges.length||cartMode(ranges)==='full_hour'||!(cents>5000))return null;
 return recordings.find(w=>isFullHour(w)&&ranges.every(r=>r.start>=w.start&&r.end<=w.end))??null;
}
