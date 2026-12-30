// One arm cue per stable turn. Only activity, mood and avatar time enter here.
const timing={
  ponder:[.58,.52,2.45,.56,8],
  explain:[1.04,.47,.52,.58,13],
  offer:[.27,.39,.69,.48,10],
  care:[.43,.57,1.32,.62,10],
  settle:[.32,.51,1.12,.58,15]
};
const smooth=x=>.5-.5*Math.cos(Math.PI*Math.min(1,Math.max(0,x)));
function kind(activity,mood){
  if(activity==="thinking"&&["neutral","relaxed","confused","happy"].includes(mood))return "ponder";
  if((activity==="speaking"||activity==="listening")&&["sad","concerned","worried"].includes(mood))return "care";
  if(activity==="speaking"&&mood==="neutral")return "explain";
  if(activity==="speaking"&&(mood==="happy"||mood==="excited"))return "offer";
  return null;
}

export function conversationGestures(random=Math.random){
  let previous=null,age=0,candidate=null,stable=0,used=false,active=null;
  let now=0,free=0,warm=false;
  const ready={},counts={};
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
      const take=counts[name]??0;
      counts[name]=take+1;
      // Long neutral replies sometimes get a small, single palm beat.
      if(name==="explain"&&take%3!==1)return null;
      // Leave space between flourishes. Skipped turns still use the cooldown.
      const paired=name==="offer"&&mood==="excited";
      const mirror=name==="explain"?take%2===1:
        (take-Math.floor(take/3))%2===1&&!paired&&(name==="offer"||name==="care");
      const tempo=take===0 ? 1 : .87+.24*random();
      active=take%3===2 ? null : {start:now-(stable-delay),paired,mirror,tempo};
      ready[name]=now+cooldown;
      free=now+1.6;
    }
    if(!active)return null;
    const t=(now-active.start)*active.tempo;
    if(t>=rise+hold+fall+.10){active=null;return null;}
    const envelope=lag=>smooth((t-lag)/rise)*(1-smooth((t-lag-rise-hold)/fall));
    const k=envelope(0),trail=envelope(.085);
    const out={name,hand:0,leftHand:0,tilt:0,y:0,zoom:0};
    if(name==="ponder"){
      out.hand=-k;out.chin=k;out.tilt=-.024*k;out.zoom=.008*trail;
    }else if(name==="care"){
      out.leftHand=-k;out.care=k;out.tilt=.016*k;out.y=.006*trail;out.zoom=.012*k;
    }else if(name==="explain"){
      out.hand=k;out.offer=k;out.y=-.004*k;out.tilt=.009*trail;
    }else if(name==="offer"){
      out.hand=k;out.leftHand=active.paired?trail:0;
      out.offer=k;out.leftOffer=out.leftHand;out.y=-.008*k;out.tilt=.014*trail;
    }else{
      out.hand=-trail;out.leftHand=-k;out.fidget=k;out.shift=.5-.5*Math.cos(5*t);
      out.tilt=.021*trail;out.y=.009*k;
    }
    if(active.mirror){
      [out.hand,out.leftHand]=[out.leftHand,out.hand];
      [out.offer,out.leftOffer]=[out.leftOffer,out.offer];
      out.tilt=-out.tilt;
    }
    return out;
  }
  return {step,reset};
}

// One short response per sustained turn. History stays in this renderer only.
export function turnExpression(random=Math.random){
  const history={listening:[],speaking:[]};
  const counts={listening:{},speaking:{}};
  const calm=["neutral","happy","relaxed","excited"];
  let previous=null,age=0,used=false,active=null,side=-1,streak=0,release=false;
  let tilt=0,gaze=0,pitch=0,lid=0,smile=0,last="";
  function reset(){
    active=null;release=false;used=true;age=tilt=gaze=pitch=lid=smile=0;
  }
  function step(activity,mood,dt,enabled,arms=false){
    if(!enabled||!Number.isFinite(dt)||dt<0||dt>.25){
      previous=activity;reset();
      return {gaze,pitch,tilt,lid,smile};
    }
    if(previous!==activity){
      const returning=previous==="speaking"&&activity==="idle"&&age>=1.15&&
        calm.includes(mood)&&release;
      previous=activity;age=0;used=false;active=null;release=false;
      if(returning)active={name:"release",start:.12,duration:.94};
    }
    age+=dt;
    const listening=activity==="listening";
    const eligible=listening||activity==="speaking";
    const friendly=calm.includes(mood);
    const delay=listening ? .68 : 1.18;
    if(!friendly||arms){active=null;used=true;release=false;}
    if(eligible&&!used&&age>=delay){
      used=true;
      const recent=history[activity];
      const choices=["glance","soften","incline","still"].filter(n=>!recent.includes(n)&&n!==last);
      const totals=counts[activity];
      const least=Math.min(...choices.map(n=>totals[n]??0));
      const fresh=choices.filter(n=>(totals[n]??0)===least);
      const name=streak>=2?"still":fresh[Math.floor(random()*fresh.length)]??"still";
      totals[name]=(totals[name]??0)+1;
      recent.push(name);if(recent.length>2)recent.shift();
      last=name;
      release=!listening&&name==="soften";
      streak=name==="still"?0:streak+1;
      if(name!=="still"){
        side=-side;
        active={name,start:delay,duration:.92+.48*random()};
      }
    }
    const t=active?(age-active.start)/active.duration:0;
    const pulse=(rise,fall)=>smooth(t/rise)*smooth((1-t)/fall);
    const name=active?.name;
    const away=name==="glance"?pulse(.11,.44):0;
    const warm=name==="soften"||name==="release"?pulse(.32,.46):0;
    const lean=name==="incline"?pulse(.37,.5):0;
    // Eyes acquire a new target before the head. Release the eyes first.
    const follow=(from,to,tau)=>from+(to-from)*-Math.expm1(-dt/tau);
    gaze=follow(gaze,side*(.21*away+.07*lean),.047);
    pitch=follow(pitch,-.013*away+.005*lean,.065);
    tilt=follow(tilt,side*(.012*away+.027*lean),.15);
    lid=follow(lid,.29*warm+.12*lean,.072);
    smile=follow(smile,.36*warm+.17*lean,.1);
    if(t>=1)active=null;
    return {gaze,pitch,tilt,lid,smile:friendly&&activity!=="speaking"?smile:0,name};
  }
  return {step,reset};
}
