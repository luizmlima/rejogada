import test from 'node:test';
import assert from 'node:assert/strict';
import {scrubSchedule,scrubTarget} from './scrub.mjs';
test('the end handle shows the last frame inside the cut',()=>{
  const end=scrubTarget({start:10,end:40},'end');
  assert.equal(end.second,40);assert.ok(end.at<40&&end.at>40-1/30);
  assert.deepEqual(scrubTarget({start:10,end:40},'start'),{second:10,at:10});
});
test('a continuous drag seeks at most once per interval and never uses the network',()=>{
  const s=scrubSchedule(100);let seeks=0,fetches=0;
  for(let now=0;now<2000;now+=16){
    s.move(now,{loaded:now%32===0,final:false});
    seeks+=Number(s.seekDue(now,false));fetches+=Number(s.fetchDue(false));
  }
  assert.ok(seeks>=15&&seeks<=20,String(seeks));assert.equal(fetches,0);
});
test('only releasing asks for video, once; loaded video asks nothing',()=>{
  const s=scrubSchedule(100);
  s.move(5,{loaded:false,final:false});assert.equal(s.fetchDue(false),false);
  s.move(6,{loaded:false,final:true});assert.equal(s.fetchDue(false),true);assert.equal(s.fetchDue(false),false);
  s.move(7,{loaded:true,final:true});assert.equal(s.fetchDue(false),false);
  s.move(8,{loaded:false,final:true});s.clear();assert.equal(s.fetchDue(false),false);assert.equal(s.target,null);
});
test('with a download under way only the latest released point waits',()=>{
  const s=scrubSchedule(100);
  for(let i=0;i<5;i++){s.move(40+i,{loaded:false,final:true});assert.equal(s.fetchDue(true),false);}
  assert.equal(s.fetchDue(false),true);assert.equal(s.target,44);assert.equal(s.fetchDue(false),false);
  // Taking the handle again before it starts withdraws the request.
  s.move(50,{loaded:false,final:true});s.move(51,{loaded:false,final:false});assert.equal(s.fetchDue(false),false);
});
test('a stalled seek is tried once more, never in a loop, and does not block the handle',()=>{
  const s=scrubSchedule(100);
  s.move(1,{loaded:true,final:false});assert.equal(s.seekDue(0,false),true);
  assert.equal(s.stalled(499,true),false);assert.equal(s.stalled(600,false),false);assert.equal(s.stalled(600,true),true);assert.equal(s.stalled(9000,true),false);
  s.move(2,{loaded:true,final:false});assert.equal(s.seekDue(200,true),false);assert.equal(s.seekDue(500,true),true);
  s.move(3,{loaded:true,final:true});assert.equal(s.seekDue(510,true),true);
});
