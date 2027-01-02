import test from 'node:test';
import assert from 'node:assert/strict';
import {editorDiscard,wholeBlock,loadedAhead,nextEditorBlock,selectedPosition,editorPriceCents,avcCodec,seekSelection,startCut,playbackBounds,seekBlock,editorBufferTarget,editorEvictBefore,blockAhead} from './editorBuffer.mjs';
test('initial editor fetch is exactly 30 seconds, including when paused',()=>{
 assert.deepEqual(nextEditorBlock({start:0,end:30},0,[],false,true),{start:0,end:30});
 assert.equal(nextEditorBlock({start:0,end:30},0,[[0,30]],true),null);
});
test('expanding selection does not fetch until play and never goes beyond selection',()=>{
 const r={start:0,end:70};assert.equal(nextEditorBlock(r,0,[[0,30]],false),null);
 assert.deepEqual(nextEditorBlock(r,0,[[0,30]],true),{start:30,end:60});
 assert.deepEqual(nextEditorBlock(r,1,[[0,60]],true),{start:60,end:70});
 assert.equal(nextEditorBlock(r,35,[[30,70]],true),null);
});
test('one-hour selection has bounded lookahead and resumes after evicting',()=>{
 const r={start:0,end:3600};assert.equal(nextEditorBlock(r,0,[[0,60]],true),null);
 assert.deepEqual(nextEditorBlock(r,31,[[30,90]],true),{start:90,end:120});
 assert.deepEqual(nextEditorBlock(r,120,[[30,90]],true),{start:120,end:150});
});
test('arbitrary cut and exact partial final block',()=>{
 const r={start:123,end:159};assert.deepEqual(nextEditorBlock(r,123,[],true),{start:123,end:150});
 assert.deepEqual(nextEditorBlock(r,140,[[123,150]],true),{start:150,end:159});
 assert.equal(nextEditorBlock(r,159,[[123,159]],true),null);
});
test('replay always starts at selected start after edits and price per second',()=>{
 assert.equal(selectedPosition({start:25,end:52},40,true),25);
 assert.equal(selectedPosition({start:25,end:52},40,false),40);
 assert.equal(selectedPosition({start:25,end:52},52,false),25);
 assert.equal(editorPriceCents({start:0,end:30}),250);
 assert.equal(editorPriceCents({start:0,end:70}),583);
 assert.equal(editorPriceCents({start:0,end:3600},true),5000);
});
test('AVC codec inferred from initialization data',()=>{
 const x=Uint8Array.from([0,0,0,15,97,118,99,67,1,100,0,31,255,0,0]);
 assert.equal(avcCodec(x.buffer),'avc1.64001f');assert.throws(()=>avcCodec(new ArrayBuffer(4)));
});

test('virtual hour seek downloads only the selected destination block',()=>{
 const first={start:0,end:30};
 assert.deepEqual(seekSelection(first,1800,3600),{range:{start:1800,end:1830},position:1800});
 assert.deepEqual(seekSelection(first,3600,3600),{range:{start:3570,end:3600},position:3599});
 assert.deepEqual(seekBlock({start:3570,end:3600},3599),{start:3570,end:3600});
 assert.deepEqual(seekSelection({start:50,end:150},110,3600),{range:{start:50,end:150},position:110});
 assert.deepEqual(seekBlock({start:50,end:150},110),{start:90,end:120});
});

test('adaptive buffer grows only when needed and respects data saver',()=>{
 assert.equal(editorBufferTarget(0),60);
 assert.equal(editorBufferTarget(3999),60);
 assert.equal(editorBufferTarget(4000),90);
 assert.equal(editorBufferTarget(9000,true),60);
 // The third block ahead waits while other visitors queue for their first one.
 assert.equal(editorBufferTarget(9000,false,14999),90);
 assert.equal(editorBufferTarget(40000,false,15000),60);
 const r={start:0,end:3600};
 assert.deepEqual(nextEditorBlock(r,0,[[0,60]],true,false,90),{start:60,end:90});
 assert.equal(nextEditorBlock(r,1,[[0,90]],true,false,90),null);
 assert.deepEqual(nextEditorBlock(r,30,[[0,90]],true,false,90),{start:90,end:120});
 assert.equal(nextEditorBlock(r,30,[[0,90]],false,false,90),null);
});
test('retain one completed block; evict old blocks only as playback advances',()=>{
 for(const [at,before] of [[0,0],[30,0],[59.9,0],[60,30],[89.9,30],[90,60],[3599,3540]])assert.equal(editorEvictBefore(at),before);
});
test('reuse clock-aligned interiors for overlapping cuts and never re-fetch an already loaded partial edge',()=>{
 const a={start:11,end:123},b={start:24,end:135};
 assert.deepEqual(nextEditorBlock(a,11,[],false,true),{start:11,end:30});
 assert.deepEqual(nextEditorBlock(b,24,[],false,true),{start:24,end:30});
 assert.deepEqual(nextEditorBlock(a,11,[[11,30]],true),{start:30,end:60});
 assert.deepEqual(nextEditorBlock(b,24,[[24,30]],true),{start:30,end:60});
 assert.deepEqual(nextEditorBlock({start:0,end:80},0,[[0,20]],true),{start:20,end:30});
 assert.deepEqual(nextEditorBlock({start:0,end:80},62,[[0,30]],false,true),{start:60,end:80});
});
test('one hour simulation never prefetches more than the 90-second cap',()=>{
 const r={start:0,end:3600};let loaded=[];
 for(let t=0;t<3600;t++){
  const cutoff=editorEvictBefore(t);loaded=loaded.map(([a,b])=>[Math.max(a,cutoff),b]).filter(([a,b])=>a<b);
  for(let i=0;i<4;i++){
   const block=nextEditorBlock(r,t,loaded,true,false,90);if(!block)break;
   assert.ok(block.end>block.start&&block.end-block.start<=30);
   assert.ok(block.end<=Math.min(r.end,t+90));
   loaded.push([block.start,block.end]);loaded.sort((a,b)=>a[0]-b[0]);
  }
  assert.ok(loaded.some(([a,b])=>a<=t&&b>t),`Missing data at ${t}`);
  assert.ok(loaded.length<=5);
 }
});

