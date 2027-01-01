import {test} from 'node:test';
import assert from 'node:assert/strict';
import {automaticFile,awaitDownload,claimDownload,downloadStates,markSaved,orderToResume,timeLeft,DOWNLOADS_KEY,MAX_AUTOMATIC_BYTES} from './autoDownload.mjs';
function storage(){const data=new Map();return {getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v)};}
test('one attempt per order, only where it was awaited',()=>{
 const s=storage();
 assert.equal(claimDownload(s,'a'),false); // recovered on another device, already ready
 awaitDownload(s,'a');awaitDownload(s,'a');
 assert.equal(claimDownload(s,'a'),true);
 assert.equal(claimDownload(s,'a'),false); // another tab, or a reload
 awaitDownload(s,'a');assert.equal(claimDownload(s,'a'),false);
 awaitDownload(s,'b');markSaved(s,'b');assert.equal(claimDownload(s,'b'),false);
 assert.deepEqual(downloadStates(s),{a:'tried',b:'saved'});
});
test('damaged or long history never fails',()=>{
 const s=storage();for(const bad of ['{','[]','null','3']){s.setItem(DOWNLOADS_KEY,bad);assert.deepEqual(downloadStates(s),{});}
 for(let i=0;i<60;i++)awaitDownload(s,`order-${i}`);
 assert.equal(Object.keys(downloadStates(s)).length,50);assert.equal(claimDownload(s,'order-59'),true);
});
test('automatic only for one file of moderate size in a browser that can download',()=>{
 const file={size_bytes:30e6};
 assert.equal(automaticFile([file],{}),file);
 for(const files of [[],[file,file],[{}],[{size_bytes:MAX_AUTOMATIC_BYTES+1}]])assert.equal(automaticFile(files,{}),null);
 assert.equal(automaticFile([file],{connection:{saveData:true}}),null);
 assert.equal(automaticFile([file],{userAgent:'Mozilla/5.0 (iPhone) Instagram 300'}),null);
 assert.equal(automaticFile([file],{userAgent:'Mozilla/5.0 (Linux; Android 14; wv) Chrome/120'}),null);
});
test('returning shows what still needs the customer',()=>{
 const e=(id,lastStatus)=>({id,lastStatus});
 assert.equal(orderToResume([e('p','pending_payment'),e('a','processing')],{}).id,'a');
 assert.equal(orderToResume([e('p','pending_payment'),e('r','ready')],{r:'saved'}).id,'p');
 assert.equal(orderToResume([e('r','ready')],{r:'tried'}).id,'r');
 assert.equal(orderToResume([e('r','ready'),e('x','expired'),e('f','failed'),e(null),e('u')],{}),undefined);
});
test('time left is omitted when the clock of the device is wrong',()=>{
 const now=Date.parse('2027-01-01T12:00:00Z'),at=minutes=>new Date(now+minutes*60000).toISOString();
 assert.equal(timeLeft(at(119.5),now),'1 h 59 min');assert.equal(timeLeft(at(60),now),'1 h');assert.equal(timeLeft(at(9),now),'9 min');assert.equal(timeLeft(at(.5),now),'menos de 1 min');
 for(const bad of [at(-1),at(300),null,'x'])assert.equal(timeLeft(bad,now),'');
});
