import test from 'node:test';import assert from 'node:assert/strict';import {ageNotices,windows,clock,overlaps,lengthSeconds,requestRanges,dayLabel,hourLabel} from './timeline.mjs';
test('midnight split and fractional boundaries',()=>{const w=windows([{start:'2026-11-25T23:59:47.359900-03:00',end:'2026-11-26T00:00:07.359900-03:00'}]);assert.deepEqual(w.map(x=>[x.day,clock(x.start),clock(x.end)]),[['2026-11-25','23:59:48','00:00:00'],['2026-11-26','00:00:00','00:00:07']]);});
test('merge adjacent intervals, preserve real gaps',()=>{let w=windows([{start:'2026-11-26T00:00:00-03:00',end:'2026-11-26T00:00:10-03:00'},{start:'2026-11-26T00:00:10-03:00',end:'2026-11-26T00:00:20-03:00'},{start:'2026-11-26T00:00:25-03:00',end:'2026-11-26T00:00:30-03:00'}]);assert.equal(w.length,2);assert.equal(lengthSeconds(w),25);});
test('adjacent selections do not overlap',()=>{assert.equal(overlaps({start:0,end:1000},{start:1000,end:2000}),false);assert.equal(overlaps({start:0,end:1000},{start:999,end:2000}),true);});
test('request timestamps preserve instant',()=>assert.equal(requestRanges([{start:0,end:1000}])[0].end,'1970-01-01T00:00:01.000Z'));

test('only an uninterrupted complete hour reaches 3600 seconds',()=>{const start=Date.parse('2026-11-29T18:00:00-03:00');const segments=Array.from({length:60},(_,i)=>({start:new Date(start+i*60000).toISOString(),end:new Date(start+(i+1)*60000).toISOString()}));assert.equal(windows(segments).length,1);assert.equal(lengthSeconds(windows(segments)),3600);assert.ok(windows(segments.filter((_,i)=>i!==20)).every(w=>lengthSeconds([w])<3600));});

import {isFullHour,conflictingRange} from './timeline.mjs';
test('full hour must be a single aligned block, not just 60 minutes',()=>{const start=Date.parse('2026-11-29T18:00:00-03:00');assert.equal(isFullHour({start,end:start+3600000}),true);assert.equal(isFullHour({start:start+1000,end:start+3601000}),false);assert.equal(isFullHour({start,end:start+3599000}),false);});
test('overlap finds the conflicting clip and permits touching boundaries',()=>{const clip={start:10000,end:20000};assert.equal(conflictingRange([clip],{start:0,end:10000}),undefined);assert.equal(conflictingRange([clip],{start:15000,end:30000}),clip);assert.equal(conflictingRange([clip],clip),clip);});

test('add button follows the overlap predicate and adjacent clips remain available',()=>{const cart=[{start:1000,end:3000}];for(const r of [{start:1000,end:3000},{start:0,end:2000},{start:2000,end:4000},{start:1500,end:2500}])assert.ok(conflictingRange(cart,r));assert.equal(conflictingRange(cart,{start:3000,end:4000}),undefined);assert.equal(conflictingRange([],{start:1000,end:3000}),undefined);});

test('day and hour labels follow the arena calendar, not the device one',()=>{
 const now=Date.parse('2026-12-30T01:00:00Z'); // still Dec 29 in the arena
 assert.equal(dayLabel('2026-12-29',now),'Hoje');assert.equal(dayLabel('2026-12-28',now),'Ontem');
 assert.match(dayLabel('2026-12-27',now),/27\/12$/);
 const start=Date.parse('2026-12-29T22:00:00Z');
 assert.deepEqual(hourLabel({start,end:start+3600000,hour:'19:00'}),{title:'19h',detail:''});
 assert.deepEqual(hourLabel({start,end:start+600000,hour:'19:00'}),{title:'19h',detail:'19:00–19:10'});
});
test('older recordings get quiet notices, and the last two hours say when they leave',()=>{
  const start=Date.UTC(2026,11,29,23),hour=3600000,window={start,end:start+hour},at=h=>ageNotices(window,start+h*hour);
  assert.deepEqual(at(2),[]);assert.deepEqual(at(23.9),[]);
  for(const h of [24.1,36,45.9]){assert.equal(at(h).length,1);assert.match(at(h)[0],/^Gravação anterior a 24 horas\. O carregamento/);}
  assert.match(at(46.5)[1],/sair do site às 20:00\./);
  assert.match(at(47.95)[1],/está saindo do site/);
});

import {grown,lastRecorded,nextLook} from './timeline.mjs';
const H18=Date.parse('2026-11-29T18:00:00-03:00'),piece=(from,to)=>({start:new Date(H18+from*60000).toISOString(),end:new Date(H18+to*60000).toISOString()});
test('an hour being recorded grows in place, and nothing new keeps the same list',()=>{
 const known=[piece(0,15)];
 assert.equal(grown(known,[piece(0,15)]),known);assert.equal(grown(known,[]),known);
 const next=grown(known,[piece(0,16)]);assert.equal(windows(next).length,1);
 assert.equal(windows(next)[0].start,windows(known)[0].start);assert.equal(lengthSeconds(windows(next)),960);
});
test('the oldest hour does not move while the 48-hour window does',()=>{
 const known=[piece(-60,0),piece(5,15)],next=grown(known,[piece(-58,0),piece(5,16)]);
 assert.deepEqual(windows(next).map(w=>[clock(w.start),clock(w.end)]),[['17:00:00','18:00:00'],['18:05:00','18:16:00']]);
});
test('a camera interruption stays a gap; the whole hour needs all of it and its end',()=>{
 const cut=windows(grown([piece(0,15)],[piece(0,15),piece(18,60)]));
 assert.equal(cut.length,2);assert.ok(!cut.some(isFullHour));
 assert.ok(!windows([piece(0,59)]).some(isFullHour));
 const turn=windows(grown([piece(0,59)],[piece(0,61)]));
 assert.deepEqual(turn.map(w=>[w.hour,isFullHour(w)]),[['18:00',true],['19:00',false]]);
});
test('looks once a minute while recording, and never again and again at what has ended',()=>{
 const now=H18,wait=(until,looked=now)=>nextLook(until,looked,now);
 assert.equal(wait(now-20000),60000);assert.equal(wait(now-20000,now-45000),15000);
 assert.equal(wait(now+3600000),60000); // a device clock that is behind
 assert.equal(wait(now-9*60000),60000); // a camera coming back
 assert.equal(wait(now-20000,now-90000),0); // back to the page after a while
 assert.equal(wait(now-3600000),null);assert.equal(wait(0),null);assert.equal(wait(now-3600000,now-30000),null);
 assert.equal(wait(now-3600000,now-90000),0);
 assert.equal(lastRecorded([piece(0,15),piece(18,20)]),H18+20*60000);assert.equal(lastRecorded([]),0);
});
