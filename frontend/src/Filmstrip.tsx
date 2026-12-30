import {memo,useEffect,useState,type RefObject} from 'react';
import {strips} from './editorImages';
import {stripPath,tilesIn,tileStyle,unitsBetween} from './filmstrip.mjs';
const SETTLE_MS=120,MAX_WAIT_MS=600,HEIGHT=64;
type Strip={unit:number;url:string};
/** Pictures behind the timeline. Decorative: every time is also written in text.
 * Only the part on screen is requested, after the first video block, one image at
 * a time. A fast scroll asks for nothing until it slows down. */
export default memo(function Filmstrip({court,start,duration,ready,scroller,rail}:{court:string;start:number;duration:number;ready:boolean;scroller:RefObject<HTMLDivElement|null>;rail:RefObject<HTMLDivElement|null>}){
 const [shown,setShown]=useState<Strip[]>([]),[scale,setScale]=useState(0);
 useEffect(()=>{
  const el=scroller.current,track=rail.current;if(!ready||!el||!track)return;
  const end=start+duration;let timer=0,since=0,run=0,loading='';
  async function refresh(){
   timer=0;since=0;const mine=++run;
   if(!track!.clientWidth||document.hidden)return;
   const px=track!.clientWidth/duration,from=(el!.scrollLeft-track!.offsetLeft)/px;setScale(px);
   const units=unitsBetween(start+Math.max(0,from),start+Math.min(duration,from+el!.clientWidth/px)),paths=units.map(u=>stripPath(court,u,end));
   if(loading&&!paths.includes(loading))strips.cancel(loading);
   const show=()=>setShown(units.flatMap((unit,i)=>{const url=strips.peek(paths[i]);return url?[{unit,url}]:[];}));
   show();
   for(const path of paths){
    if(strips.peek(path))continue;
    loading=path;
    try{await strips.load(path);}catch{/* the plain ruler stays */}
    if(mine!==run)return;
    loading='';show();
   }
  }
  const later=()=>{const now=performance.now();since||=now;clearTimeout(timer);timer=window.setTimeout(refresh,Math.max(0,Math.min(SETTLE_MS,since+MAX_WAIT_MS-now)));};
  const size=new ResizeObserver(later);size.observe(el);size.observe(track);
  el.addEventListener('scroll',later,{passive:true});document.addEventListener('visibilitychange',later);
  return()=>{run++;clearTimeout(timer);size.disconnect();el.removeEventListener('scroll',later);document.removeEventListener('visibilitychange',later);if(loading)strips.cancel(loading);};
 },[court,start,duration,ready,scroller,rail]);
 return <>{shown.flatMap(({unit,url})=>tilesIn(unit,start,start+duration).map(({index,left})=>
  <span className="editorTile" key={unit+index} style={{left:left*scale,width:10*scale+.5,backgroundImage:`url(${url})`,...tileStyle(index,10*scale,HEIGHT)}}/>))}</>;
});
