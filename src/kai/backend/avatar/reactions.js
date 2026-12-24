import {chooseIdle,softSmile} from "./idle-reactions.js";
import {patPose} from "./pat-pose.js";
// Local performance cues only. The feed remains the authority on Kai's mood.
export const cues = {
  wink: ["Wink", 1.45], giggle: ["Giggle", 2.15], curious: ["Curious", 2.6],
  blush: ["Shy blush", 2.8], adore: ["Hearts", 2.5], surprise: ["Surprise", 1.65],
  nod: ["Double nod", 1.55], shake: ["Shake head", 1.65], glance: ["Look around", 3.6],
  sigh: ["Deep breath", 3.8], yawn: ["Yawn", 3.5], doze: ["Doze off", 5.2],
  softSmile: ["Soft smile", 2.75],
};
const ease = x => (1-Math.cos(Math.PI*Math.max(0,Math.min(1,x))))/2;
const initial = () => ({x:0,y:0,tilt:0,zoom:0,eyes:0,blink:0,blinkLeft:0,
  happy:0,smile:0,laugh:0,aa:0,oh:0,blush:0,spark:0,heart:0,sleep:0,alert:0});

function keyframe(name,t) {
  const p=initial();
  const hold=(a,b,c,d)=>ease((t-a)/(b-a))*(1-ease((t-c)/(d-c)));
  const pulse=(a,b,c)=>hold(a,b,b,c);
  const beat=hold(0,.24,.61,1);
  switch(name){
    case "softSmile":
      Object.assign(p,softSmile(t)); break;
    case "wink":
      p.tilt=-.089*beat; p.blinkLeft=hold(.14,.20,.37,.48);
      p.smile=hold(.01,.14,.61,.92);
      p.spark=hold(.18,.3,.53,.91); p.blush=.55*beat; p.y=-.012*pulse(.02,.3,.64); break;
    case "giggle": {
      const laugh=pulse(.08,.19,.32)+.68*pulse(.29,.38,.52)+.38*pulse(.5,.59,.76);
      p.smile=hold(0,.12,.79,1);
      p.happy=hold(.09,.17,.55,.68);
      p.laugh=hold(.11,.17,.29,.36)+.9*hold(.37,.42,.55,.63);
      p.y=.016*laugh-.008*beat; p.tilt=.058*beat+.02*laugh;
      p.blush=.7*hold(.1,.28,.7,1); p.spark=.48*beat; break;
    }
    case "curious":
      p.eyes=-.74*hold(.03,.13,.52,.7); p.tilt=.115*hold(.09,.38,.64,1);
      p.zoom=.04*beat; p.oh=.23*beat; p.blink=pulse(.65,.7,.77); break;
    case "blush":
      p.blush=hold(.03,.29,.68,1); p.eyes=.89*hold(0,.11,.67,.83);
      p.smile=hold(.19,.32,.75,.99);
      p.y=.03*beat; p.tilt=-.075*beat; p.blink=hold(.22,.31,.42,.52); break;
    case "adore":
      p.smile=hold(.01,.12,.82,1); p.happy=hold(.12,.2,.53,.66);
      p.heart=hold(.08,.24,.66,.97);
      p.zoom=.046*beat; p.blush=beat; p.tilt=-.055*beat; break;
    case "surprise":
      p.oh=.88*hold(.05,.14,.42,.76); p.alert=hold(.05,.16,.47,.72);
      p.y=.013*pulse(0,.05,.12)-.035*pulse(.06,.17,.5)+.009*pulse(.36,.53,.78);
      p.blink=pulse(.57,.65,.74); break;
    case "nod":
      p.y=.038*pulse(0,.22,.45)+.026*pulse(.4,.59,.92);
      p.blink=pulse(.08,.21,.36); p.zoom=.012*beat; break;
    case "shake":
      p.x=.039*Math.sin(t*Math.PI*4)*beat; p.tilt=-p.x*1.5;
      p.eyes=-p.x*19; p.blink=hold(.15,.23,.54,.63); break;
    case "glance":
      p.eyes=.91*hold(0,.09,.3,.42)-.78*hold(.39,.49,.75,.87);
      p.x=.02*(hold(.05,.21,.32,.51)-hold(.47,.6,.72,.98));
      p.tilt=-p.x*1.8; p.blink=pulse(.33,.375,.43); break;
    case "sigh":
      p.zoom=.03*pulse(0,.39,1); p.y=-.018*pulse(0,.36,.72)+.01*pulse(.5,.72,1);
      p.blink=hold(.3,.41,.66,.8); p.oh=.23*pulse(.39,.55,.83); break;
    case "yawn":
      p.y=-.02*beat; p.tilt=.075*beat; p.blink=hold(.1,.25,.65,.83);
      p.aa=.88*hold(.13,.38,.52,.77); p.oh=.28*pulse(.53,.69,.85); break;
    case "doze":
      p.blink=.75*pulse(.01,.11,.19)+hold(.18,.29,.77,.87)+pulse(.87,.91,.96);
      p.tilt=.117*hold(.12,.49,.75,.91); p.y=.047*hold(.17,.56,.74,.87);
      p.sleep=hold(.25,.36,.68,.82); break;
  }
  return p;
}

