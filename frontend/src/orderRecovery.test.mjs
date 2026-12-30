import {test} from 'node:test';
import assert from 'node:assert/strict';
import {recoveryCode,codeFromHash,recoveryLink,recoverOrder} from './orderRecovery.mjs';
const token='a1234567-1234-4234-8234-123456789abc';
test('private link uses fragment and normalized recovery code',()=>{
 const link=new URL(recoveryLink('https://rejogada.com.br',token));
 assert.equal(link.pathname,'/');assert.equal(link.search,'');assert.equal(codeFromHash(link.hash),token);
 assert.equal(recoveryCode(' '+token.toUpperCase()+' '),token);assert.equal(codeFromHash('#meus-videos'),null);
 assert.equal(recoveryCode('bad'),null);
});
test('recovery reconstructs a local entry from authorized response, never creates an order',async()=>{
 const order={id:'order-id',court:'court01',mode:'replay',delivery:'combined',ranges:[],status:'ready'};
 const result=await recoverOrder(token,async(path,init)=>{assert.equal(path,'/api/orders/recover');assert.equal(init.method,'POST');assert.equal(init.headers['X-Order-Token'],token);assert.equal(init.cache,'no-store');return Response.json(order);});
 assert.deepEqual(result.entry,{token,court:'court01',body:{mode:'replay',delivery:'combined',ranges:[]},id:'order-id',lastStatus:'ready'});
 await assert.rejects(recoverOrder(token,async()=>new Response(null,{status:404})),/não encontrado/);
 await assert.rejects(recoverOrder('invalid',async()=>assert.fail()),/inválido/);
});
test('recovery preserves the purchased quality',async()=>{
 const order={id:'order-id',court:'court01',mode:'replay',delivery:'combined',quality:'social',ranges:[],status:'ready'};
 const result=await recoverOrder(token,async()=>Response.json(order));
 assert.equal(result.entry.body.quality,'social');
});
