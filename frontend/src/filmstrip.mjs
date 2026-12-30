// Timeline pictures: one image holds 12 frames, 10 seconds apart, on a clock
// grid shared by every visitor and every cut. See backend/editor_images.py.
export const TILE_SECONDS=10;
export const TILES=12;
export const UNIT_SECONDS=TILE_SECONDS*TILES;
/** Units covering [from,to), in epoch seconds, the ones nearest the middle first. */
export function unitsBetween(from,to){
  const units=[];
  for(let u=Math.floor(from/UNIT_SECONDS)*UNIT_SECONDS;u<to;u+=UNIT_SECONDS)units.push(u);
  const middle=(from+to-UNIT_SECONDS)/2;
  return units.sort((a,b)=>Math.abs(a-middle)-Math.abs(b-middle));
}
/** The fragment never reaches the server: it separates a unit that is still
 * growing at the live edge from the same unit after it is complete. */
export function stripPath(court,unit,end){
  return `/api/courts/${court}/filmstrip/${unit}${end<unit+UNIT_SECONDS?`#${end}`:''}`;
}
/** Tiles of one unit inside a recording. A tile shows its middle second, so it
 * exists only when that second was recorded. */
export function tilesIn(unit,start,end){
  return Array.from({length:TILES},(_,index)=>({index,at:unit+index*TILE_SECONDS}))
    .filter(t=>t.at+TILE_SECONDS/2>=start&&t.at+TILE_SECONDS/2<end).map(t=>({index:t.index,left:t.at-start}));
}
/** Where to find the picture closest to an epoch second. */
export function tileAt(second){
  const unit=Math.floor(second/UNIT_SECONDS)*UNIT_SECONDS;
  return {unit,index:Math.min(TILES-1,Math.floor((second-unit)/TILE_SECONDS))};
}
/** Cover the cell without distortion, whatever its width. */
export function tileStyle(index,width,height){
  const w=Math.max(width,height*16/9),h=w*9/16;
  return {backgroundSize:`${TILES*w}px ${h}px`,backgroundPosition:`${-index*w-(w-width)/2}px ${-(h-height)/2}px`};
}
