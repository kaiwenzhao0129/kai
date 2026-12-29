import test from "node:test";
import assert from "node:assert/strict";
import {habitSync,linkKey} from "../src/kai/backend/avatar/habit-sync.js";
import {familiarity} from "../src/kai/backend/avatar/familiarity.js";

function setup(){
  const db=new Map(),store=()=>({getItem:k=>db.get(k)??null,setItem:(k,v)=>db.set(k,v),removeItem:k=>db.delete(k)});
  const ctx={minute:30000000,db,calls:[]},today=()=>Math.floor(ctx.minute/1440);
  const post=async body=>{
    ctx.calls.push(structuredClone(body));
    if(ctx.error)throw ctx.error;
    if(ctx.reply)return ctx.reply;
    return {epoch:"a".repeat(32),scores:Array(30).fill(0),day:today()};
  };
  ctx.open=()=>{
    const memory=familiarity(store,()=>ctx.minute);
    const sync=habitSync(memory,()=>{},{writer:()=>"b".repeat(32),store,post,today,visible:()=>false});
    sync.reload();
    return {memory,sync};
  };
  return Object.assign(ctx,ctx.open());
}
test("no requests or prior uploads before explicit connection",async()=>{
  const {memory,sync,calls}=setup();
  await sync.run("join");memory.enable(true);memory.learn("tea",8);await sync.run();
  assert.deepEqual(calls,[]);
  await sync.run("join");await sync.run();
  assert.deepEqual(calls[0],{op:"join"});assert.deepEqual(calls[1].days,[]);
  sync.unlink();memory.learn("book",15);await sync.run();assert.equal(calls.length,2);
});
test("offline restart retains only bounded new counts and retries are identical",async()=>{
  const s=setup();s.memory.enable(true);await s.sync.run("join");
  s.error=Error("offline");
  for(let i=0;i<12;i++){s.minute+=3;s.memory.learn("pat");s.memory.learn("tea",8);}
  s.memory.learn("private text",14);await s.sync.run();
  assert.match(s.sync.status,/Offline/);
  const next=s.open();s.error=null;await next.sync.run();
  assert.deepEqual(s.calls[1],s.calls[2]);
  assert.equal(s.calls[2].days[0][1],4);assert.equal(s.calls[2].days[0][3],4);
  assert(!JSON.stringify(s.calls).includes("private"));
  s.minute+=2880;await next.sync.run();assert.deepEqual(s.calls.at(-1).days,[]);
  assert.deepEqual(JSON.parse(s.db.get(linkKey)).days,[]);
});
test("disconnect during a request cannot re-link a device",async()=>{
  const s=setup();s.memory.enable(true);
  let release;s.reply=new Promise(r=>{release=r;});
  const task=s.sync.run("join");s.sync.unlink();
  release({epoch:"a".repeat(32),scores:Array(30).fill(0),day:20833});
  await task;assert(!s.sync.linked);assert(!s.db.has(linkKey));
});
test("a backward clock jump keeps newer counters intact until the clock recovers",async()=>{
  const s=setup();s.memory.enable(true);await s.sync.run("join");
  s.memory.learn("tea",8);const before=s.db.get(linkKey);
  s.minute-=1440;s.memory.learn("pat");await s.sync.run();
  assert.match(s.sync.status,/Clock/);
  assert.equal(s.db.get(linkKey),before);assert.equal(s.calls.length,1);
  s.minute+=1440;await s.sync.run();
  assert.equal(s.calls.at(-1).days[0][3],1);assert.equal(s.sync.status,"Connected");
});
test("invalid response and failed reset never claim success",async()=>{
  const s=setup();s.memory.enable(true);await s.sync.run("join");
  s.reply={scores:[1,2]};await s.sync.run();assert.match(s.sync.status,/Paused/);
  s.error=Error("offline");
  await s.sync.run("reset");assert.match(s.sync.status,/unconfirmed/);
  s.error=null;s.reply={disconnected:true};await s.sync.run();
  assert(!s.db.has(linkKey));assert(!s.sync.linked);
});
test("session loss drops pending data before another login",async()=>{
  for(const status of [401,403]){
    const s=setup();s.memory.enable(true);await s.sync.run("join");
    s.memory.learn("pat");s.error={status};await s.sync.run();
    assert.match(s.sync.status,/Sign in/);assert(!s.db.has(linkKey));assert(!s.sync.linked);
    const next=s.open();s.error=null;
    await next.sync.run();assert.equal(s.calls.length,2);
    await next.sync.run("join");await next.sync.run();
    assert.deepEqual(s.calls.at(-1).days,[]);
  }
});
test("late data and late errors from an old generation cannot unlink a fresh connection",async()=>{
  for(const failure of [false,true]){
    const s=setup();s.memory.enable(true);await s.sync.run("join");
    let release;
    s.reply=new Promise((resolve,reject)=>{release=()=>failure?reject({status:401}):resolve({disconnected:true});});
    const request=s.sync.run();
    const fresh={epoch:"c".repeat(32),writer:"d".repeat(32),days:[]};
    s.db.set(linkKey,JSON.stringify(fresh));
    release();await request;
    assert(s.sync.linked);assert.deepEqual(JSON.parse(s.db.get(linkKey)),fresh);
  }
});
test("a stale tab cannot restore its link by flushing a new day",async()=>{
  const s=setup();s.memory.enable(true);await s.sync.run("join");
  s.memory.learn("pat");const other=s.open();
  other.sync.unlink();s.minute+=3000;await s.sync.run();
  assert.equal(s.calls.length,1);assert(!s.sync.linked);assert(!s.db.has(linkKey));
});
test("first connected read can personalize a fresh device without retaining remote scores",async()=>{
  const s=setup();s.memory.enable(true);await s.sync.run("join");
  const {memory,sync}=s.open();
  s.reply={epoch:"a".repeat(32),day:20833,scores:[6,...Array(29).fill(0)]};
  await sync.run();assert(memory.pending);assert.equal(memory.greeting(8),"heartfelt");
  sync.unlink();assert.equal(memory.preview(8),"softSmile");
  assert(!s.open().memory.pending);
});
