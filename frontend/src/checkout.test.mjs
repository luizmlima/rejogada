import {test} from 'node:test';
import assert from 'node:assert/strict';
import {payBlock,readSaved,saveEntry,requestOrder,STORAGE_KEY} from './checkout.mjs';
const memory=()=>{const map=new Map();return {getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)};};
const entry={token:'token-for-test',court:'court01',id:null,body:{mode:'replay',delivery:'both',ranges:[{start:'2026-11-26T03:00:00Z',end:'2026-11-26T03:00:10Z'}]}};
const result={id:'order-1',price_cents:500,status:'pending_payment'};
test('empty storage and durable retry entry',()=>{const s=memory();assert.deepEqual(readSaved(s),[]);saveEntry(s,[],entry);assert.deepEqual(readSaved(s),[entry]);});
test('update preserves token and other orders',()=>{const s=memory();const other={...entry,token:'other'};let entries=saveEntry(s,[other],entry);entries=saveEntry(s,entries,{...entry,id:result.id});assert.deepEqual(readSaved(s),[{...entry,id:result.id},other]);});
test('invalid storage fails closed',()=>{const s=memory();s.setItem(STORAGE_KEY,'{}');assert.throws(()=>readSaved(s));});
test('POST uses private token header and exact selection without price',async()=>{const send=async(url,opts)=>{assert.equal(url,'/api/courts/court01/orders');assert.equal(opts.method,'POST');assert.equal(opts.headers['X-Order-Token'],entry.token);assert.deepEqual(JSON.parse(opts.body),entry.body);return {ok:true,json:async()=>result};};assert.deepEqual(await requestOrder(entry,send),result);});
test('GET retrieves order with token only in header',async()=>{const send=async(url,opts)=>{assert.equal(url,'/api/orders/order-1');assert.equal(opts.headers['X-Order-Token'],entry.token);assert.equal(opts.method,undefined);return {ok:true,json:async()=>result};};assert.deepEqual(await requestOrder({...entry,id:result.id},send),result);});
test('server failure propagates without inventing success',async()=>{await assert.rejects(requestOrder(entry,async()=>({ok:false,status:422,json:async()=>({detail:'Unavailable range'})})),/422: Unavailable range/);});

import {simulatePayment,requestFiles} from './checkout.mjs';
test('test payment is explicit and requires order token',async()=>{const e={...entry,id:result.id};const send=async(url,opts)=>{assert.equal(url,'/api/orders/order-1/simulate-payment');assert.equal(opts.method,'POST');assert.equal(opts.headers['X-Order-Token'],entry.token);return {ok:true,json:async()=>({...result,status:'paid'})};};assert.equal((await simulatePayment(e,send)).status,'paid');});
test('test payment disabled unless explicitly true',async()=>{for(const value of [false,undefined,'true',1])assert.equal((await checkoutConfig(async()=>({ok:true,json:async()=>({test_payments:value})}))).test_payments,false);});
test('download request uses token only in header',async()=>{const e={...entry,id:result.id};const files=[{name:'clip.mp4',url:'/api/downloads/a/clip.mp4?signature=x'}];assert.deepEqual(await requestFiles(e,async(url,opts)=>{assert.equal(url,'/api/orders/order-1/files');assert.equal(opts.headers['X-Order-Token'],entry.token);return {ok:true,json:async()=>files};}),files);});
test('download rejects unexpected URL',async()=>{await assert.rejects(requestFiles({...entry,id:result.id},async()=>({ok:true,json:async()=>[{name:'x',url:'https://example.com/x'}]})));});
test('download metadata accepts actual positive integer bytes and rejects invalid sizes',async()=>{const e={...entry,id:result.id},file={name:'clip.mp4',url:'/api/downloads/a/clip.mp4?signature=x',size_bytes:1800000000};assert.deepEqual(await requestFiles(e,async()=>({ok:true,json:async()=>[file]})),[file]);for(const size of [0,-1,1.5,'100'])await assert.rejects(requestFiles(e,async()=>({ok:true,json:async()=>[{...file,size_bytes:size}]})),/inválida/);});

