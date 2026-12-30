// All selection offsets are whole seconds within a continuous recording window.
const clamp=(n,min,max)=>Math.min(max,Math.max(min,Math.round(n)));
export function moveMarker(range,which,value,duration){
  const limit=Math.max(1,Math.floor(duration));
  const start=clamp(range.start,0,limit-1),end=clamp(range.end,start+1,limit);
  if(!Number.isFinite(value))return {start,end};
  if(which==='start'){
    const next=clamp(value,0,limit-1);
    return {start:next,end:Math.max(end,next+1)};
  }
  const next=clamp(value,1,limit);
  return {start:Math.min(start,next-1),end:next};
}
export function quickRange(start,seconds,duration){
  const limit=Math.max(1,Math.floor(duration));
  const from=clamp(start,0,limit-1);
  return {start:from,end:Math.min(limit,from+Math.max(1,Math.round(seconds)))};
}
export const DEFAULT_CLIP_SECONDS=30;
// Normal browsing requests 30 seconds; the API still accepts up to 60.
export const BROWSE_PREVIEW_SECONDS=30;
export function previewRange(cursor,duration){
  return quickRange(cursor,BROWSE_PREVIEW_SECONDS,duration);
}
// An explicit play-selection request downloads only the chosen interval.
export function selectionPreviewRange(range,duration){
  const limit=Math.max(1,Math.floor(duration));
  const start=clamp(range.start,0,limit-1);
  return {start,end:clamp(range.end,start+1,Math.min(limit,start+60))};
}
export function playbackOffset(preview,currentTime){
  return clamp(preview.start+Math.max(0,Number.isFinite(currentTime)?currentTime:0),preview.start,preview.end);
}
export function trackSpan(range,window){
  const start=Math.max(range.start,window.start),end=Math.min(range.end,window.end);
  if(end<=start||window.end<=window.start)return null;
  const duration=window.end-window.start;
  return {left:100*(start-window.start)/duration,width:100*(end-start)/duration};
}

// Dragging a trim handle must never move the opposite handle.
export function trimMarker(range,which,value,window){
  if(!Number.isFinite(value))return range;
  const min=Math.ceil(window.start),max=Math.floor(window.end);
  if(max-min<1||range.start<min||range.end>max||range.end-range.start<1)return range;
  return which==='start'
    ? {start:clamp(value,min,range.end-1),end:range.end}
    : {start:range.start,end:clamp(value,range.start+1,max)};
}
export function trimOffset(fraction,window){
  return clamp(window.start+Math.max(0,Math.min(1,fraction))*(window.end-window.start),Math.ceil(window.start),Math.floor(window.end));
}

// Select the last completed seconds of playback without requesting any media.
export function recentPlayedRange(preview,currentTime,duration,seconds=DEFAULT_CLIP_SECONDS){
  if(!preview||!Number.isFinite(currentTime)||!Number.isFinite(duration)||!Number.isFinite(seconds)||seconds<1)return null;
  const end=Math.floor(Math.min(duration,preview.end,preview.start+Math.max(0,currentTime)));
  if(end<=0)return null;
  return {start:Math.max(0,end-Math.floor(seconds)),end};
}

// Resolve the first render of a recording without waiting for a reset effect.
export function recordingSelection(selection,key,duration){
  const limit=Math.max(0,Math.floor(duration));
  if(!key||!limit)return {start:0,end:0};
  if(selection?.key!==key||!selection.range)return quickRange(0,DEFAULT_CLIP_SECONDS,limit);
  const start=clamp(selection.range.start,0,limit-1);
  return {start,end:clamp(selection.range.end,start+1,limit)};
}
