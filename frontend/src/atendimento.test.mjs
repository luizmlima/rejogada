import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUPPORT_KEY,openTicket,orderFromHash,readTicket,saveProtocol,savedProtocols} from './atendimento.mjs';
const storage=(entries={})=>{const map=new Map(Object.entries(entries));return {getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)};};
test('protocols stay on this device, without repeating and even with storage blocked',()=>{
 const s=storage();saveProtocol(s,'A');saveProtocol(s,'B');assert.equal(saveProtocol(s,'A'),true);assert.deepEqual(savedProtocols(s),['A','B']);
 assert.deepEqual(savedProtocols(storage({[SUPPORT_KEY]:'{'})),[]);assert.deepEqual(savedProtocols(null),[]);assert.equal(saveProtocol(null,'A'),false);
});
test('an order is sent only together with its proof',async()=>{
 const sent=[];const fetcher=async(url,init)=>{sent.push([url,init.headers['X-Order-Token'],JSON.parse(init.body)]);return Response.json({protocol:'P'});};
 const request={key:'k',kind:'cancelamento',message:'m'};
 await openTicket(request,{id:'o',token:'t'},fetcher);await openTicket(request,null,fetcher);
 assert.deepEqual(sent,[['/api/support','t',{...request,order_id:'o'}],['/api/support',undefined,request]]);
});
test('failures are said plainly',async()=>{
 await assert.rejects(readTicket('x',async()=>new Response(null,{status:404})),/Protocolo não encontrado/);
 await assert.rejects(readTicket('x',async()=>{throw new TypeError('x');}),/conectar/);
 await assert.rejects(openTicket({},null,async()=>new Response(null,{status:500})),/Tente novamente/);
});
test('the order comes from the link only when it looks like one',()=>{
 assert.equal(orderFromHash('#pedido=0b2f6f0e-7a51-4c3e-9f0e-2d1a7c9b1e11'),'0b2f6f0e-7a51-4c3e-9f0e-2d1a7c9b1e11');assert.equal(orderFromHash('#pedido=<x>'),'');
});