import {matchingEntry,reserveEntry,newOrderToken} from './checkout.mjs';
test('identical selection reuses pending token after ambiguous failure and reload',()=>{const s=memory();let n=0;const token=()=>`token-${++n}`;const first=reserveEntry(s,entry.court,entry.body,token);const retry=reserveEntry(s,entry.court,entry.body,token);assert.equal(retry.entry.token,first.entry.token);assert.equal(n,1);assert.equal(readSaved(s).length,1);});
test('known order id is recovered without creating a second order',()=>{const s=memory();saveEntry(s,[],{...entry,id:'existing-order'});const recovered=reserveEntry(s,entry.court,entry.body,()=>{throw Error('should not mint');});assert.equal(recovered.entry.id,'existing-order');});
test('different court, delivery or range is not silently matched',()=>{assert.equal(matchingEntry([entry],'court02',entry.body),undefined);assert.equal(matchingEntry([entry],entry.court,{...entry.body,delivery:'combined'}),undefined);assert.equal(matchingEntry([entry],entry.court,{...entry.body,ranges:[{...entry.body.ranges[0],end:'2026-11-26T03:00:20Z'}]}),undefined);});
test('matching tolerates ISO spelling and range ordering',()=>{const second={start:'2026-11-26T03:01:00Z',end:'2026-11-26T03:01:10Z'};const e={...entry,body:{...entry.body,ranges:[...entry.body.ranges,second]}};const reordered={...e.body,ranges:[second,{start:'2026-11-26T03:00:00.000Z',end:'2026-11-26T03:00:10.000Z'}]};assert.equal(matchingEntry([e],e.court,reordered),e);});
test('explicit replacement of expired token creates new attempt once',()=>{const s=memory();saveEntry(s,[],{...entry,id:'expired-order'});const next=reserveEntry(s,entry.court,entry.body,()=> 'replacement',entry.token);assert.equal(next.entry.token,'replacement');assert.equal(reserveEntry(s,entry.court,entry.body,()=>{throw Error('duplicate');},entry.token).entry.token,'replacement');assert.equal(readSaved(s).length,2);});
test('HTTP pilot fallback generates a cryptographically sourced version 4 UUID',()=>{const token=newOrderToken({getRandomValues:b=>{b.fill(255);return b;}});assert.equal(token,'ffffffff-ffff-4fff-bfff-ffffffffffff');});

import {checkoutConfig,startPix} from './checkout.mjs';
test('Pix is opt-in with exact sandbox fixture',async()=>{
 for(const c of [{pix_sandbox:true},{pix_sandbox:true,pix_fixture_cents:500},{pix_fixture_cents:5000}]){
  assert.equal((await checkoutConfig(async()=>({ok:true,json:async()=>c}))).pix_sandbox,false);
 }
 assert.equal((await checkoutConfig(async()=>({ok:true,json:async()=>({pix_sandbox:true,pix_fixture_cents:5000})}))).pix_sandbox,true);
});
test('Pix POST sends only order token, no client amount or approval',async()=>{
 const e={...entry,id:result.id};
 await startPix(e,async(url,opts)=>{assert.equal(url,'/api/orders/order-1/pix');assert.equal(opts.method,'POST');assert.equal(opts.headers['X-Order-Token'],entry.token);assert.equal(opts.body,undefined);return {ok:true,json:async()=>result};});
 await assert.rejects(startPix(e,async()=>({ok:false})),/mesmo pedido/);
});

test('quality is part of checkout identity; legacy entries match original',()=>{
 assert.equal(matchingEntry([entry],entry.court,{...entry.body,quality:'original'}),entry);
 assert.equal(matchingEntry([entry],entry.court,{...entry.body,quality:'social'}),undefined);
});

test('real Pix requires explicit non-simulated mode and separate enable switch',async()=>{
 const config=async c=>checkoutConfig(async()=>({ok:true,json:async()=>c}));
 assert.equal((await config({pix_production:true,test_payments:true})).pix_production,false);
 assert.equal((await config({pix_production:true,test_payments:false,pix_accept_new:false})).pix_accept_new,false);
 assert.equal((await config({pix_production:true,test_payments:false,pix_accept_new:true,pix_max_cents:250})).pix_max_cents,250);
});
test('real Pix sends only buyer email and private token, not amount or credentials',async()=>{
 const e={...entry,id:result.id};
 await startPix(e,async(url,opts)=>{assert.equal(opts.headers['Content-Type'],'application/json');assert.equal(opts.headers['X-Order-Token'],entry.token);assert.deepEqual(JSON.parse(opts.body),{email:'buyer@example.com'});return {ok:true,json:async()=>result};},'buyer@example.com');
});

