import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createMediaRecovery,resumePosition} from './mediaRecovery.mjs';
test('transient network failure retries only once per page at the same offset',()=>{
 const r=createMediaRecovery();assert.equal(r.retry(2,true,false,12.5,30),12.5);
 assert.equal(r.retry(2,true,false,13,30),null);r.reset();assert.equal(r.retry(2,true,false,0,30),0);
});
test('paused or hidden player and non-network errors do not retry',()=>{
 const r=createMediaRecovery();assert.equal(r.retry(2,false,false,12,30),null);assert.equal(r.retry(2,true,true,12,30),null);
 for(const code of [1,3,4])assert.equal(r.retry(code,true,false,12,30),null);
 assert.equal(r.retry(2,true,false,12,30),12);
});
test('resume cannot skip outside page or restart at the exact end',()=>{
 assert.equal(resumePosition(33,30),29.75);assert.equal(resumePosition(-3,30),0);assert.equal(resumePosition(NaN,30),0);assert.equal(resumePosition(5,NaN),0);
});
