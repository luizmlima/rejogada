import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createVisiblePolling} from './visiblePolling.mjs';
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function fixture(poll){
 let visible=true, id=0;const timers=new Map();
 const polling=createVisiblePolling({poll,interval:5000,visible:()=>visible,
   schedule(fn,ms){assert.equal(ms,5000);timers.set(++id,fn);return id;},unschedule(n){timers.delete(n);}});
 return {polling,timers,show(value){visible=value;polling.visibilityChanged();},tick(){const first=timers.entries().next().value;assert.ok(first);timers.delete(first[0]);first[1]();}};
}
test('no background polling; immediate refresh on return and no parallel requests',async()=>{
 let calls=0,finish,signal;
 const f=fixture(s=>{calls++;signal=s;return new Promise(r=>finish=r);});
 f.polling.start();assert.equal(f.timers.size,1);f.tick();assert.equal(calls,1);assert.equal(f.timers.size,0);
 f.show(false);assert.equal(signal.aborted,true);f.show(true);assert.equal(calls,1);
 finish();await flush();assert.equal(calls,2);assert.equal(f.timers.size,0);
 finish();await flush();assert.equal(f.timers.size,1);f.show(false);assert.equal(f.timers.size,0);
 f.show(true);assert.equal(calls,3);finish();await flush();f.polling.stop();assert.equal(f.timers.size,0);
});
test('hidden initial page stays idle; stop cancels in-flight and never rearms',async()=>{
 let calls=0,signal,finish;const f=fixture(s=>{calls++;signal=s;return new Promise(r=>finish=r);});
 f.show(false);f.polling.start();assert.equal(f.timers.size,0);assert.equal(calls,0);
 f.show(true);assert.equal(calls,1);f.polling.stop();assert.equal(signal.aborted,true);
 finish();await flush();assert.equal(f.timers.size,0);f.show(true);assert.equal(calls,1);
});
test('failed status read uses normal delay rather than an immediate retry loop',async()=>{
 let calls=0;const f=fixture(async()=>{calls++;throw Error('network');});f.polling.start();f.tick();await flush();assert.equal(calls,1);assert.equal(f.timers.size,1);f.polling.stop();
});
