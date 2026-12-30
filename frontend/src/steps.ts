import {useCallback,useEffect,useState} from 'react';

export type Step='find'|'cut'|'pay';
const steps:Step[]=['find','cut','pay'];
/** Mobile steps live in the browser history, so the system back gesture works.
 * Wide screens show every step at once and simply ignore the value. */
export function useStep(wide:boolean):[Step,(next:Step,replace?:boolean)=>void]{
 const [step,setStep]=useState<Step>('find');
 useEffect(()=>{
  const read=()=>{const saved=window.history.state?.step;setStep(steps.includes(saved)?saved:'find');window.scrollTo(0,0);};
  window.addEventListener('popstate',read);return()=>window.removeEventListener('popstate',read);
 },[]);
 const go=useCallback((next:Step,replace=false)=>{
  if(window.history.state?.step!==next){
   if(replace)window.history.replaceState({step:next},'');else if(!wide)window.history.pushState({step:next},'');
  }
  setStep(next);if(!wide)window.scrollTo(0,0);
 },[wide]);
 return [step,go];
}
export function useWide(){
 const query='(min-width:1000px)';
 const [wide,setWide]=useState(()=>window.matchMedia(query).matches);
 useEffect(()=>{const media=window.matchMedia(query),changed=()=>setWide(media.matches);changed();media.addEventListener('change',changed);return()=>media.removeEventListener('change',changed);},[]);
 return wide;
}
/** A light tick where the device supports it; silent everywhere else. */
export function tick(){try{navigator.vibrate?.(8);}catch{/* optional */}}
