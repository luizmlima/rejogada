import test from 'node:test';
import assert from 'node:assert/strict';
import {moveMarker,quickRange,previewRange,DEFAULT_CLIP_SECONDS,playbackOffset,trackSpan} from './selection.mjs';
test('one-second marker precision and minimum length',()=>{
 assert.deepEqual(moveMarker({start:10,end:20},'start',11,3600),{start:11,end:20});
 assert.deepEqual(moveMarker({start:10,end:20},'start',25,3600),{start:25,end:26});
 assert.deepEqual(moveMarker({start:10,end:20},'end',5,3600),{start:4,end:5});
});
test('marker bounds preserve final second and full-hour selection',()=>{
 assert.deepEqual(moveMarker({start:0,end:30},'end',4000,3600),{start:0,end:3600});
 assert.deepEqual(moveMarker({start:0,end:30},'start',4000,3600),{start:3599,end:3600});
 assert.deepEqual(moveMarker({start:0,end:1},'end',-10,1),{start:0,end:1});
});
test('quick durations are anchored to selection and clipped to window',()=>{
 assert.deepEqual(quickRange(55,15,60),{start:55,end:60});
 assert.deepEqual(quickRange(15,30,3600),{start:15,end:45});
});
test('preview never crosses available recording',()=>{
 assert.deepEqual(previewRange(3599,3600),{start:3599,end:3600});
 assert.deepEqual(previewRange(-1,40),{start:0,end:30});
 assert.deepEqual(previewRange(20,3600),{start:20,end:50});
});
test('marking uses actual loaded preview, not requested cursor',()=>{
 assert.equal(playbackOffset({start:120,end:180},12.6),133);
 assert.equal(playbackOffset({start:120,end:180},100),180);
 assert.equal(playbackOffset({start:120,end:180},NaN),120);
});
test('track clips ranges to selected recording window',()=>{
 assert.deepEqual(trackSpan({start:50,end:150},{start:100,end:200}),{left:0,width:50});
 assert.deepEqual(trackSpan({start:150,end:250},{start:100,end:200}),{left:50,width:50});
 assert.equal(trackSpan({start:0,end:100},{start:100,end:200}),null);
});

test('trim handles clamp without moving the opposite edge',async()=>{
 const {trimMarker}=await import('./selection.mjs');
 const scope={start:100,end:160};
 assert.deepEqual(trimMarker({start:110,end:140},'start',150,scope),{start:139,end:140});
 assert.deepEqual(trimMarker({start:110,end:140},'end',90,scope),{start:110,end:111});
 assert.deepEqual(trimMarker({start:110,end:140},'start',0,scope),{start:100,end:140});
 assert.deepEqual(trimMarker({start:110,end:140},'end',500,scope),{start:110,end:160});
});
test('trim offset uses the visible scale and clamps at its boundaries',async()=>{
 const {trimOffset}=await import('./selection.mjs');
 const scope={start:100,end:160};
 assert.equal(trimOffset(.25,scope),115);
 assert.equal(trimOffset(-1,scope),100);
 assert.equal(trimOffset(2,scope),160);
});

test('explicit selection previews transfer only the chosen interval',async()=>{
 const {selectionPreviewRange}=await import('./selection.mjs');
 assert.deepEqual(selectionPreviewRange({start:12,end:32},3600),{start:12,end:32});
 assert.deepEqual(selectionPreviewRange({start:25,end:55},3600),{start:25,end:55});
 assert.deepEqual(selectionPreviewRange({start:29,end:95},3600),{start:29,end:89});
 assert.deepEqual(selectionPreviewRange({start:3599,end:3600},3600),{start:3599,end:3600});
 assert.deepEqual(selectionPreviewRange({start:0,end:60},3600),{start:0,end:60});
});

test('default play selection is thirty seconds, clipped to available recording',()=>{
 assert.equal(DEFAULT_CLIP_SECONDS,30);
 assert.deepEqual(quickRange(0,DEFAULT_CLIP_SECONDS,3600),{start:0,end:30});
 assert.deepEqual(quickRange(0,DEFAULT_CLIP_SECONDS,12),{start:0,end:12});
});

test('recent replay selection uses actual media time and may cross loaded page boundaries',async()=>{
 const {recentPlayedRange}=await import('./selection.mjs');
 assert.deepEqual(recentPlayedRange({start:60,end:90},12.9,3600),{start:42,end:72});
 assert.deepEqual(recentPlayedRange({start:0,end:30},12.9,3600),{start:0,end:12});
 assert.deepEqual(recentPlayedRange({start:0,end:30},30,3600),{start:0,end:30});
 assert.deepEqual(recentPlayedRange({start:90,end:100},500,100),{start:70,end:100});
 assert.equal(recentPlayedRange({start:0,end:30},0.5,3600),null);
 assert.equal(recentPlayedRange(null,20,3600),null);
 assert.equal(recentPlayedRange({start:0,end:30},NaN,3600),null);
});

test('new recording opens with 30 seconds on its first render, not the previous empty range',async()=>{
 const {recordingSelection}=await import('./selection.mjs');
 assert.deepEqual(recordingSelection({key:'',range:null},'',0),{start:0,end:0});
 assert.deepEqual(recordingSelection({key:'',range:{start:0,end:0}},'court1-hour1',3600),{start:0,end:30});
 assert.deepEqual(recordingSelection({key:'court1-hour1',range:{start:3590,end:3600}},'court2-hour1',3600),{start:0,end:30});
 assert.deepEqual(recordingSelection({key:'court1-hour1',range:{start:20,end:55}},'court1-hour1',3600),{start:20,end:55});
 assert.deepEqual(recordingSelection({key:'',range:null},'short',12),{start:0,end:12});
});
