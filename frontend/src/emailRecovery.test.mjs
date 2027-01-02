import {test} from 'node:test';
import assert from 'node:assert/strict';
import {PENDING_KEY,codeFailed,confirmCode,onlyDigits,readPending,recoveredFiles,recoveredOrders,requestCode,savePending} from './emailRecovery.mjs';
const challenge='a'.repeat(32),now=1_000_000;
const storage=(value)=>{const map=new Map(value===undefined?[]:[[PENDING_KEY,value]]);return {getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v),removeItem:k=>map.delete(k),map};};
const order={id:'one',court:'court01',status:'ready',ranges:[]};
test('a code is asked with the trimmed address and nothing else',async()=>{
 const pending=await requestCode(' a@b.com ',async(path,init)=>{assert.equal(path,'/api/recovery/code');assert.deepEqual(JSON.parse(init.body),{email:'a@b.com'});assert.equal(init.cache,'no-store');return Response.json({challenge,expires_in:300,retry_after:60},{status:202});},now);
 assert.deepEqual(pending,{challenge,until:now+300000,again:now+60000});
});
test('each refusal has its own words and wait',async()=>{
 const answer=(status,headers)=>async()=>new Response('{}',{status,headers});
 await assert.rejects(requestCode('a@b.com',answer(429,{'Retry-After':'12'})),e=>e.wait===12&&/Aguarde/.test(e.message));
 await assert.rejects(requestCode('a@b.com',answer(429,{'Retry-After':'1800'})),/mais tarde/);
 await assert.rejects(requestCode('a@b.com',answer(422)),/e-mail válido/);
 await assert.rejects(requestCode('a@b.com',answer(503)),/Não foi possível enviar/);
 await assert.rejects(requestCode('a@b.com',async()=>{throw new TypeError('x');}),/internet/);
 await assert.rejects(confirmCode(challenge,'123456',answer(400)),/incorreto ou vencido/);
 await assert.rejects(confirmCode(challenge,'123456',answer(429)),/novo código/);
});
test('the tab remembers the pending code, never the address, until it ends',()=>{
 const s=storage();savePending(s,{challenge,until:now+10,again:now});
 assert.deepEqual(readPending(s,now),{challenge,until:now+10,again:now});assert.equal(readPending(s,now+10),null);
 assert.doesNotMatch(s.getItem(PENDING_KEY),/@/);
 savePending(s,'open');assert.equal(readPending(s,now),'open');savePending(s,null);assert.equal(readPending(s,now),null);
 for(const bad of ['{','1','{"challenge":"x"}',JSON.stringify({challenge:'<'.repeat(30),until:now+9,again:now})])assert.equal(readPending(storage(bad),now),null);
});
test('pasted codes keep only six digits',()=>{assert.equal(onlyDigits(' 123 456 '),'123456');assert.equal(onlyDigits('12a3-4567'),'123456');});
test('an ended session is different from a failure and from no purchases',async()=>{
 assert.equal(await recoveredOrders(undefined,async()=>new Response(null,{status:401})),null);
 assert.deepEqual(await recoveredOrders(undefined,async()=>Response.json([])),[]);
 assert.deepEqual(await confirmCode(challenge,'123456',async(path,init)=>{assert.deepEqual(JSON.parse(init.body),{challenge,code:'123456'});return Response.json([order]);}),[order]);
 await assert.rejects(recoveredOrders(undefined,async()=>new Response(null,{status:500})),/Tente novamente/);
 await assert.rejects(recoveredOrders(undefined,async()=>Response.json([{id:1}])),/inválida/);
});
test('files come from the session route with the usual validation',async()=>{
 const files=[{name:'jogada-01.mp4',url:'/api/downloads/one/jogada-01.mp4?expires=1',size_bytes:3}];
 assert.deepEqual(await recoveredFiles('one',undefined,async(path)=>{assert.equal(path,'/api/recovery/orders/one/files');return Response.json(files);}),files);
 await assert.rejects(recoveredFiles('one',undefined,async()=>Response.json([{name:'x',url:'https://evil.example/x'}])));
 await assert.rejects(recoveredFiles('one',undefined,async()=>new Response(null,{status:410})),/encerrado/);
});
test('only a confirmed failure is a failure',async()=>{
 assert.equal(await codeFailed(challenge,async()=>Response.json({failed:true})),true);
 assert.equal(await codeFailed(challenge,async()=>new Response(null,{status:500})),false);
 assert.equal(await codeFailed(challenge,async()=>{throw new TypeError('x');}),false);
});
