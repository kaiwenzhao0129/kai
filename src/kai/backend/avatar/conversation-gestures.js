// One arm cue per stable turn. Only activity, mood and avatar time enter here.
const timing={
  ponder:[.58,.52,2.45,.56,8],
  offer:[.27,.39,.69,.48,10],
  care:[.43,.57,1.32,.62,10],
  settle:[.32,.51,1.12,.58,15]
};
const smooth=x=>.5-.5*Math.cos(Math.PI*Math.min(1,Math.max(0,x)));
function kind(activity,mood){
  if(activity==="thinking"&&["neutral","relaxed","confused","happy"].includes(mood))return "ponder";
  if((activity==="speaking"||activity==="listening")&&["sad","concerned","worried"].includes(mood))return "care";
  if(activity==="speaking"&&(mood==="happy"||mood==="excited"))return "offer";
  return null;
}

export function conversationGestures(){
  let previous=null,age=0,candidate=null,stable=0,used=false,active=null;
  let now=0,free=0,warm=false;
  const ready={};
  function reset(){
    active=candidate=null;stable=age=0;warm=false;used=true;
  }
  function step(activity,emotion,dt,enabled){
    const mood=String(emotion??"").trim().toLowerCase();
    // A manual cue owns the arms, but elapsed avatar time still counts
    // toward cooldowns so the next turn is not silently swallowed.
    const valid=Number.isFinite(dt)&&dt>=0&&dt<=.25;
    if(valid)now+=dt;
    if(!enabled||!valid){
      previous=activity;reset();return null;
    }
    if(activity!==previous){
      warm=previous==="speaking"&&age>=1.2&&!used&&activity==="idle"&&
        candidate===null&&warm;
      previous=activity;age=stable=0;used=false;active=candidate=null;
    }
    age+=dt;
    if(activity==="speaking")warm=mood==="relaxed";
    if(activity==="idle"&&!["neutral","relaxed","happy"].includes(mood))warm=false;
    const name=activity==="idle"&&warm?"settle":kind(activity,mood);
    if(name!==candidate){
      candidate=name;stable=0;
      if(active)active=null;
    }
    if(!name)return null;
    stable+=dt;
    const [delay,rise,hold,fall,cooldown]=timing[name];
    if(!used&&stable+1e-9>=delay){
      used=true;
      if(now<free||now<(ready[name]??0))return null;
      active={start:now-(stable-delay),paired:name==="offer"&&mood==="excited"};
      ready[name]=now+cooldown;
      free=now+1.6;
    }
    if(!active)return null;
    const t=now-active.start;
    if(t>=rise+hold+fall+.10){active=null;return null;}
    const envelope=lag=>smooth((t-lag)/rise)*(1-smooth((t-lag-rise-hold)/fall));
    const k=envelope(0),trail=envelope(.085);
    const out={name,hand:0,leftHand:0,tilt:0,y:0,zoom:0};
    if(name==="ponder"){
      out.hand=-k;out.chin=k;out.tilt=-.024*k;out.zoom=.008*trail;
    }else if(name==="care"){
      out.leftHand=-k;out.care=k;out.tilt=.016*k;out.y=.006*trail;out.zoom=.012*k;
    }else if(name==="offer"){
      out.hand=k;out.leftHand=active.paired?trail:0;
      out.offer=k;out.leftOffer=out.leftHand;out.y=-.008*k;out.tilt=.014*trail;
    }else{
      out.hand=-trail;out.leftHand=-k;out.fidget=k;out.shift=.5-.5*Math.cos(5*t);
      out.tilt=.021*trail;out.y=.009*k;
    }
    return out;
  }
  return {step,reset};
}
