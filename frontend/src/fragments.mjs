// Previews are fragmented MP4 (moov first, one fragment every two seconds), so a
// block can be shown while it is still arriving, from the same single download.
/** Playback may start with this much video, if it is arriving faster than it plays. */
export const START_SECONDS=4;
const START_MARGIN=1.5;
/** Length of the complete fragments at the beginning of these bytes.
 * @param {Uint8Array} bytes */
export function completeFragments(bytes){
  const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
  let at=0,end=0;
  while(at+8<=bytes.length){
    let size=view.getUint32(at);
    if(size===1){if(at+16>bytes.length)break;size=Number(view.getBigUint64(at+8));}
    if(size<8||at+size>bytes.length)break;
    at+=size;
    if(view.getUint32(at-size+4)===0x6d646174)end=at;  // mdat closes a fragment
  }
  return end;
}
/** Yields a response in whole fragments, as they arrive; then whatever is left.
 * @param {Response} response @returns {AsyncGenerator<Uint8Array<ArrayBuffer>>} */
export async function* fragments(response){
  if(!response.body){yield new Uint8Array(await response.arrayBuffer());return;}
  const reader=response.body.getReader();
  let rest=new Uint8Array(0);
  try{
    for(;;){
      const {done,value}=await reader.read();
      if(done)break;
      const joined=new Uint8Array(rest.length+value.length);joined.set(rest);joined.set(value,rest.length);rest=joined;
      const end=completeFragments(rest);
      if(end){yield rest.slice(0,end);rest=rest.slice(end);}
    }
    if(rest.length)yield rest;
  }finally{void reader.cancel().catch(()=>{});}
}
/** Enough to start without stopping right after: a slow connection waits for more.
 * @param {number} ahead seconds loaded from the playhead @param {number} received seconds of
 * video received @param {number} ms time spent receiving them */
export function canStart(ahead,received,ms){
  return ahead>=START_SECONDS&&received*1000>=ms*START_MARGIN;
}
