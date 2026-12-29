// No browser identity or credentials in the profile. Kai's same-origin login owns access.
export const linkKey="kai.puppet.sync.v1";
const validId=s=>typeof s==="string"&&/^[a-f0-9]{32}$/.test(s);
const valid=(v,max)=>Number.isInteger(v)&&v>=0&&v<=max;
const day=()=>Math.floor(Date.now()/86400000);
const id=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
async function send(payload,signal){
  const response=await fetch("/companion/habits/sync",{
    method:"POST",mode:"same-origin",credentials:"same-origin",redirect:"error",cache:"no-store",signal,
    headers:{"Content-Type":"application/json","X-Kai-Habits":"1"},body:JSON.stringify(payload)
  });
  if(!response.ok)throw Object.assign(Error(),{status:response.status});
  return response.json();
}
export function habitSync(memory,notify,{post=send,store=()=>localStorage,today=day,writer=id,
  locks=globalThis.navigator?.locks,
  visible=()=>!document.hidden}={}){
  let link=null,timer,active,version=0,delay=2000,paused=false,status="Off";
  function show(message){status=message;notify();}
  function read(){
    const x=JSON.parse(store().getItem(linkKey));
    if(!x)return null;
    if(!validId(x.epoch)||!validId(x.writer)||!Array.isArray(x.days)||x.days.length>2||
      new Set(x.days.map(r=>r[0])).size!==x.days.length||
      !x.days.every(r=>Array.isArray(r)&&r.length===31&&valid(r[0],1000000)&&r.slice(1).every(v=>valid(v,4))))throw Error();
    return x;
  }
  function stop(){
    version++;clearTimeout(timer);active?.abort();active=null;link=null;
    paused=false;delay=2000;memory.shared(null);
  }
  function unlink(message="Off"){
    stop();
    try{store().removeItem(linkKey);}catch{message="Clear site data to finish disconnecting";}
    show(message);
  }
  function schedule(ms){
    clearTimeout(timer);
    if(link&&memory.enabled&&!paused&&visible()){
      timer=setTimeout(()=>void run(),ms);
      timer.unref?.();
    }
  }
  function same(a,b){
    return a?.epoch===b?.epoch&&a?.writer===b?.writer;
  }
  function reload(){
    let saved;
    try{saved=memory.enabled?read():null;}catch{stop();show("Storage unavailable");return;}
    // Another tab incrementing the same writer must not abort a pending reset.
    if(link&&same(saved,link)){
      link=saved;
      if(!active&&!paused)schedule(350);
      return;
    }
    stop();link=saved;
    if(link){schedule(0);show("Connecting…");}else show("Off");
  }
  let pending=null;
  function freshDays(x,d){
    if(x.days.some(r=>r[0]>d)){
      paused=true;
      show("Clock moved back · Check time and sync again");
      return false;
    }
    x.days=x.days.filter(r=>r[0]>=d-1);
    return true;
  }
  function trim(d,current){
    if(version!==current)return;
    const x=read();
    if(!same(x,link))return reload();
    if(freshDays(x,d)){
      store().setItem(linkKey,JSON.stringify(x));
      link=x;
    }
  }
  function record(index){
    if(!link||!memory.enabled||!valid(index,29))return;
    const d=today(),atVersion=version;
    const apply=()=>{
      if(version===atVersion&&memory.enabled&&link)increment(index,d);
    };
    if(!locks)return apply();
    // Serialize read/modify/write across same-origin tabs. Never hold a lock over I/O.
    const task=locks.request(linkKey,apply).catch(()=>{
      if(version===atVersion){stop();show("Could not save pending counts");}
    });
    pending=task;
    task.finally(()=>{if(pending===task)pending=null;});
  }
  function increment(index,d){
    try{
      const x=read();
      if(!same(x,link))return reload();
      if(!freshDays(x,d))return;
      let row=x.days.find(r=>r[0]===d);
      if(!row){row=[d,...Array(30).fill(0)];x.days.push(row);}
      row[index+1]=Math.min(4,row[index+1]+1);
      store().setItem(linkKey,JSON.stringify(x));link=x;
      if(!paused){show("Pending");schedule(350);}
    }catch{stop();show("Storage unavailable");}
  }
  async function run(op="sync"){
    const requested=version;
    if(pending)await pending;
    if(requested!==version)return;
    if(!memory.enabled||active||(!link&&op!=="join")||(link&&op==="join"))return;
    clearTimeout(timer);
    const current=version;
    const control=active=new AbortController();
    const timeout=setTimeout(()=>control.abort(),8000);
    try{
      const d=today();
      if(op==="sync"&&link.days.some(r=>r[0]<d-1)){
        if(locks)await locks.request(linkKey,()=>trim(d,current));
        else trim(d,current);
        if(version!==current)return;
      }
      const before=read();
      if(!same(before,link))return reload();
      link=before;
      const payload=op==="join"?{op}:{op,epoch:link.epoch,writer:link.writer};
      if(op==="sync"){
        if(!freshDays(link,d))return;
        payload.days=link.days;
      }
      const sent=JSON.stringify(link);
      const result=await post(payload,control.signal);
      if(version!==current||!memory.enabled)return;
      // The storage event can arrive after the network reply. Check the durable
      // link directly so a delayed response cannot overwrite a new connection.
      const latest=read();
      if(!same(latest,link))return reload();
      link=latest;
      if(result?.disconnected===true)return unlink("Shared history cleared · Reconnect to start again");
      if(!validId(result?.epoch)||!valid(result.day,1000000)||Math.abs(d-result.day)>1||
        !Array.isArray(result.scores)||result.scores.length!==30||!result.scores.every(v=>valid(v,12))||
        (link&&link.epoch!==result.epoch)||op==="reset")throw Object.assign(Error(),{status:400});
      if(op==="join"){
        const created={epoch:result.epoch,writer:writer(),days:[]};
        store().setItem(linkKey,JSON.stringify(created));link=created;
      }
      memory.shared(result.scores,op==="sync");
      paused=false;delay=2000;
      const dirty=op==="sync"&&sent!==JSON.stringify(link);
      show(dirty?"Pending":"Connected");
      schedule(dirty?350:60000);
    }catch(e){
      if(version!==current)return;
      if(e.status===401||e.status===403){
        try{if(!same(link,read()))return reload();}catch{stop();show("Storage unavailable");return;}
        return unlink("Sign in and reconnect · Pending sync cleared");
      }
      if(op==="reset"){paused=true;show("Clear unconfirmed · Retry");return;}
      if(!link){show("Could not connect · Try again");return;}
      paused=[400,404,413,415,422].includes(e.status);
      if(paused)memory.shared(null);
      show(paused?"Paused · Check sign-in and clock":"Offline · Retrying");
      schedule(delay+Math.random()*500);delay=Math.min(300000,delay*2);
    }finally{
      clearTimeout(timeout);
      if(version===current){active=null;notify();}
    }
  }
  memory.onLearn(record);
  return {get linked(){return !!link;},get busy(){return !!active;},get status(){return status;},
    run,unlink,reload,stop,wake(){schedule(0);}};
}
