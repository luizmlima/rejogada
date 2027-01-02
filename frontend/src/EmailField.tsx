import {useEffect,useState} from 'react';
import {emailHint} from './emailHint.mjs';

/** E-mail field that points out a probable slip, without stopping anybody. */
export default function EmailField({label,value,onChange,disabled}:{label:string;value:string;onChange:(value:string)=>void;disabled?:boolean}){
 const [hint,setHint]=useState('');
 // Waits for a pause: "gmail.co" is usually the way to "gmail.com".
 useEffect(()=>{setHint('');const found=emailHint(value);if(!found)return;const timer=window.setTimeout(()=>setHint(found),700);return()=>clearTimeout(timer);},[value]);
 return <><label>{label}<input type="email" autoComplete="email" maxLength={254} value={value} disabled={disabled} onChange={e=>onChange(e.target.value)} placeholder="seu@email.com"/></label>
  <div role="status" className="emailHint">{hint&&!disabled&&<button type="button" onClick={()=>onChange(hint)}>Você quis dizer <strong>{hint}</strong>?</button>}</div></>;
}
