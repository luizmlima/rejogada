// All selection offsets are whole seconds within a continuous recording window.
const clamp=(n,min,max)=>Math.min(max,Math.max(min,Math.round(n)));
export function quickRange(start,seconds,duration){
  const limit=Math.max(1,Math.floor(duration));
  const from=clamp(start,0,limit-1);
  return {start:from,end:Math.min(limit,from+Math.max(1,Math.round(seconds)))};
}
export const DEFAULT_CLIP_SECONDS=30;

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


// Resolve the first render of a recording without waiting for a reset effect.
export function recordingSelection(selection,key,duration){
  const limit=Math.max(0,Math.floor(duration));
  if(!key||!limit)return {start:0,end:0};
  if(selection?.key!==key||!selection.range)return quickRange(0,DEFAULT_CLIP_SECONDS,limit);
  const start=clamp(selection.range.start,0,limit-1);
  return {start,end:clamp(selection.range.end,start+1,limit)};
}
