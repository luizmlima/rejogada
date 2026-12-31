// While a handle moves, three rates are independent: the interface follows the
// screen (requestAnimationFrame), the video seeks at most once per interval and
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
  return which==='end'?{second:range.end,at:range.end-1/60}:{second:range.start,at:range.start};
}
/** Decides when the latest target may use the decoder or the network. Older
 * targets are simply replaced, so nothing ever queues behind the finger. */
export function scrubSchedule(interval=SEEK_INTERVAL_MS,hold=HOLD_MS){
  let target=/** @type {number|null} */(null),seek=false,fetchAt=Infinity,lastSeek=-Infinity,retry=false;
  return {
    get target(){return target;},
    /** @param {number} at @param {{loaded:boolean,final:boolean,now:number}} state */
    move(at,{loaded,final,now}){
      target=at;seek=loaded;retry=false;
      if(final)lastSeek=-Infinity;
      fetchAt=loaded?Infinity:final?now:now+hold;
    },
    /** One seek at a time: a slow device lowers its own rate. */
    seekDue(now,seeking){
      if(target===null||!seek||now-lastSeek<(seeking?Math.max(interval,STALLED_MS):interval))return false;
      seek=false;retry=true;lastSeek=now;return true;
    },
    /** A seek that does not finish is tried once more, never in a loop. */
    stalled(now,seeking){
      if(target===null||!retry||!seeking||now-lastSeek<STALLED_MS)return false;
      retry=false;return true;
    },
    /** One download at a time: with another under way, the latest target waits. */
    fetchDue(now,busy){
      if(target===null||busy||now<fetchAt)return false;
      fetchAt=Infinity;return true;
    },
    clear(){target=null;seek=false;retry=false;fetchAt=Infinity;},
  };
}
