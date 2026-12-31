// While a handle moves, the interface follows the screen (requestAnimationFrame)
// and the loaded video seeks at most once per interval. The network is used only
// when the handle is released: until then the pictures of the ruler are the
// reference. Interval chosen by measurement: docs/benchmarks/editor-alcas/README.md.
export const SEEK_INTERVAL_MS=100;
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
export function scrubSchedule(interval=SEEK_INTERVAL_MS){
  let target=/** @type {number|null} */(null),seek=false,fetch=false,lastSeek=-Infinity,retry=false;
  return {
    get target(){return target;},
    /** @param {number} at @param {{loaded:boolean,final:boolean}} state */
    move(at,{loaded,final}){
      target=at;seek=loaded;retry=false;
      if(final)lastSeek=-Infinity;
      fetch=final&&!loaded;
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
    fetchDue(busy){
      if(target===null||busy||!fetch)return false;
      fetch=false;return true;
    },
    clear(){target=null;seek=false;retry=false;fetch=false;},
  };
}
