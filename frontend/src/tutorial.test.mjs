import {test} from 'node:test';
import assert from 'node:assert/strict';
import {DEMO_SECONDS,TUTORIAL_KEY,demoFrame,demoPlays,firstVisit,rememberVisit,steps} from './tutorial.mjs';
import {NO_SITE,browserStorage,siteConfig} from './site.mjs';
const storage=(entries={})=>{const map=new Map(Object.entries(entries));return {getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)};};
test('offered once, and never to who already bought or has no storage',()=>{
 const s=storage();assert.equal(firstVisit(s,'orders'),true);rememberVisit(s);assert.equal(s.getItem(TUTORIAL_KEY),'1');assert.equal(firstVisit(s,'orders'),false);
 assert.equal(firstVisit(storage({orders:'[]'}),'orders'),false);
 assert.equal(firstVisit({getItem(){throw new Error('blocked');}},'orders'),false);rememberVisit({setItem(){throw new Error('blocked');}});
 assert.equal(firstVisit(null,'orders'),false);rememberVisit(null);assert.equal(browserStorage('sessionStorage'),null);
});
test('three short steps within twenty seconds, always inside the made-up minute',()=>{
 assert.equal(steps.length,3);assert.ok(steps.length*DEMO_SECONDS<=20);assert.ok(steps.every(s=>s.text.length<=75));
 for(let s=0;s<=DEMO_SECONDS+1;s+=.05){
  const {position}=demoFrame(0,s),{end}=demoFrame(1,s),{play}=demoFrame(2,s);
  assert.ok(position>=0&&position<=60&&end>=42&&end<=57&&demoPlays()[play],String(s));
 }
});
test('site links appear only when they are really of the network',async()=>{
 const read=value=>siteConfig(async()=>Response.json(value));
 assert.deepEqual(await read({recovery:true,controller:'Arena Exemplo',instagram:'https://www.instagram.com/perfil.exemplo/',tutorial_video:null}),{recovery:true,controller:'Arena Exemplo',instagram:'https://www.instagram.com/perfil.exemplo/',tutorial_video:null});
 assert.deepEqual(await read({recovery:1,instagram:'javascript:alert(1)',tutorial_video:'https://instagram.com.evil.example/x'}),NO_SITE);
 await assert.rejects(siteConfig(async()=>new Response(null,{status:500})));
});