export function reactionPlayer(random=Math.random,localHour=()=>new Date().getHours()){
  let previousEmotion="neutral";
  let lastSeen=-Infinity, absentSince=null, armed=false;
  function disarm(){
    absentSince=null;
    armed=false;
    if(greeting?.arrival)greeting=null;
  }
  // Compare observation timestamps, never repeated polls of the same capture.
  function observe(value,seen,epoch,wall,now){
    if(!["absent","present"].includes(value)||!Number.isFinite(seen)||!Number.isFinite(epoch)||
      seen>epoch+2000||epoch-seen>90000||seen<lastSeen){
      disarm();
      return;
    }
    if(seen===lastSeen)return;
    if(seen-lastSeen>120000)disarm();
    lastSeen=seen;
    if(value==="absent"){
      absentSince??=seen;
      armed=seen-absentSince>=15000;
      return;
    }
    const arrived=armed;
    disarm();
    if(!arrived||greeting||warmth||(play&&manual)||wall-lastGreeting<20)return;
    play=null;
    idleSince=now;
    next=now+10+random()*8;
    greeting={since:now,wall,arrival:true};
  }
  let idleSince=0,warmUntil=0,playfulAfter=0,sleepyAfter=0;
  const recent=[];
  let warmth=null, hiddenAt=null, greeting=null, lastGreeting=-Infinity;
  let play=null, next=0, pose=initial(), previousActivity="idle", manual=false;
  function start(name,now,requested=true){
    if(!Object.hasOwn(cues,name))return false;
    warmth=greeting=null;
    manual=requested;
    if(requested){idleSince=now;disarm();}
    if(name==="wink"||name==="giggle")playfulAfter=now+40;
    if(name==="yawn"||name==="doze")sleepyAfter=now+(name==="doze"?120:60);
    play={name,since:now,duration:cues[name][1]};
    recent.push(name);
    if(recent.length>2)recent.shift();
    next=now+play.duration+11+random()*12;
    return true;
  }
  function stop(now){
    disarm();
    idleSince=now;warmUntil=0;
    warmth=greeting=hiddenAt=null;
    play=null;pose=initial();next=now+9+random()*9;
  }
  // The avatar clock may pause in a hidden tab. Measure absence separately.
  function visibility(hidden,wall,now){
    disarm();
    if(hidden){
      hiddenAt??=wall;
      warmth=greeting=null;
      return;
    }
    const away=hiddenAt!==null && wall-hiddenAt>=8;
    hiddenAt=null;
    if(!away)return;
    stop(now);
    if(wall-lastGreeting>=20)greeting={since:now,wall};
  }
  function pat(now,side){
    disarm();
    idleSince=now;warmUntil=now+30;
    const repeat=play?.name==="pet" && now-play.since<1.65;
    const age=repeat?Math.min(now-play.since,.32):0;
    play={name:"pet",since:now-age,duration:1.65,side};
    greeting=null;
    warmth={since:play.since,side:Number.isFinite(side)?Math.max(-1,Math.min(1,side)):0};
    manual=true;
    next=now+12+random()*10;
  }
  return {start,stop,pat,visibility,observe,get name(){return play?.name??null;},
    sample(a,auto,motion,dt,tracking=false){
      const now=a.time, activity=a.currentActivity;
      if(!next)stop(now);
      if(play && now-play.since>=play.duration)play=null;
      const quiet=a.quietMode||a.restingTogether||a.consolidationActive||document.hidden||!motion;
      const directed=a.pointerGaze?.until>now || !!a.gazeBase?.yaw ||
        (!!a.gazeBase?.pitch && a.gazeBase.pitch!==.05);
      const blocked=tracking||directed||!auto||quiet||activity!=="idle";
      if(directed||!auto||quiet||activity!=="idle")disarm();
      if(blocked||previousActivity!==activity)idleSince=now;
      if(quiet||!auto)warmUntil=0;
      else if(previousActivity==="speaking"&&activity==="idle"&&
        ["happy","excited","relaxed"].includes(String(a.currentEmotion).trim().toLowerCase())){
        warmUntil=now+30;
      }
      if(warmth||greeting){
        const friendly=["neutral","relaxed","happy","excited"].includes(
          String(a.currentEmotion??"neutral").trim().toLowerCase());
        if(!friendly||!auto||quiet||activity!=="idle")warmth=greeting=null;
        if(directed)greeting=null;
      }
      if(blocked)next=Math.max(next,now+3);
      if(!manual&&play&&play.name!=="surprise"&&(blocked||previousEmotion!==a.currentEmotion))play=null;
      if(!manual&&(!auto||quiet||activity==="speaking"||
        (previousActivity!==activity&&activity!=="idle")))play=null;
      if(previousActivity!==activity&&activity==="idle")next=Math.max(next,now+2);
      if(!play&&auto&&!quiet){
        if(activity!=="speaking"&&previousEmotion!=="surprised"&&a.currentEmotion==="surprised"&&!a.hasExpression?.("surprised")) start("surprise",now,false);
        else if(!blocked&&now>next){
          const choice=chooseIdle(a.currentEmotion,recent,random,{
            hour:localHour(),idle:now-idleSince,warm:now<warmUntil,
            playful:now>=playfulAfter,sleepy:now>=sleepyAfter
          });
          if(choice)start(choice,now,false);
          else next=now+7+random()*8;
        }
      }
      previousActivity=activity;
      previousEmotion=a.currentEmotion;
      const target=play?.name==="pet"
        ? {...initial(),...patPose(now-play.since,play.side)}
        : play?keyframe(play.name,(now-play.since)/play.duration):initial();
      if(warmth){
        // Overlap the pat's release so the smile never has to restart.
        const t=now-warmth.since;
        const w=ease((t-.65)/.48)*(1-ease((t-1.65)/3.2))**1.6;
        target.smile=Math.max(target.smile,.26*w);
        target.blush=Math.max(target.blush,.14*w);
        if(Math.abs(target.tilt)<.012*w*Math.abs(warmth.side))target.tilt=.012*w*warmth.side;
        if(t>=4.85)warmth=null;
      }
      if(greeting){
        const t=now-greeting.since;
        if(t>=1.2)greeting=null;
        else if(t>.15){
          lastGreeting=greeting.wall;
          const w=Math.sin(Math.PI*(t-.15)/1.05)**2;
          target.eyes=greeting.arrival?0:-.18*w*w;
          target.tilt=.02*w; target.y=greeting.arrival?-.009*w:.008*w;
          target.smile=(greeting.arrival ? .45 : .35)*w; target.blush=.12*w;
        }
      }
      const k=1-Math.exp(-Math.min(.1,dt)*28);
      for(const key in pose) pose[key]+=(target[key]-pose[key])*k;
      return pose;
    }};
}