import {finishedCut} from './editorBuffer.mjs';
test('a cut whose last block ends a frame short still finishes',()=>{
 const cut={start:0,end:30};
 // Observed in Chromium: buffered to 29.999, stuck at 29.94 without 'ended'.
 for(const at of [29.939,29.95,29.959])assert.equal(finishedCut(cut,at,[[0,29.999]],true),true);
 assert.equal(finishedCut(cut,29.85,[[0,29.9]],true),true);
 assert.equal(finishedCut(cut,29.97,[[0,29.999]],false),true);
});
test('buffering, pause or a missing block is never mistaken for the end',()=>{
 const cut={start:0,end:60};
 assert.equal(finishedCut(cut,29.96,[[0,30]],true),false);
 assert.equal(finishedCut(cut,59.9,[[0,60]],false),false);
 assert.equal(finishedCut(cut,45,[[30,60]],true),false);
 assert.equal(finishedCut(cut,59.9,[],true),false);
 assert.equal(finishedCut(cut,20,[[0,20],[30,60]],true),false);
});

test('a cut starts with 30 seconds from the current moment, only inside the recording',()=>{
  assert.deepEqual(startCut(12,3600),{start:12,end:42});
  assert.deepEqual(startCut(0,3600),{start:0,end:30});
  assert.deepEqual(startCut(3590,3600),{start:3570,end:3600});
  assert.deepEqual(startCut(5,20),{start:0,end:20});
});
test('watching without a cut runs through the whole recording in 30-second blocks',()=>{
  const cut={start:10,end:40};
  assert.deepEqual(playbackBounds(cut,true,3600),cut);
  const all=playbackBounds(cut,false,3600);
  assert.deepEqual(all,{start:0,end:3600});
  // Opening the recording still loads one block, and pausing loads nothing.
  assert.deepEqual(nextEditorBlock(all,0,[],false,true),{start:0,end:30});
  assert.equal(nextEditorBlock(all,0,[[0,30]],false),null);
  // Playing asks for the next block by itself, up to the same limit as a cut.
  assert.deepEqual(nextEditorBlock(all,1,[[0,30]],true),{start:30,end:60});
  assert.deepEqual(nextEditorBlock(all,1,[[0,60]],true),{start:60,end:90});
  assert.equal(nextEditorBlock(all,1,[[0,90]],true),null);
  assert.equal(nextEditorBlock(all,3599,[[3570,3600]],true),null);
});
test('handles far apart never hold more video than playback does',()=>{
  const size=(all,gone)=>all.concat(gone.map(([a,b])=>[b,a])).reduce((n,[a,b])=>n+b-a,0);
  assert.deepEqual(editorDiscard([[0,120]],5,[0]),[]);
  // Both handles stay, and the least recently used blocks leave first.
  assert.deepEqual(editorDiscard([[0,60],[300,360],[600,630]],610,[600,0,30,300]),[[330,360]]);
  assert.deepEqual(editorDiscard([[0,30],[300,330],[600,630],[900,930],[1200,1230]],1210,[1200,0,900,600,300]),[[300,330]]);
  // What surrounds the playhead is never given up for an old block.
  const playing=[[0,30],[570,690]];
  assert.deepEqual(editorDiscard(playing,605,[600,0]),[[0,30]]);
  assert.equal(size(playing,editorDiscard(playing,605,[600,0])),120);
  assert.deepEqual(editorDiscard([[0,180]],75,[60]),[[0,30]]);
  assert.deepEqual(editorDiscard([[0,210]],125,[120]),[[0,30],[30,60],[60,90]]);
});
test('an earlier play is still in memory after working on others',()=>{
  const buffered=[[30,60],[600,630],[1200,1230]];
  assert.deepEqual(editorDiscard(buffered,1205,[1200,600,30]),[]);
  assert.equal(nextEditorBlock({start:35,end:50},35,buffered,false,true),null);
  assert.deepEqual(nextEditorBlock({start:35,end:50},35,buffered,true),null);
});
test('seconds loaded from a moment stop at the first gap',()=>{
  assert.equal(loadedAhead([[0,10],[10.05,20],[25,30]],4),16);
  assert.equal(loadedAhead([[0,10]],12),0);
});
test('only who still has a whole block to watch lets others go first',()=>{
 assert.equal(blockAhead(10,[]),false);
 assert.equal(blockAhead(10,[[0,30]]),false);
 assert.equal(blockAhead(10,[[0,30],[30,60]]),true);
 assert.equal(blockAhead(10,[[60,90]]),false);
 assert.equal(blockAhead(31,[[0,60]]),false);
});
test('a block given up halfway is completed with the shared block, never a new one',()=>{
 const partial=[{start:600,end:630}],rest=nextEditorBlock({start:600,end:640},601,[[600,626]],true);
 assert.deepEqual(rest,{start:626,end:630});
 assert.deepEqual(wholeBlock(rest,partial),{start:600,end:630});
 assert.deepEqual(wholeBlock({start:630,end:640},partial),{start:630,end:640});
});
