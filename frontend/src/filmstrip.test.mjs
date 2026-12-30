import test from 'node:test';
import assert from 'node:assert/strict';
import {stripPath,tileAt,tileStyle,tilesIn,unitsBetween} from './filmstrip.mjs';
test('units follow the clock grid, nearest the middle first',()=>{
  assert.deepEqual(unitsBetween(1205,1290),[1200]);
  assert.deepEqual(unitsBetween(1190,1450),[1200,1320,1080,1440]);
  assert.deepEqual(unitsBetween(1200,1320),[1200]);
});
test('only recorded tiles are drawn, wherever the recording starts',()=>{
  const tiles=tilesIn(1200,1207,1250);
  assert.deepEqual(tiles.map(t=>t.index),[1,2,3,4]);assert.equal(tiles[0].left,3);
  assert.deepEqual(tilesIn(1200,1203,1206).map(t=>[t.index,t.left]),[[0,-3]]);
  assert.equal(tilesIn(1200,0,5000).length,12);
});
test('a unit still being recorded is not confused with the complete one',()=>{
  assert.equal(stripPath('court02',1200,1400),'/api/courts/court02/filmstrip/1200');
  assert.equal(stripPath('court02',1200,1250),'/api/courts/court02/filmstrip/1200#1250');
});
test('the nearest picture and its cover crop',()=>{
  assert.deepEqual(tileAt(1259.9),{unit:1200,index:5});assert.deepEqual(tileAt(1319.999),{unit:1200,index:11});
  const narrow=tileStyle(0,50,64);assert.match(narrow.backgroundSize,/ 64px$/);assert.match(narrow.backgroundPosition,/^-31\.8/);
  assert.equal(tileStyle(2,320,64).backgroundSize,'3840px 180px');
});
