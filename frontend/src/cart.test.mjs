import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readCart,saveCart,cartMode,validCart,editCart,previewClip,fullHourOffer,forgetPermanentCarts,CART_KEY} from './cart.mjs';
const t=Date.parse('2026-12-02T22:00:00Z'),r=(a,b)=>({start:t+a*1000,end:t+b*1000});
const memory=()=>{const data=new Map();return {getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v),removeItem:k=>data.delete(k)};};
test('cart survives reload and is isolated by court',()=>{const s=memory();saveCart(s,'court01',[r(10,40)]);saveCart(s,'court02',[r(50,80)]);assert.deepEqual(readCart(s,'court01'),[r(10,40)]);assert.deepEqual(readCart(s,'court02'),[r(50,80)]);saveCart(s,'court01',[]);assert.deepEqual(readCart(s,'court01'),[]);assert.deepEqual(readCart(s,'court02'),[r(50,80)]);});
test('invalid stored cart fails without replacing it',()=>{const s=memory();s.setItem(CART_KEY+':court01','{"mode":"replay","ranges":[{"start":0,"end":0}]}');assert.throws(()=>readCart(s,'court01'));assert.throws(()=>saveCart(s,'court01',[r(0,2),r(1,3)]));assert.match(s.getItem(CART_KEY+':court01'),/"end":0/);});
test('edit keeps other clips, sorts, rejects overlap and permits adjacent intervals',()=>{const cart=[r(10,40),r(60,90)],block=r(0,3600);assert.deepEqual(editCart(cart,0,r(90,120),block).ranges,[r(60,90),r(90,120)]);assert.match(editCart(cart,0,r(55,70),block).error,/sobrepõe/);assert.deepEqual(cart,[r(10,40),r(60,90)]);});
test('edit rejects out-of-window, zero-duration and missing recordings',()=>{const cart=[r(10,40)];for(const [next,block] of [[r(-1,40),r(0,3600)],[r(10,10),r(0,3600)],[r(10,40),null]])assert.ok(editCart(cart,0,next,block).error);});
test('editing into an exact clock hour converts the purchase only when alone',()=>{const block=r(0,3600);assert.equal(editCart([r(10,40)],0,block,block).mode,'full_hour');assert.equal(cartMode([block]),'full_hour');assert.ok(editCart([r(10,40),r(3600,3620)],0,block,block).error);});
test('limits reject more than thirty clips, fractional seconds and total over one hour',()=>{assert.equal(validCart(Array.from({length:31},(_,i)=>r(i*2,i*2+1)),'replay'),false);assert.equal(validCart([r(0,1800),r(2000,4000)],'replay'),false);assert.equal(validCart([r(0.1,1)],'replay'),false);assert.equal(validCart([r(0,3600)],'full_hour'),true);});
test('cart preview requests exactly the short clip or first aligned page of a long one',()=>{assert.deepEqual(previewClip(r(15,45)),r(15,45));assert.deepEqual(previewClip(r(15,300)),r(15,30));});

test('long previews page only inside the selected clip',()=>{assert.deepEqual(previewClip(r(15,80),t+45000),r(45,60));assert.deepEqual(previewClip(r(15,80),t+75000),r(75,80));assert.deepEqual(previewClip(r(15,20),t+100000),r(19,20));});

test('the full hour is suggested only when it is cheaper and contains every cut',()=>{
 const hour=Date.parse('2026-12-29T22:00:00Z'),recordings=[{start:hour,end:hour+3600000}];
 const cuts=[{start:hour,end:hour+660000}];
 assert.equal(fullHourOffer(cuts,recordings,5500),recordings[0]);
 assert.equal(fullHourOffer(cuts,recordings,5000),null);
 assert.equal(fullHourOffer([...cuts,{start:hour+3600000,end:hour+3660000}],recordings,6000),null);
 assert.equal(fullHourOffer(cuts,[{start:hour,end:hour+3000000}],5500),null);
 assert.equal(fullHourOffer(recordings,recordings,5000),null);
});

test('selections kept permanently by earlier versions are forgotten, orders are not',()=>{
  const data=new Map([['arena-replay.cart.v1:court01','x'],['arena-replay.order','keep'],['arena-replay.cart.v1:court02','x'],['other','keep']]);
  const storage={get length(){return data.size;},key:i=>[...data.keys()][i]??null,removeItem:k=>data.delete(k)};
  forgetPermanentCarts(storage);
  assert.deepEqual([...data.keys()],['arena-replay.order','other']);
  forgetPermanentCarts({get length(){throw new Error('blocked');}});
});
