// Only one preview per page may own the network/player at a time.
export function createPreviewSession(){
  /** @type {{owner:symbol,stop:()=>void}|null} */
  let active=null;
  return {
    /** @param {symbol} owner @param {()=>void} stop */
    claim(owner,stop){
      const previous=active;
      active={owner,stop};
      if(previous&&previous.owner!==owner)previous.stop();
    },
    /** @param {symbol} owner */
    release(owner){if(active?.owner===owner)active=null;},
    stop(){const previous=active;active=null;previous?.stop();}
  };
}
export const previewSession=createPreviewSession();
/** Release the native media resource, not just React state or playback.
 * @param {HTMLVideoElement|null} video */
export function releaseVideo(video){
  if(!video)return;
  video.pause();
  if(video.hasAttribute('src')){video.removeAttribute('src');video.load();}
}
/** @param {{start:number,end:number}|null} loaded @param {{start:number,end:number}} requested */
export function containsPreview(loaded,requested){return !!loaded&&loaded.start<=requested.start&&loaded.end>=requested.end;}

/** A preview is a bounded page in the caller's time units (seconds or milliseconds).
 * @param {{start:number,end:number}} bounds @param {number} at @param {number} step @param {number} unit */
export function previewPage(bounds,at,step,unit=1){
 const start=Math.max(bounds.start,Math.min(bounds.end-unit,at));
 return {start,end:Math.min(bounds.end,start+step)};
}
/** Only natural completion of a playing page can request the next page.
 * @param {{start:number,end:number}|null} page @param {{start:number,end:number}} bounds @param {boolean} playing @param {number} step @param {number} unit */
export function nextPreviewPage(page,bounds,playing,step,unit=1){
 if(!playing||!page||page.start<bounds.start||page.end>=bounds.end||page.end<=page.start)return null;
 return previewPage(bounds,page.end,step,unit);
}

/** Partition a long selection on absolute clock boundaries. Short selections
 * remain exact; partial edge pages never extend outside the selected interval.
 * @param {{start:number,end:number}} bounds @param {number} at @param {number} step
 * @param {number} unit @param {number} origin absolute clock offset in caller units */
export function reusablePreviewPage(bounds,at,step,unit=1,origin=0){
 const page=previewPage(bounds,at,step,unit);
 if(bounds.end-bounds.start<=step)return page;
 const boundary=(Math.floor((page.start+origin)/step)+1)*step-origin;
 return {start:page.start,end:Math.min(page.end,boundary)};
}
/** Previous aligned page, including a partial selection edge.
 * @param {{start:number,end:number}} bounds @param {number} at @param {number} step
 * @param {number} origin */
export function previousReusableStart(bounds,at,step,origin=0){
 return Math.max(bounds.start,(Math.ceil((at+origin)/step)-1)*step-origin);
}

/** A browse seek can use the unexpired media element already open, even if the
 * next 30-second request would extend beyond that element. Continue only at end.
 * @param {{start:number,end:number}|null} loaded @param {number} at */
export function canBrowseSeek(loaded,at){
 return !!loaded&&Number.isFinite(at)&&at>=loaded.start&&at<loaded.end;
}

/** Browsing follows the recording, not the independent purchase markers.
 * @param {boolean} selected @param {{start:number,end:number}} range @param {number} duration */
export function recordingPlaybackBounds(selected,range,duration){
 return selected?range:{start:0,end:duration};
}
