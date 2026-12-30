import test from 'node:test';
import assert from 'node:assert/strict';
import {framePath,scrubSchedule,scrubTarget} from './scrub.mjs';
const at=second=>({second,before:false,at:second});
test('the end handle shows the last frame inside the cut',()=>{
  const end=scrubTarget({start:10,end:40},'end');
  assert.equal(end.second,40);assert.ok(end.at<40&&end.at>40-1/30);
  assert.equal(framePath('court01',1000,end),'/api/courts/court01/frame/1040?before=1');
  assert.deepEqual(scrubTarget({start:10,end:40},'start'),{second:10,before:false,at:10});
  assert.equal(framePath('court01',1000,scrubTarget({start:10,end:40},'start')),'/api/courts/court01/frame/1010');
});
test('a continuous drag decodes at most once per interval and never uses the network',()=>{
  const s=scrubSchedule(100,300);let seeks=0,fetches=0;
  for(let now=0;now<2000;now+=16){
    s.move(at(now),{loaded:now%32===0,cached:false,final:false,now});
    seeks+=Number(s.seekDue(now,false));fetches+=Number(s.fetchDue(now));
  }
  assert.ok(seeks>=15&&seeks<=20,String(seeks));assert.equal(fetches,0);
});
test('resting asks once; releasing asks at once',()=>{
  const s=scrubSchedule(100,300);
  s.move(at(5),{loaded:false,cached:false,final:false,now:0});
  assert.equal(s.fetchDue(299),false);assert.equal(s.fetchDue(300),true);assert.equal(s.fetchDue(9999),false);
  s.move(at(6),{loaded:false,cached:false,final:true,now:1000});assert.equal(s.fetchDue(1000),true);
  s.move(at(7),{loaded:false,cached:true,final:true,now:1100});assert.equal(s.fetchDue(5000),false);
  s.move(at(8),{loaded:false,cached:false,final:true,now:6000});s.clear();assert.equal(s.fetchDue(7000),false);
});
test('a slow decoder lowers its own rate, but a stalled seek does not block the handle',()=>{
  const s=scrubSchedule(100,300);
  s.move(at(1),{loaded:true,cached:false,final:false,now:0});assert.equal(s.seekDue(0,true),true);
  s.move(at(2),{loaded:true,cached:false,final:false,now:200});
  assert.equal(s.seekDue(200,true),false);assert.equal(s.seekDue(499,true),false);assert.equal(s.seekDue(500,true),true);
  s.move(at(3),{loaded:true,cached:false,final:true,now:510});assert.equal(s.seekDue(510,true),true);
});
