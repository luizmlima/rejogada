// Status polling must not consume data in a hidden tab. No retries of writes.
/** @param {{poll:(signal:AbortSignal)=>Promise<void>,interval:number,visible:()=>boolean,
 * schedule?:(fn:()=>void,ms:number)=>any,unschedule?:(handle:any)=>void}} options */
export function createVisiblePolling({poll,interval,visible,schedule=setTimeout,unschedule=clearTimeout}) {
 let stopped=false, running=false, resumeRequested=false;
 /** @type {any} */
 let timer=null;
 /** @type {AbortController|null} */
 let controller=null;
 function clear(){if(timer!==null){unschedule(timer);timer=null;}}
 function arm(){clear();if(!stopped&&visible()&&!running)timer=schedule(()=>{timer=null;void run();},interval);}
 async function run(){
   if(stopped||running||!visible())return;
   clear();running=true;const current=new AbortController();controller=current;
   try{await poll(current.signal);}catch{/* Manual status refresh remains available. */}
   finally{
     controller=null;running=false;
     if(resumeRequested&&!stopped&&visible()){resumeRequested=false;void run();}else arm();
   }
 }
 return {
   start:arm,
   visibilityChanged(){clear();if(!visible()){resumeRequested=false;controller?.abort();return;}if(running){resumeRequested=!!controller?.signal.aborted;return;}void run();},
   stop(){stopped=true;clear();controller?.abort();}
 };
}
