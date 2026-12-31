import test from 'node:test';
import assert from 'node:assert/strict';
import {momentHash,parseMoment} from '../src/sync_lab/static/routes.js';
const cases={switch:['a1','a2','a3','a4','a5','a6'],reconnect:['r1','r2','r3','r4','r5','r6','r7']};
test('stable case/action identifiers round-trip without array positions',()=>{
 const hash=momentHash({case:'switch',action:'a4'});
 assert.equal(hash,'#v=1&case=switch&action=a4');
 assert.deepEqual(parseMoment(hash,cases).state,{case:'switch',action:'a4'});
});
test('stale versions and missing/duplicate IDs restore a named paused default',()=>{
 for(const hash of ['#v=2&case=switch&action=a4','#v=1&case=switch','#v=1&v=1&case=switch&action=a4','#v=1&case=missing&action=a4']){
  const route=parseMoment(hash,cases);assert.deepEqual(route.state,{case:'switch',action:'a1'});assert.ok(route.notices.length);
 }
});
test('unknown actions fall back within their valid case, unknown fields are explained',()=>{
 const action=parseMoment('#v=1&case=reconnect&action=nope',cases);
 assert.deepEqual(action.state,{case:'reconnect',action:'r1'});
 const extra=parseMoment('#v=1&case=switch&action=a4&autoplay=1',cases);
 assert.deepEqual(extra.state,{case:'switch',action:'a4'});assert.match(extra.notices[0],/ignored/);
 assert.equal(Object.hasOwn(extra.state,'autoplay'),false);
});
test('page anchors are not interpreted as replay routes',()=>{
 assert.equal(parseMoment('#evidence',cases).isRoute,false);
 assert.equal(parseMoment('',cases).isRoute,false);
});
