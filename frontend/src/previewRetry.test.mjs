import test from 'node:test';
import assert from 'node:assert/strict';
import {fetchPreviewWithRetry,abortableDelay} from './previewRetry.mjs';
const path='/api/courts/court01/preview';
const res=(status,header)=>new Response('{}',{status,headers:header===undefined?{}:{'Retry-After':header}});
const run=async (responses,init={})=>{
  const waits=[];let calls=0;
  const result=await fetchPreviewWithRetry(path,init,async (p,options)=>{assert.equal(p,path);assert.equal(options,init);return responses[calls++];},async ms=>{waits.push(ms);},()=>0.5);
  return {status:result.status,waits,calls};
};
test('preview retries explicit busy responses, then succeeds',async()=>{
  assert.deepEqual(await run([res(429,'5'),res(503,'5'),res(200)]),{status:200,waits:[6000,8000],calls:3});
});
test('preview honors long rate limit and bounded wait budget',async()=>{
  assert.deepEqual(await run([res(429,'60'),res(429,'60')]),{status:429,waits:[61000],calls:2});
});
test('preview retry count is bounded',async()=>{
  const {status,waits,calls}=await run(Array.from({length:20},()=>res(503,'5')));
  assert.equal(status,503);assert.deepEqual(waits.slice(0,6),[6000,8000,10000,12000,13000,13000]);
  assert.ok(calls<=12&&waits.reduce((a,b)=>a+b,0)<=120000);
});
test('the page is told when the server asks to wait, never for a direct answer',async()=>{
  const told=[];const answers=[res(503,'5'),res(200)];
  await fetchPreviewWithRetry(path,{},async()=>answers.shift(),async()=>{},()=>0,b=>told.push(b));
  await fetchPreviewWithRetry(path,{},async()=>res(200),async()=>{},()=>0,b=>told.push(b));
  assert.deepEqual(told,[true]);
});
test('processing failures, invalid selections and invalid retry headers are not retried',async()=>{
  for(const response of [res(503),res(422,'5'),res(429,'invalid'),res(503,'120')]){
    assert.deepEqual(await run([response]),{status:response.status,waits:[],calls:1});
  }
});
test('cancel interrupts retry wait without issuing another request',async()=>{
  const controller=new AbortController();let calls=0;
  await assert.rejects(fetchPreviewWithRetry(path,{signal:controller.signal},async()=>{calls++;return res(429,'5');},async(ms,signal)=>{controller.abort();await abortableDelay(ms,signal);}),{name:'AbortError'});
  assert.equal(calls,1);
});
test('network failure is not retried',async()=>{
  let calls=0;await assert.rejects(fetchPreviewWithRetry(path,{},async()=>{calls++;throw new TypeError('offline');}),TypeError);assert.equal(calls,1);
});
test('read-only media fetch retries admission and preserves the abort signal',async()=>{
 const signal=new AbortController().signal;const init={signal,referrerPolicy:'no-referrer'};
 const path='/api/previews/id?signature=opaque';let calls=0;
 const result=await fetchPreviewWithRetry(path,init,async(p,opts)=>{
  assert.equal(p,path);assert.equal(opts,init);return ++calls===1?res(503,'5'):res(200);
 },async()=>{},()=>0);
 assert.equal(result.status,200);assert.equal(calls,2);
});
