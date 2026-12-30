import {test} from 'node:test';
import assert from 'node:assert/strict';
import {canBuffer,formatBytes,formatRemaining,transfer,MAX_BUFFER_BYTES} from './download.mjs';
const url='/api/downloads/a/video.mp4?signature=x';
function response(chunks,total,options={}){return new Response(new ReadableStream({start(c){for(const chunk of chunks)c.enqueue(Uint8Array.from(chunk));c.close();}}),{headers:{'content-length':String(total),'content-type':'video/mp4'},...options});}
const signal=()=>new AbortController().signal;
test('mobile memory cap and real units',()=>{assert.equal(canBuffer(MAX_BUFFER_BYTES),true);assert.equal(canBuffer(MAX_BUFFER_BYTES+1),false);assert.equal(canBuffer(undefined),false);assert.equal(formatBytes(1800000000),'1,8 GB');assert.equal(formatBytes(27300000),'27,3 MB');assert.equal(formatRemaining(62),'1 min 2 s');});
test('incremental transfer reports actual bytes and no referrer',async()=>{const data=[],updates=[];await transfer(url,4,signal(),async c=>data.push(...c),p=>updates.push(p),async(u,o)=>{assert.equal(u,url);assert.equal(o.referrerPolicy,'no-referrer');return response([[1,2],[3,4]],4);});assert.deepEqual(data,[1,2,3,4]);assert.equal(updates.at(-1).received,4);assert.equal(updates.at(-1).remaining,0);});
test('rejects truncated response',async()=>{await assert.rejects(transfer(url,5,signal(),async()=>{},()=>{},async()=>response([[1,2]],5)),/incompleta/);});
test('rejects oversized response before writing',async()=>{let count=0;await assert.rejects(transfer(url,2,signal(),async c=>count+=c.length,()=>{},async()=>response([[1,2,3]],2)),/maior/);assert.equal(count,0);});
test('expired signed link and invalid media are rejected',async()=>{await assert.rejects(transfer(url,2,signal(),async()=>{},()=>{},async()=>new Response(null,{status:404})),/Renove/);await assert.rejects(transfer(url,2,signal(),async()=>{},()=>{},async()=>response([[1,2]],2,{headers:{'content-type':'text/html','content-length':'2'}})),/inválida/);});
test('cancellation stops subsequent writes',async()=>{const controller=new AbortController();let count=0;await assert.rejects(transfer(url,4,controller.signal,async c=>{count+=c.length;controller.abort();},()=>{},async()=>response([[1,2],[3,4]],4)),{name:'AbortError'});assert.equal(count,2);});
test('declared size mismatch fails',async()=>{await assert.rejects(transfer(url,3,signal(),async()=>{},()=>{},async()=>response([[1,2]],2)),/mudou/);});
const tagged=(chunks,total,options={})=>response(chunks,total,{headers:{'content-type':'video/mp4','content-length':String(total),etag:'"stable"',...options.headers},...('status' in options?{status:options.status}:{})});
test('resume transfers only remaining bytes with strong ETag and exact Range',async()=>{
 const data=[],requests=[];
 await transfer(url,5,signal(),async c=>data.push(...c),()=>{},async(u,o)=>{requests.push(o);return requests.length===1?tagged([[1,2]],5):tagged([[3,4,5]],3,{status:206,headers:{'content-range':'bytes 2-4/5'}});});
 assert.deepEqual(data,[1,2,3,4,5]);assert.equal(requests.length,2);assert.deepEqual(requests[1].headers,{Range:'bytes=2-','If-Range':'"stable"'});
});
test('resume rejects a full response or changed validator or wrong content range without appending',async()=>{
 for(const invalid of [tagged([[1,2,3,4,5]],5),tagged([[3,4,5]],3,{status:206,headers:{'content-range':'bytes 2-4/5',etag:'"different"'}}),tagged([[3,4,5]],3,{status:206,headers:{'content-range':'bytes 1-3/5'}})]){
  let n=0;const data=[];await assert.rejects(transfer(url,5,signal(),async c=>data.push(...c),()=>{},async()=>++n===1?tagged([[1,2]],5):invalid),/retomar/);assert.deepEqual(data,[1,2]);
 }
});
test('resume is bounded and requires progress on each response',async()=>{
 let n=0;const data=[];await assert.rejects(transfer(url,6,signal(),async c=>data.push(...c),()=>{},async()=>{const offset=n++;return offset===0?tagged([[1]],6):tagged([[offset+1]],6-offset,{status:206,headers:{'content-range':`bytes ${offset}-5/6`}});}),/incompleta/);assert.equal(n,3);assert.deepEqual(data,[1,2,3]);
});
test('write errors and weak validators never trigger a retry',async()=>{
 let n=0;await assert.rejects(transfer(url,5,signal(),async()=>{throw new Error('disk full');},()=>{},async()=>{n++;return tagged([[1,2]],5);}),/disk full/);assert.equal(n,1);
 n=0;await assert.rejects(transfer(url,5,signal(),async()=>{},()=>{},async()=>{n++;return tagged([[1,2]],5,{headers:{etag:'W/"stable"'}});}),/incompleta/);assert.equal(n,1);
});

