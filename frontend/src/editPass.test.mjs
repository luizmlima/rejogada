import test from 'node:test';
import assert from 'node:assert/strict';
import {PASS_KEY,rememberPass,passHeader,extraTime,nextChange} from './editPass.mjs';
const store=()=>{const m=new Map();return {getItem:k=>m.get(k)??null,setItem:(k,v)=>m.set(k,v)};};
const HOUR=3600000,start=Date.parse('2026-12-29T23:10:00Z'),limit=start+48*HOUR;
test('the first pass of an hour is kept and sent only for its court and hour',()=>{
  const s=store();
  rememberPass(s,'court01',start,'1.2.aa',start+HOUR);rememberPass(s,'court01',start+60000,'1.9.bb',start+HOUR);
  assert.deepEqual(passHeader(s,'court01',[start,start+120000]),{'X-Edit-Pass':'1.2.aa'});
  assert.deepEqual(passHeader(s,'court02',[start]),{});assert.deepEqual(passHeader(s,'court01',[start+HOUR]),{});
});
test('several hours send the oldest passes, at most four',()=>{
  const s=store();
  for(let i=5;i>=0;i--)rememberPass(s,'court01',start+i*HOUR,`${i}.1.aa`,start+HOUR);
  assert.equal(passHeader(s,'court01',[5,3,1,0,2,4].map(i=>start+i*HOUR))['X-Edit-Pass'],'0.1.aa,1.1.aa,2.1.aa,3.1.aa');
});
test('passes are discarded after they stop being useful, and damaged storage is harmless',()=>{
  const s=store();
  rememberPass(s,'court01',start,'1.2.aa',start);rememberPass(s,'court01',limit,'9.9.bb',limit+2*HOUR);
  assert.deepEqual(Object.keys(JSON.parse(s.getItem(PASS_KEY))).length,1);
  s.setItem(PASS_KEY,'{');assert.deepEqual(passHeader(s,'court01',[start]),{});
  rememberPass(s,'court01',start,'x\r\ny');rememberPass(s,'court01',start,undefined);assert.deepEqual(passHeader(s,'court01',[start]),{});
  const blocked={getItem(){throw new Error();},setItem(){throw new Error();}};
  rememberPass(blocked,'court01',start,'1.2.aa');assert.deepEqual(passHeader(blocked,'court01',[start]),{});
});
test('the countdown follows the oldest cut and ends 15 minutes after its 48 hours',()=>{
  assert.equal(extraTime([],limit),'');assert.equal(extraTime([start],limit-1),'');
  assert.match(extraTime([start+5*60000,start],limit),/ainda tem 15 minutos .* até 20:25\.$/);
  assert.match(extraTime([start],limit+14*60000+1),/ainda tem 1 minuto /);
  assert.equal(extraTime([start],limit+15*60000),'O prazo para comprar este trecho terminou.');
});
test('the text is refreshed only when it changes',()=>{
  assert.equal(nextChange([start],limit-5000),5000);assert.equal(nextChange([start],limit),60000);
  assert.equal(nextChange([start],limit+30000),30000);assert.equal(nextChange([start],limit+15*60000),null);
});