import {paymentNotice,pixBlock,openOrder} from './checkout.mjs';
const live={test_payments:false,pix_sandbox:false,pix_production:true,pix_accept_new:true,pix_max_cents:5000};
test('environment message never contradicts the server or guesses before it answers',async()=>{
 assert.match(paymentNotice(null),/Consultando/);
 assert.doesNotMatch(paymentNotice(live),/teste/i);
 assert.match(paymentNotice({...live,pix_accept_new:false}),/suspensos/);
 assert.match(paymentNotice({...live,pix_production:false,test_payments:true}),/Ambiente de teste/);
 assert.match(paymentNotice({...live,pix_production:false,pix_sandbox:true}),/Ambiente de teste/);
 assert.match(paymentNotice({...live,pix_production:false}),/não disponível/);
 await assert.rejects(checkoutConfig(async()=>({ok:false,status:503})),/indisponíveis/);
});
test('Pix is only requested when every known precondition holds',()=>{
 assert.equal(pixBlock(null,250,'a@b.com'),'unavailable');
 assert.equal(pixBlock({...live,pix_production:false},250,'a@b.com'),'unavailable');
 assert.equal(pixBlock({...live,pix_accept_new:false},250,'a@b.com'),'suspended');
 assert.equal(pixBlock({...live,pix_max_cents:249},250,'a@b.com'),'amount');
 for(const email of ['','a','a@b','a b@c.com'])assert.equal(pixBlock(live,250,email),'email');
 assert.equal(pixBlock(live,250,' buyer@example.com '),'');
});
test('purchase replaces only a never-paid expired order, never one that may hold a charge',async()=>{
 const run=async statuses=>{const reserved=[],asked=[];const result=await openOrder(async replace=>{reserved.push(replace);return {token:'t'+reserved.length};},async e=>{asked.push(e.token);return statuses.shift();});return {reserved,asked,...result};};
 const fresh=await run([{status:'pending_payment'}]);assert.deepEqual(fresh.reserved,[null]);
 const replaced=await run([{status:'expired',download_expires_at:null},{status:'pending_payment'}]);
 assert.deepEqual(replaced.reserved,[null,'t1']);assert.equal(replaced.entry.token,'t2');
 for(const order of [{status:'expired',download_expires_at:'2026-01-01'},{status:'paid'},{status:'failed'},{status:'ready'},{status:'pending_payment',pix:{state:'review'}}])assert.deepEqual((await run([order])).reserved,[null]);
 // A second expired answer is shown, not retried in a loop.
 assert.equal((await run([{status:'expired'},{status:'expired'}])).asked.length,2);
});
const documents={termos:'a'.repeat(24),privacidade:'b'.repeat(24)};
test('nothing can be paid without the e-mail and the accepted documents',async()=>{
 const config={documents,test_payments:true,pix_sandbox:false,pix_production:false,pix_accept_new:false,pix_max_cents:0};
 const live={...config,test_payments:false,pix_production:true,pix_accept_new:true,pix_max_cents:250};
 for(const c of [config,live]){
  assert.equal(payBlock(c,250,'',true),'email');assert.equal(payBlock(c,250,'a@b.com',false),'terms');assert.equal(payBlock(c,250,'a@b.com',true),'');
  assert.equal(payBlock({...c,documents:null},250,'a@b.com',true),'terms');
 }
 assert.equal(payBlock(null,250,'a@b.com',true),'unavailable');
 for(const pay of [simulatePayment,startPix]){
  await pay({id:'order-id',token:'t'},async(url,init)=>{assert.deepEqual(JSON.parse(init.body),{email:'a@b.com',accepted:documents});return Response.json({});},'a@b.com',documents);
  await assert.rejects(pay({id:'order-id',token:'t'},async()=>new Response(null,{status:428}),'a@b.com',null),/^Error: 428/);
 }
});
