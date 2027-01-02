import test from 'node:test';
import assert from 'node:assert/strict';
import {canStart,completeFragments,fragments} from './fragments.mjs';
const box=(type,size)=>{const b=new Uint8Array(size);new DataView(b.buffer).setUint32(0,size);b.set([...type].map(c=>c.charCodeAt(0)),4);return b;};
const join=parts=>{const all=new Uint8Array(parts.reduce((n,p)=>n+p.length,0));let at=0;for(const p of parts){all.set(p,at);at+=p.length;}return all;};
const file=join([box('ftyp',24),box('moov',700),box('moof',120),box('mdat',5000),box('moof',120),box('mdat',3000),box('mfra',60)]);
const sent=(bytes,step)=>new Response(new ReadableStream({start(c){for(let i=0;i<bytes.length;i+=step)c.enqueue(bytes.slice(i,i+step));c.close();}}));
const all=async response=>{const pieces=[];for await(const p of fragments(response))pieces.push(p);return pieces;};
test('only whole fragments are taken, the first with the header',()=>{
  assert.equal(completeFragments(file.subarray(0,700)),0);
  assert.equal(completeFragments(file.subarray(0,5843)),0);
  assert.equal(completeFragments(file.subarray(0,5844)),5844);
  assert.equal(completeFragments(file),8964);
});
test('whatever the size of the network pieces, the same bytes arrive in order',async()=>{
  for(const step of [1000,4096,file.length]){
    const pieces=await all(sent(file,step));
    assert.deepEqual(join(pieces),file);
    assert.ok(pieces.length<=3);
  }
  assert.equal((await all(sent(file,1000)))[0].length,5844);
});
test('a file without fragments still arrives complete',async()=>{
  const plain=box('free',900);assert.deepEqual(join(await all(sent(plain,100))),plain);
});
test('giving up cancels the download',async()=>{
  let cancelled=false;
  const response=new Response(new ReadableStream({start(c){c.enqueue(file.slice(0,6000));},cancel(){cancelled=true;}}));
  for await(const _ of fragments(response))break;
  assert.ok(cancelled);
});
test('playback starts early only when video arrives faster than it plays',()=>{
  assert.equal(canStart(2,2,300),false);
  assert.equal(canStart(4,4,700),true);
  assert.equal(canStart(6,6,5000),false);
  assert.equal(canStart(20,20,10000),true);
});
