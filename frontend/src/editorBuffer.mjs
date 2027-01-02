// A virtual recording is served in canonical 30-second blocks, clipped only
// at the selected boundaries. Loading and commercial selection are independent.
export const BLOCK_SECONDS=30;
export const AHEAD_SECONDS=60;
export const MAX_AHEAD_SECONDS=90;
export const BEHIND_SECONDS=30;
// A slow preparation/download benefits from another block of headroom.
// Save-Data keeps the smaller target; neither setting prefetches while paused.
// A long wait on the server is a queue of visitors, not a slow connection: a third
// block ahead would only make somebody's first block wait longer.
export const QUEUED_MS=15000;
/** @param {number} loadMs request until appended @param {boolean} saveData @param {number} waitMs request until prepared */
export function editorBufferTarget(loadMs,saveData=false,waitMs=0){
  return !saveData&&waitMs<QUEUED_MS&&Number.isFinite(loadMs)&&loadMs>=4000?MAX_AHEAD_SECONDS:AHEAD_SECONDS;
}
/** Playback has another whole block to show: the request is only filling the memory
 * and the server may attend first who is looking at an empty screen.
 * @param {number} position @param {number[][]} buffered */
export function blockAhead(position,buffered){
  return loadedAhead(buffered,position)>=BLOCK_SECONDS-.12;
}
export function editorEvictBefore(position){
  return Math.max(0,Math.floor((position-BEHIND_SECONDS)/BLOCK_SECONDS)*BLOCK_SECONDS);
}
/** What to discard after a block arrives. Everything stays while it fits in the
 * memory playback already uses, so going back to an earlier play downloads nothing.
 * Beyond it: first what surrounds the playhead, then the most recently used blocks.
 * @param {number[][]} buffered @param {number} position @param {number[]} recent block starts, latest first
 * @returns {number[][]} intervals to discard */
export function editorDiscard(buffered,position,recent,limit=BEHIND_SECONDS+MAX_AHEAD_SECONDS){
  const length=parts=>parts.reduce((sum,[a,b])=>sum+b-a,0);
  if(length(buffered)<=limit+.5)return [];
  const from=editorEvictBefore(position),to=position+MAX_AHEAD_SECONDS;
  const blocks=new Map();
  for(const [a,b] of buffered)for(let at=a;b-at>.2;){
    const start=blockStart(at+.1),end=Math.min(b,start+BLOCK_SECONDS);
    blocks.set(start,[...(blocks.get(start)??[]),[at,end]]);at=end;
  }
  const near=[...blocks.keys()].filter(start=>start>=from&&start<to),keep=new Set(near);
  let used=length(near.flatMap(start=>blocks.get(start)));
  for(const start of recent){
    if(keep.has(start)||!blocks.has(start))continue;
    used+=length(blocks.get(start));
    if(used>limit+.5)break;
    keep.add(start);
  }
  return [...blocks].filter(([start])=>!keep.has(start)).flatMap(([,parts])=>parts);
}
export const blockStart=second=>Math.floor(second/BLOCK_SECONDS)*BLOCK_SECONDS;
/** What is missing from a block given up halfway is asked as that whole block, the one
 * already prepared and shared: the remainder alone would be encoded for one visitor.
 * @param {{start:number,end:number}} part @param {{start:number,end:number}[]} partial */
