// One automatic retry per requested page, never prefetch another page.
// The same interval is requested again so its protected cached encode can be reused.
export function createMediaRecovery(){
 let retried=false;
 return {
   reset(){retried=false;},
   /** @param {number} code @param {boolean} intended @param {boolean} hidden @param {number} position @param {number} duration */
   retry(code,intended,hidden,position,duration){
     if(retried||code!==2||!intended||hidden)return null;
     retried=true;
     return resumePosition(position,duration);
   }
 };
}
/** @param {number} position @param {number} duration */
export function resumePosition(position,duration){
 if(!Number.isFinite(position)||!Number.isFinite(duration)||duration<=0)return 0;
 return Math.max(0,Math.min(position,Math.max(0,duration-0.25)));
}
