import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createPreviewSession,releaseVideo,containsPreview} from './previewSession.mjs';
test('switching players stops old transfer, not new owner',()=>{
 const session=createPreviewSession(),a=Symbol(),b=Symbol(),events=[];
 session.claim(a,()=>{events.push('a');session.release(a);});
 session.claim(b,()=>events.push('b'));session.stop();session.stop();
 assert.deepEqual(events,['a','b']);
});
test('same owner replaces without stopping itself; stale release does not clear new owner',()=>{
 const session=createPreviewSession(),a=Symbol(),b=Symbol(),events=[];
 session.claim(a,()=>events.push('old'));session.claim(a,()=>events.push('a'));
 session.claim(b,()=>events.push('b'));session.release(a);session.stop();assert.deepEqual(events,['a','b']);
});
test('native media cancellation detaches source and resets resource once',()=>{
 const calls=[];let src=true;
 const media={pause:()=>calls.push('pause'),hasAttribute:()=>src,removeAttribute:()=>{src=false;calls.push('remove');},load:()=>calls.push('load')};
 releaseVideo(media);releaseVideo(media);releaseVideo(null);assert.deepEqual(calls,['pause','remove','load','pause']);
});
test('reuse only if loaded interval contains entire request',()=>{
 const clip={start:20,end:50};assert.equal(containsPreview(clip,{start:25,end:40}),true);assert.equal(containsPreview(clip,{start:20,end:50}),true);assert.equal(containsPreview(clip,{start:19,end:50}),false);assert.equal(containsPreview(clip,{start:20,end:51}),false);assert.equal(containsPreview(null,clip),false);
});

test('sequential preview pages are requested only on playback completion',async()=>{
 const {previewPage,nextPreviewPage}=await import('./previewSession.mjs');
 const bounds={start:120,end:185};
 const first=previewPage(bounds,120,30);assert.deepEqual(first,{start:120,end:150});
 assert.equal(nextPreviewPage(first,bounds,false,30),null);
 const second=nextPreviewPage(first,bounds,true,30);assert.deepEqual(second,{start:150,end:180});
 const last=nextPreviewPage(second,bounds,true,30);assert.deepEqual(last,{start:180,end:185});
 assert.equal(nextPreviewPage(last,bounds,true,30),null);
 assert.deepEqual(previewPage({start:7,end:22},7,30),{start:7,end:22});
 assert.equal(nextPreviewPage({start:0,end:30},bounds,true,30),null);
});
test('cart continuation uses millisecond bounds and never requests outside a purchase',async()=>{
 const {previewPage,nextPreviewPage}=await import('./previewSession.mjs');
 const bounds={start:100000,end:145000};const first=previewPage(bounds,100000,30000,1000);
 assert.deepEqual(nextPreviewPage(first,bounds,true,30000,1000),{start:130000,end:145000});
 assert.equal(nextPreviewPage(first,bounds,false,30000,1000),null);
});

test('long selections share exact clock-aligned interior pages without extra data',async()=>{
 const {reusablePreviewPage,previousReusableStart}=await import('./previewSession.mjs');
 const a={start:5,end:125},b={start:13,end:93};
 assert.deepEqual(reusablePreviewPage(a,5,30),{start:5,end:30});
 assert.deepEqual(reusablePreviewPage(b,13,30),{start:13,end:30});
 assert.deepEqual(reusablePreviewPage(a,30,30),reusablePreviewPage(b,30,30));
 assert.deepEqual(reusablePreviewPage(b,90,30),{start:90,end:93});
 assert.deepEqual(reusablePreviewPage({start:13,end:43},13,30),{start:13,end:43});
 assert.equal(previousReusableStart(b,30,30),13);
 assert.equal(previousReusableStart(b,60,30),30);
});
test('alignment uses absolute timestamps even with a partial recording window',async()=>{
 const {reusablePreviewPage}=await import('./previewSession.mjs');
 assert.deepEqual(reusablePreviewPage({start:0,end:80},0,30,1,7),{start:0,end:23});
 assert.deepEqual(reusablePreviewPage({start:0,end:80},23,30,1,7),{start:23,end:53});
 const t=Date.parse('2026-12-28T21:00:00Z');
 assert.deepEqual(reusablePreviewPage({start:t+13000,end:t+93000},t+13000,30000,1000),{start:t+13000,end:t+30000});
});

test('browse seeks within current media reuse it without needing a whole extra page',async()=>{
 const {canBrowseSeek}=await import('./previewSession.mjs');
 const page={start:12,end:42};
 assert.equal(canBrowseSeek(page,12),true);
 assert.equal(canBrowseSeek(page,41),true);
 assert.equal(canBrowseSeek(page,42),false);
 assert.equal(canBrowseSeek(page,11),false);
 assert.equal(canBrowseSeek(page,NaN),false);
 assert.equal(canBrowseSeek(null,12),false);
});

 test('browsing continues past purchase markers but explicit clip playback stops',async()=>{
 const {recordingPlaybackBounds,nextPreviewPage}=await import('./previewSession.mjs');
 const range={start:0,end:24},page={start:0,end:24};
 assert.deepEqual(nextPreviewPage(page,recordingPlaybackBounds(false,range,3600),true,30),{start:24,end:54});
 assert.equal(nextPreviewPage(page,recordingPlaybackBounds(true,range,3600),true,30),null);
 assert.equal(nextPreviewPage(page,recordingPlaybackBounds(false,range,3600),false,30),null);
 const longer={start:0,end:65};
 assert.deepEqual(nextPreviewPage({start:30,end:60},recordingPlaybackBounds(true,longer,3600),true,30),{start:60,end:65});
 });