export const wholeBlock=(part,partial)=>partial.find(p=>part.start>p.start&&part.start<p.end)??part;
/** Seconds loaded without a gap from this moment. @param {number[][]} buffered @param {number} at */
export function loadedAhead(buffered,at){
  let cursor=at;
  for(const [a,b] of buffered)if(a<=cursor+.12&&b>cursor)cursor=b;
  return cursor-at;
}
export function nextEditorBlock(range,position,buffered,playing,initial=false,target=AHEAD_SECONDS){
  if(!playing&&!initial)return null;
  const at=Math.max(range.start,Math.min(range.end,position));
  if(at>=range.end)return null;
  if(initial)return buffered.some(([a,b])=>a<=at+.04&&b>at+.04)?null:seekBlock(range,at);
  let cursor=at;
  for(const [start,end] of buffered){
    if(start<=cursor+.12&&end>cursor)cursor=end;
  }
  const ahead=Math.max(BLOCK_SECONDS,Math.min(MAX_AHEAD_SECONDS,target));
  if(cursor>=range.end-.12||cursor>=at+ahead-.12)return null;
  // Reuse the same clock-aligned blocks across different selections. At a
  // buffered boundary, tolerate frame rounding; never skip an unbuffered gap.
  const hasCoverage=cursor>at+.12;
  const part=seekBlock(range,hasCoverage?Math.round(cursor):cursor);
  if(hasCoverage)part.start=Math.max(part.start,Math.round(cursor));
  if(part.start>=part.end)return null;
  // Whole blocks may exceed the soft target, but never the 90s hard cap.
  if(hasCoverage&&part.end>at+MAX_AHEAD_SECONDS+.12)return null;
  return part;
}
export function selectedPosition(range,position,restart){
  return restart||position<range.start||position>=range.end-.04?range.start:position;
}
/** The cut has finished playing. A block may end a frame short of the cut: the
 * browser then waits forever for data that is never requested (see the .12s
 * rounding in nextEditorBlock), without firing 'ended'.
 * @param {{start:number,end:number}} range @param {number} position
 * @param {number[][]} buffered @param {boolean} starved playing without future data */
export function finishedCut(range,position,buffered,starved){
  if(position>=range.end-.04)return true;
  if(!starved)return false;
  // Without a loaded block here, it is waiting for a download, not finished.
  let cursor=-1;
  for(const [start,end] of buffered)if(start<=Math.max(cursor,position)+.12&&end>=position-.12)cursor=Math.max(cursor,end);
  return cursor>=range.end-.12&&position>=cursor-.25;
}
export function editorPriceCents(range,fullHour=false){
  return fullHour?5000:Math.round((range.end-range.start)*500/60);
}
export function bufferedIntervals(buffer){
  return Array.from({length:buffer.length},(_,i)=>[buffer.start(i),buffer.end(i)]);
}
// avcC starts with configurationVersion, AVCProfileIndication, compatibility, level.
export function avcCodec(data){
  const bytes=new Uint8Array(data);
  for(let i=4;i+8<=bytes.length;i++){
    if(bytes[i]===97&&bytes[i+1]===118&&bytes[i+2]===99&&bytes[i+3]===67&&bytes[i+4]===1){
      const size=new DataView(bytes.buffer,bytes.byteOffset+i-4,4).getUint32(0);
      if(size>=15&&i-4+size<=bytes.length)return 'avc1.'+Array.from(bytes.subarray(i+5,i+8),v=>v.toString(16).padStart(2,'0')).join('');
    }
  }
  throw new Error('Formato H.264 indisponível.');
}

// The recording has a full virtual duration; a seek never downloads the skipped interval.
export function seekSelection(range,position,duration){
  const at=Math.max(0,Math.min(duration-1,Math.round(position)));
  if(at>=range.start&&at<range.end)return {range,position:at};
  const start=Math.min(at,Math.max(0,duration-BLOCK_SECONDS));
  return {range:{start,end:Math.min(duration,start+BLOCK_SECONDS)},position:at};
}
/** The default cut: 30 seconds from the current moment, inside the recording. */
export function startCut(position,duration){
  const start=Math.max(0,Math.min(Math.round(position),duration-BLOCK_SECONDS));
  return {start,end:Math.min(duration,start+BLOCK_SECONDS)};
}
/** What play may reach: a cut plays only itself; without one, playback runs on
 * through the recording, block after block, inside the same bounded buffer. */
export function playbackBounds(range,cutting,duration){
  return cutting?range:{start:0,end:duration};
}
export function seekBlock(range,position){
  const at=Math.max(range.start,Math.min(range.end-1,Math.floor(position)));
  const aligned=Math.floor(at/BLOCK_SECONDS)*BLOCK_SECONDS;
  return {start:Math.max(range.start,aligned),end:Math.min(range.end,aligned+BLOCK_SECONDS)};
}
