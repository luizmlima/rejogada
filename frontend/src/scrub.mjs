// While a handle moves, three rates are independent: the interface follows the
// screen (requestAnimationFrame), the video decodes at most once per interval and
// the network waits for the finger to rest. Values chosen by measurement: see
// docs/benchmarks/editor-alcas/README.md.
export const SEEK_INTERVAL_MS=100;
export const HOLD_MS=300;
// A browser may keep seeking forever at the very end of the loaded video.
const STALLED_MS=500;
/** What the player must show for a handle. The end of a cut is exclusive: its
 * picture is the last frame before it, not the first one outside the cut.
 * @param {{start:number,end:number}} range @param {'start'|'end'} which */
export function scrubTarget(range,which){
  const before=which==='end',second=before?range.end:range.start;
  return {second,before,at:before?second-1/60:second};
}
/** @param {string} court @param {number} origin epoch seconds @param {{second:number,before:boolean}} target */
export function framePath(court,origin,target){
  return `/api/courts/${court}/frame/${origin+target.second}${target.before?'?before=1':''}`;
}
/** Decides when the latest target may use the decoder or the network. Older
 * targets are simply replaced, so nothing ever queues behind the finger. */
export function scrubSchedule(interval=SEEK_INTERVAL_MS,hold=HOLD_MS){
  let target=null,seek=false,fetchAt=Infinity,lastSeek=-Infinity;
  return {
    get target(){return target;},
    /** @param {object} next @param {{loaded:boolean,cached:boolean,final:boolean,now:number}} state */
    move(next,{loaded,cached,final,now}){
      target=next;seek=loaded;
      if(final)lastSeek=-Infinity;
      fetchAt=loaded||cached?Infinity:final?now:now+hold;
    },
    /** One decode at a time: a slow device lowers its own rate. */
    seekDue(now,seeking){
      if(!target||!seek||now-lastSeek<(seeking?Math.max(interval,STALLED_MS):interval))return false;
      seek=false;lastSeek=now;return true;
    },
    fetchDue(now){
      if(!target||now<fetchAt)return false;
      fetchAt=Infinity;return true;
    },
    clear(){target=null;seek=false;fetchAt=Infinity;},
  };
}
