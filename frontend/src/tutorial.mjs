// A made-up minute for the demonstration: nothing here touches the visitor's selection.
export const TUTORIAL_KEY='arena-replay.tutorial.v1';
export const DEMO_START=Date.parse('2026-01-01T20:00:00-03:00');
const at=(seconds,length)=>({start:DEMO_START+seconds*1000,end:DEMO_START+(seconds+length)*1000});
export const demoPlays=()=>[at(12,30),at(425,30),at(980,45)];
export const steps=[
 {title:'Encontre sua jogada',text:'Toque ou arraste na barra para ir até o momento.'},
 {title:'Recorte seu vídeo',text:'Arraste as pontas. O preço acompanha a duração.'},
 {title:'Adicione outras jogadas',text:'Toque em uma jogada para ajustar ou excluir. Tudo vai na mesma compra.'},
];
/** Once per browser. Someone with a saved purchase already knows the way.
 * @param {Storage|null} storage @param {string} ordersKey */
export function firstVisit(storage,ordersKey){
 try{return !!storage&&storage.getItem(TUTORIAL_KEY)===null&&storage.getItem(ordersKey)===null;}catch{return false;}
}
/** @param {Storage|null} storage */
export function rememberVisit(storage){try{storage?.setItem(TUTORIAL_KEY,'1');}catch{/* asked again next time */}}
const ease=t=>t<.5?2*t*t:1-(-2*t+2)**2/2;
const path=(points,s)=>{for(let i=1;i<points.length;i++){const [b,y]=points[i],[a,x]=points[i-1];if(s<=b)return x+(y-x)*ease(Math.max(0,(s-a)/(b-a)));}return points.at(-1)[1];};
export const DEMO_SECONDS=5;
/** What the demonstration shows after `s` seconds. @param {number} step @param {number} s */
export function demoFrame(step,s){
 if(step===0)return {position:path([[.6,4],[2.2,44],[3,44],[4.4,24]],s)};
 if(step===1)return {end:Math.round(path([[.8,42],[2.4,57],[3.2,57],[4.6,48]],s))};
 return {play:s<1.4?0:s<3?1:2};
}
