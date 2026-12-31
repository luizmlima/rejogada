import {useEffect,useState,type ReactNode} from 'react';
import {extraTime,nextChange} from './editPass.mjs';
/** Countdown for cuts that already left the site; until then, `children`.
 * Local clock only, no request. */
export default function ExtraTime({starts,children}:{starts:number[];children?:ReactNode}){
 const [,update]=useState(0);
 const oldest=starts.length?Math.min(...starts):null;
 useEffect(()=>{
  let timer=0;
  // Browsers cap a timer at 24 days; the longest wait here is 48 hours.
  const plan=()=>{const wait=oldest===null?null:nextChange([oldest]);if(wait!==null)timer=window.setTimeout(()=>{update(n=>n+1);plan();},wait+50);};
  plan();return()=>window.clearTimeout(timer);
 },[oldest]);
 const text=oldest===null?'':extraTime([oldest]);
 return text?<p className="hint extraTime">{text}</p>:<>{children}</>;
}