// Draw accents relative to the eye line so the same cues work in both layouts.
export function accents(ctx,plate,p,time,amount){
  const eyes=plate.variants.blink;
  if(!eyes||!amount)return;
  const size=eyes.tile.width;
  if(size<12||size>plate.base.width*.72)return;
  ctx.save();
  ctx.translate(eyes.l+size/2,eyes.t+eyes.tile.height*.53);
  ctx.scale(size,size);
  function ink(alpha,color){
    ctx.globalAlpha=Math.min(1,amount*alpha);ctx.fillStyle=color;ctx.strokeStyle=color;
  }
  for(const side of [-1,1]){
    if(p.blush>.02){
      ctx.save();ctx.translate(side*.39,.154);ctx.scale(1,.48);
      const glow=ctx.createRadialGradient(0,0,0,0,0,.184);
      glow.addColorStop(0,"#ff527ca8");glow.addColorStop(1,"#ff537000");
      ink(p.blush,glow);ctx.fillRect(-.2,-.2,.4,.4);ctx.restore();
    }
    if(p.spark>.02){
      for(let i=0;i<2;i++){
        ctx.save();ctx.translate(side*(.88+.15*i),-.19+.23*i);
        const r=(.089-.033*i)*(.8+.2*Math.sin(time*10+i*3));
        ctx.scale(r,r);ink(p.spark,"#fff4b6");
        ctx.beginPath();ctx.moveTo(0,-1.4);
        for(let j=0;j<4;j++){ctx.quadraticCurveTo(0,0,1.4,0);ctx.rotate(Math.PI/2);}
        ctx.fill();ctx.restore();
      }
    }
    if(p.heart>.02){
      for(let i=0;i<2;i++){
        const t=(time*.63+i*.5+(side>0 ? .23 : 0))%1;
        ctx.save();ctx.translate(side*(.88+.1*Math.sin(5*t)),.28-1.18*t);
        ctx.rotate(side*.25);ctx.scale(.104,.104);ink(p.heart*Math.sin(Math.PI*t),"#ff8aa1");
        ctx.beginPath();ctx.moveTo(0,1);ctx.bezierCurveTo(-2,-.45,-.56,-1.36,0,-.58);
        ctx.bezierCurveTo(.56,-1.36,2,-.45,0,1);ctx.fill();ctx.restore();
      }
    }
  }
  if(p.sleep>.02){
    for(let i=0;i<3;i++){
      const t=(time*.46+i/3)%1;
      ink(p.sleep*Math.sin(Math.PI*t),"#c8f9ff");
      ctx.font="bold "+(.12+.1*t)+"px system-ui";
      ctx.fillText("z",.82+.15*t,-.05-.8*t);
    }
  }
  if(p.alert>.02){
    ctx.lineCap="round";ctx.lineWidth=.035;ink(p.alert,"#ffe198");
    for(let i=0;i<3;i++){
      ctx.beginPath();ctx.moveTo(.8+i*.055,-.4+i*.1);
      ctx.lineTo(.91+i*.09,-.56+i*.15);ctx.stroke();
    }
  }
  ctx.restore();
}
