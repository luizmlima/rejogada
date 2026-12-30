import test from 'node:test';
import assert from 'node:assert/strict';
import {imageStore} from './imageStore.mjs';
const setup=(limit=2)=>{
  const calls=[],revoked=[],waiting=[];let clock=0;
  const store=imageStore(limit,{now:()=>clock,create:b=>`url:${b}`,revoke:u=>revoked.push(u),fetcher:(path,{signal})=>{calls.push(path);return new Promise((resolve,reject)=>{waiting.push({path,ok:()=>resolve({ok:true,blob:async()=>path}),bad:()=>resolve({ok:false,status:503})});signal.addEventListener('abort',()=>reject(signal.reason));});}});
  return {store,calls,revoked,waiting,tick:n=>{clock+=n;}};
};
test('equal requests share one download and the result is reused',async()=>{
  const {store,calls,waiting}=setup();
  const both=Promise.all([store.load('a'),store.load('a')]);waiting[0].ok();
  assert.deepEqual(await both,['url:a','url:a']);assert.equal(await store.load('a'),'url:a');assert.equal(calls.length,1);
});
test('memory is bounded: the least recently used picture is released',async()=>{
  const {store,waiting,revoked}=setup();
  for(const p of ['a','b']){const load=store.load(p);waiting.at(-1).ok();await load;}
  store.peek('a');const load=store.load('c');waiting.at(-1).ok();await load;
  assert.deepEqual(revoked,['url:b']);assert.equal(store.size,2);assert.equal(store.peek('b'),undefined);
});
test('a cancelled download stores nothing and can be asked again',async()=>{
  const {store,calls,waiting}=setup();
  const first=store.load('a');store.cancel('a');await assert.rejects(first);assert.equal(store.size,0);
  const second=store.load('a');waiting[1].ok();assert.equal(await second,'url:a');assert.equal(calls.length,2);
});
test('a failure rests before the next attempt',async()=>{
  const {store,calls,waiting,tick}=setup();
  const first=store.load('a');waiting[0].bad();await assert.rejects(first);
  await assert.rejects(store.load('a'));assert.equal(calls.length,1);
  tick(30001);const again=store.load('a');waiting[1].ok();await again;assert.equal(calls.length,2);
});