test('admission retry preserves offset and validator after partial transfer',async()=>{
 const requests=[],data=[],delays=[];
 await transfer(url,5,signal(),async c=>data.push(...c),()=>{},async(u,o)=>{
   requests.push(o);return requests.length===1?tagged([[1,2]],5):requests.length===2?new Response(null,{status:503,headers:{'Retry-After':'5'}}):tagged([[3,4,5]],3,{status:206,headers:{'content-range':'bytes 2-4/5'}});
 },async(ms)=>{delays.push(ms);});
 assert.deepEqual(data,[1,2,3,4,5]);assert.deepEqual(delays,[5000]);assert.deepEqual(requests[1].headers,requests[2].headers);
});
test('busy retry is bounded and requires a short explicit retry-after',async()=>{
 for(const [header,expected] of [['5',4],['60',1],[null,1]]){
  let calls=0;await assert.rejects(transfer(url,5,signal(),async()=>{},()=>{},async()=>{calls++;return new Response(null,{status:503,headers:header===null?{}:{'Retry-After':header}});},async()=>{}),/ocupado/);assert.equal(calls,expected);
 }
});
test('cancel during busy retry stops further requests',async()=>{
 const ctl=new AbortController();let calls=0;
 await assert.rejects(transfer(url,5,ctl.signal,async()=>{},()=>{},async()=>{calls++;return new Response(null,{status:503,headers:{'Retry-After':'5'}});},async()=>{ctl.abort();}),{name:'AbortError'});assert.equal(calls,1);
});
test('renewing expired ticket preserves range and validator',async()=>{
 const data=[],requests=[];let renewed=0;
 await transfer(url,5,signal(),async c=>data.push(...c),()=>{},async(u,o)=>{
  requests.push([u,o]);return requests.length===1?tagged([[1,2]],5):requests.length===2?new Response(null,{status:404}):tagged([[3,4,5]],3,{status:206,headers:{'content-range':'bytes 2-4/5'}});
 },undefined,async()=>{renewed++;return url+'2';});
 assert.equal(renewed,1);assert.equal(requests[2][0],url+'2');assert.deepEqual(requests[2][1].headers,{Range:'bytes=2-','If-Range':'"stable"'});assert.deepEqual(data,[1,2,3,4,5]);
});
test('renewal is bounded',async()=>{let n=0;await assert.rejects(transfer(url,5,signal(),async()=>{},()=>{},async()=>new Response(null,{status:404}),undefined,async()=>{n++;return url;}),/Renove/);assert.equal(n,2);});


test('network failure before headers retries without duplicating bytes',async()=>{
 const data=[],delays=[];let calls=0;
 await transfer(url,2,signal(),async c=>data.push(...c),()=>{},async()=>{
  if(++calls===1)throw new TypeError('offline');return tagged([[1,2]],2);
 },async ms=>{delays.push(ms);});
 assert.deepEqual(data,[1,2]);assert.equal(calls,2);assert.deepEqual(delays,[1000]);
});
test('network failure during resume keeps exact Range and strong validator',async()=>{
 const data=[],requests=[];let calls=0;
 await transfer(url,5,signal(),async c=>data.push(...c),()=>{},async(u,o)=>{
  requests.push(o);calls++;
  if(calls===1)return tagged([[1,2]],5);
  if(calls===2)throw new TypeError('offline');
  return tagged([[3,4,5]],3,{status:206,headers:{'content-range':'bytes 2-4/5'}});
 },async()=>{});
 assert.deepEqual(data,[1,2,3,4,5]);assert.deepEqual(requests[1].headers,{Range:'bytes=2-','If-Range':'"stable"'});assert.deepEqual(requests[1].headers,requests[2].headers);
});
test('network retries are bounded and do not retry a non-network exception',async()=>{
 for(const [error,expected] of [[new TypeError('offline'),3],[new Error('unexpected'),1]]){
  let calls=0;await assert.rejects(transfer(url,5,signal(),async()=>{},()=>{},async()=>{calls++;throw error;},async()=>{}));assert.equal(calls,expected);
 }
});
test('aborting during network retry prevents another request',async()=>{
 const ctl=new AbortController();let calls=0;
 await assert.rejects(transfer(url,5,ctl.signal,async()=>{},()=>{},async()=>{calls++;throw new TypeError('offline');},async()=>{ctl.abort();}),{name:'AbortError'});
 assert.equal(calls,1);
});
