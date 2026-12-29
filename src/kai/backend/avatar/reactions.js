import {period,planRoutine} from "./day-routines.js";
import {activities,activityDuration} from "./room-activities.js";
import {chooseIdle,softSmile} from "./idle-reactions.js";
import {patPose} from "./pat-pose.js";
// Local performance cues only. The feed remains the authority on Kai's mood.
export const cues = {
  wink: ["Wink", 1.45], giggle: ["Giggle", 2.15], curious: ["Curious", 2.6],
  blush: ["Shy blush", 2.8], adore: ["Hearts", 2.5], surprise: ["Surprise", 1.65],
  nod: ["Double nod", 1.55], shake: ["Shake head", 1.65], glance: ["Look around", 3.6],
  sigh: ["Deep breath", 3.8], yawn: ["Yawn", 3.5], doze: ["Doze off", 5.2],
  softSmile: ["Soft smile", 2.75],
  hello: ["Wave hello", 2.65], grateful: ["Hand to heart", 2.45],
  leftWave: ["Left-hand wave", 2.55], welcome: ["Two-hand hello", 2.8],
  heartfelt: ["Both hands to heart", 2.95],
  stretch: ["Slow stretch", 3.95], hairTuck: ["Tuck hair", 2.95],
  sleepyRub: ["Sleepy eye rub", 3.35],
  ...activities,
};
const ease = x => (1-Math.cos(Math.PI*Math.max(0,Math.min(1,x))))/2;
const initial = () => ({stretch:0,tuck:0,brush:0,rub:0,circle:0,
  hand:0,waveArc:0,shy:0,leftHand:0,leftArc:0,stack:0,
  x:0,y:0,tilt:0,zoom:0,eyes:0,blink:0,blinkLeft:0,
  happy:0,smile:0,laugh:0,aa:0,oh:0,blush:0,spark:0,heart:0,sleep:0,alert:0});

function keyframe(name,t) {
  const p=initial();
  const hold=(a,b,c,d)=>ease((t-a)/(b-a))*(1-ease((t-c)/(d-c)));
  const pulse=(a,b,c)=>hold(a,b,b,c);
  const beat=hold(0,.24,.61,1);
  switch(name){
    case "stretch":
      p.stretch=hold(.04,.35,.57,.94);
      p.hand=hold(.085,.32,.58,.91);p.leftHand=hold(.108,.35,.61,.935);
      p.tilt=.029*pulse(.12,.45,.7)-.015*pulse(.68,.81,.98);
      p.y=.009*pulse(0,.1,.23)-.023*p.stretch+.006*pulse(.78,.88,1);
      p.blink=.56*hold(.14,.26,.61,.77)+.44*hold(.29,.39,.48,.58);
      p.smile=.42*beat;p.oh=.18*pulse(.51,.71,.87);break;
    case "hairTuck":
      p.tuck=hold(.01,.21,.67,.93);p.leftHand=-hold(.04,.266,.62,.92);
      p.brush=hold(.29,.57,.69,.93);
      p.tilt=-.048*pulse(.07,.42,.84);p.eyes=.32*pulse(0,.18,.46);
      p.blink=pulse(.4,.465,.57);p.smile=.36*pulse(.33,.68,.96);break;
    case "sleepyRub":
      p.rub=hold(.025,.19,.65,.92);p.hand=-hold(.065,.272,.607,.845);
      p.circle=hold(.275,.32,.565,.61)*Math.sin((t-.275)*12*Math.PI);
      p.blink=hold(.055,.178,.76,.91);p.tilt=-.039*beat;
      p.y=.015*beat;p.oh=.14*pulse(.5,.68,.84);break;
    case "leftWave":
      p.leftHand=hold(.03,.24,.715,.955);
      p.leftArc=hold(.19,.29,.62,.76)*Math.sin((t-.205)*Math.PI*9.4)*(1-.52*t);
      p.smile=.78*beat;p.tilt=-.032*beat;p.blink=pulse(.72,.775,.83);
      p.y=-.008*pulse(.015,.21,.5);break;
    case "welcome":
      p.hand=hold(.015,.21,.72,.925);
      p.leftHand=hold(.048,.255,.75,.97);
      p.waveArc=.83*hold(.17,.29,.57,.74)*Math.sin((t-.205)*Math.PI*8);
      p.leftArc=.66*hold(.22,.34,.6,.78)*Math.sin((t-.255)*Math.PI*7.7);
      p.tilt=.023*pulse(.05,.35,.84);p.y=-.012*pulse(.045,.25,.55);
      p.smile=.93*beat;p.blush=.28*beat;p.blink=pulse(.75,.8,.85);break;
    case "heartfelt":
      p.hand=-hold(.01,.215,.735,.965);
      p.leftHand=-hold(.046,.26,.68,.892);p.stack=-p.hand;
      p.smile=.75*beat;p.blush=.46*beat;p.tilt=-.032*beat;
      p.y=.017*pulse(.2,.435,.79);p.blink=hold(.27,.35,.48,.58);break;
    case "hello":
      p.hand=hold(.025,.235,.73,.955);
      p.waveArc=hold(.19,.28,.64,.765)*Math.sin((t-.2)*Math.PI*9)*(1-.5*t);
      p.smile=.82*beat;p.tilt=.037*beat;p.y=-.009*pulse(.01,.2,.48);
      p.blink=pulse(.72,.765,.82);break;
    case "grateful":
      p.hand=-hold(.03,.245,.68,.95);
      p.smile=.74*beat;p.blush=.42*beat;p.tilt=-.032*beat;
      p.y=.019*pulse(.2,.41,.71);p.blink=hold(.25,.33,.44,.54);break;
    case "softSmile":
      Object.assign(p,softSmile(t)); break;
    case "wink":
      p.tilt=-.089*beat; p.blinkLeft=hold(.14,.20,.37,.48);
      p.smile=hold(.01,.14,.61,.92);
      p.spark=hold(.18,.3,.53,.91); p.blush=.55*beat; p.y=-.012*pulse(.02,.3,.64); break;
    case "giggle": {
      p.shy=hold(0,.26,.59,.92);p.hand=-p.shy;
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
      p.hand=-hold(.05,.27,.69,.95);
      p.leftHand=-hold(.09,.31,.635,.875);p.stack=-p.hand;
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

function welcomeFrame(name,t,band){
  const f=keyframe(name,t);
  const lift=Math.sin(Math.PI*t)**2;
  if(band==="morning"){
    f.y-=.007*Math.sin(Math.PI*Math.min(1,t*1.8))**2;
    f.tilt+=.012*lift;
  }else if(band==="afternoon"){
    f.y+=.008*Math.sin(Math.PI*Math.min(1,t*1.5))**2;
  }else if(band==="evening"){
    f.waveArc*=.72;f.tilt-=.012*lift;
    f.blush=Math.max(f.blush,.24*lift);
  }else if(band==="night"){
    f.smile*=.6;f.tilt*=.55;f.y=.009*lift;
    f.blink=.44*ease((t-.16)/.23)*ease((.78-t)/.29);
  }
  return f;
}
function welcome(name,now,band){
  const rate={morning:.93,afternoon:1,evening:1.1,night:1.22}[band]??1;
  return {name,since:now,band,duration:cues[name][1]*rate};
}
export function reactionPlayer(random=Math.random,localHour=()=>new Date().getHours()){
  let trial=null;
  let welcomeUntil=null;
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
  const daily={stretch:150,hairTuck:75,sleepyRub:135,
    ...Object.fromEntries(Object.entries(activities).map(([name,v])=>[name,v[2]]))};
  const ready={stretch:0,hairTuck:0,sleepyRub:0};
  let dailyAfter=0;
  let follow=null,routineAfter=0,lastOpening=null,companyUntil=0;
  // One interrupted activity, held only for the current visible conversation.
  let bookmark=null;
  let warmth=null, hiddenAt=null, greeting=null, lastGreeting=-Infinity;
  let play=null, next=0, pose=initial(), previousActivity="idle", manual=false;
  function start(name,now,requested=true,picker=false){
    if(!Object.hasOwn(cues,name))return false;
    trial=null;
    bookmark=null;
    warmth=greeting=null;
    manual=requested;
    if(requested){idleSince=now;disarm();follow=null;companyUntil=0;}
    if(Object.hasOwn(daily,name)){
      ready[name]=now+daily[name];dailyAfter=now+40;
      if(name==="sleepyRub")sleepyAfter=now+105;
    }
    if(name==="wink"||name==="giggle")playfulAfter=now+40;
    if(name==="yawn"||name==="doze")sleepyAfter=now+(name==="doze"?120:60);
    play={name,since:now,duration:cues[name][1],picker};
    recent.push(name);
    if(recent.length>2)recent.shift();
    next=now+play.duration+11+random()*12;
    return true;
  }
  function stop(now){
    trial=null;
    bookmark=null;
    follow=null;companyUntil=0;
    disarm();
    idleSince=now;warmUntil=0;
    warmth=greeting=hiddenAt=null;
    play=null;pose=initial();next=now+9+random()*9;
  }
  // The avatar clock may pause in a hidden tab. Measure absence separately.
  function visibility(hidden,wall,now,memory){
    disarm();
    if(!Number.isFinite(wall)){hiddenAt=null;return;}
    if(hidden){
      memory?.dismiss();
      welcomeUntil=null;
      trial=null;
      bookmark=null;
      follow=null;companyUntil=0;
      hiddenAt??=wall;
      warmth=greeting=null;
      return;
    }
    const away=hiddenAt===null?0:wall-hiddenAt;
    hiddenAt=null;
    if(away<8)return;
    stop(now);
    if(wall-lastGreeting<20)return;
    // A resume replaces the short tab wave. No history of tab switches is saved.
    if(away>=1200&&memory?.resume()){
      welcomeUntil=wall+6;
      return;
    }
    greeting={since:now,wall};
  }
  function pat(now,side){
    trial=null;
    bookmark=null;
    follow=null;companyUntil=now+130;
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
  return {start,stop,pat,visibility,observe,
    playPicker(name,now){return start(name,now,true,true);},
    get name(){return trial?.name??play?.name??null;},
    get requested(){return !!play?.picker;},
    get previewing(){return !!trial;},
    endPreview(){trial=null;},
    preview(name,now,hour,pointer){
      if(play||bookmark||follow||greeting||warmth||!period(hour)||
        !["softSmile","hello","heartfelt","grateful","leftWave","welcome"].includes(name))return false;
      trial=welcome(name,now,period(hour));
      trial.pointer=pointer;
      return true;
    },
    get continuation(){return play?.continuation;},
    age(now){const active=trial??play;return active?Math.max(0,now-active.since):0;},
    idleSeconds(now){return Math.max(0,now-idleSince);},
    sample(a,auto,motion,dt,tracking=false,playback=false,room=null){
      const now=a.time, activity=playback?"speaking":a.currentActivity;
      if(!next&&!play)stop(now);
      if(play && now-play.since>=play.duration)play=null;
      // A deliberate Play can demonstrate a gesture without enabling automatic activity.
      const explicit=!!play?.picker;
      const quiet=document.hidden||!motion||(!explicit&&(a.quietMode||a.restingTogether||a.consolidationActive));
      const directed=a.pointerGaze?.until>now || !!a.gazeBase?.yaw ||
        (!!a.gazeBase?.pitch && a.gazeBase.pitch!==.05);
      const blocked=tracking||directed||!auto||quiet||activity!=="idle";
      const memory=room?.memory;
      const wall=Number.isFinite(room?.wall)?room.wall:now;
      if(memory?.pending){
        welcomeUntil??=wall+6;
        if(wall>=welcomeUntil||wall<lastGreeting+20||wall<welcomeUntil-6.001||
          room.preview||directed)memory.dismiss();
      }else welcomeUntil=null;
      if(trial){
        const t=(now-trial.since)/trial.duration;
        const existingPointer=trial.pointer&&trial.pointer===a.pointerGaze&&a.pointerGaze.until>now;
        if(!tracking&&auto&&!quiet&&activity==="idle"&&(!directed||existingPointer)&&
          !room?.preview&&!greeting&&t>=0&&t<1&&dt>=0&&dt<=.25&&
          ["neutral","happy","relaxed","excited"].includes(a.currentEmotion)){
          return welcomeFrame(trial.name,t,trial.band);
        }
        trial=null;
      }
      if(memory?.pending&&(quiet||!auto||activity!=="idle"||greeting||play||tracking||
        !["neutral","happy","relaxed","excited"].includes(a.currentEmotion)))memory.dismiss();
      const gap=!Number.isFinite(dt)||dt<0||dt>.25;
      const talking=activity==="listening"||activity==="thinking"||activity==="speaking";
      const interrupted=play&&!manual&&!play.continuation&&talking&&previousActivity==="idle";
      if(interrupted){
        const age=now-play.since;
        const {name,duration}=play;
        if(age>=.4&&age<duration-1.25&&(name==="book"||name==="windowLook"||(name==="tea"&&age<1.13))){
          bookmark={name,secondPage:name==="book"&&age>=4.64,expires:now+55,returnAt:null};
        }
      }
      if(bookmark){
        const present=bookmark.name==="windowLook"?room?.window:room?.props;
        if(!present||room.preview||quiet||gap||tracking||directed||!auto||greeting||now>=bookmark.expires||
          !["neutral","happy","relaxed","excited"].includes(a.currentEmotion)||
          (!talking&&activity!=="idle")||(talking&&bookmark.returnAt!==null&&now-bookmark.idleAt>.35)){
          bookmark=null;
        }else if(talking)bookmark.returnAt=null;
        else if(bookmark.returnAt===null){
          bookmark.idleAt=now;
          bookmark.returnAt=now+4.5+random()*2.5;
          next=Math.max(next,bookmark.returnAt+3);
        }
      }
      if(blocked||gap||greeting||previousEmotion!==a.currentEmotion){
        if(follow)next=Math.max(next,now+9);
        follow=null;
      }
      if(gap&&!manual)play=null;
      if(quiet||!auto||gap||activity!=="idle")companyUntil=0;
      if(gap){idleSince=now;next=Math.max(next,now+4);}
      if(play&&Object.hasOwn(daily,play.name)&&(gap||quiet||(!explicit&&activity!=="idle")))play=null;
      if(directed||!auto||quiet||activity!=="idle")disarm();
      if(blocked||previousActivity!==activity)idleSince=now;
      if(quiet||!auto)warmUntil=0;
      else if(previousActivity==="speaking"&&activity==="idle"&&
        ["happy","excited","relaxed"].includes(String(a.currentEmotion).trim().toLowerCase())){
        warmUntil=now+30;
        companyUntil=now+130;
        memory?.learn("chat");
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
        if(bookmark&&!blocked&&bookmark.returnAt!==null&&now>=bookmark.returnAt){
          const resume=bookmark;
          start(resume.name,now,false);
          play.continuation=resume.secondPage?"second":"return";
          play.duration=activityDuration(play.name,play.continuation);
        }
        if(memory?.pending&&!blocked&&!gap&&now-idleSince>=1.2){
          const hour=localHour(),name=memory.greeting(hour);
          if(name){
            lastGreeting=wall;
            start(name,now,false);
            play=welcome(name,now,period(hour));
          }
        }
        if(activity!=="speaking"&&previousEmotion!=="surprised"&&a.currentEmotion==="surprised"&&!a.hasExpression?.("surprised")) start("surprise",now,false);
        else if(!play&&!blocked&&now>next&&!greeting){
          const hour=localHour(),band=period(hour),idle=now-idleSince;
          const calm=["neutral","happy","relaxed"].includes(String(a.currentEmotion??"neutral").trim().toLowerCase());
          const available=n=>now>=(ready[n]??0)&&
            (!["doze","yawn","sleepyRub"].includes(n)||now>=sleepyAfter)&&
            (n==="windowLook"?room?.window:!Object.hasOwn(activities,n)||room?.props);
          let choice;
          if(follow&&room&&calm&&band===follow.band&&now<follow.expires&&available(follow.name))
            choice=follow.name;
          follow=null;
          if(!choice&&room&&calm&&now>=routineAfter&&now>=dailyAfter){
            const pair=planRoutine(band,idle,now<companyUntil,recent,lastOpening,available,random,memory?.favorite(band));
            if(pair){
              choice=lastOpening=pair[0];
              follow={name:pair[1],band,expires:now+20,from:now+cues[choice][1],warm:now<companyUntil};
              routineAfter=now+210+random()*120;
              companyUntil=0;
            }
          }
          choice??=chooseIdle(a.currentEmotion,recent,random,{
            room:room&&now>=dailyAfter?{...room,ready,now}:null,
            tuck:now>=dailyAfter&&now>=ready.hairTuck,
            stretch:now>=dailyAfter&&now>=ready.stretch,
            rub:now>=dailyAfter&&now>=ready.sleepyRub,
            hour,idle,warm:now<warmUntil,
            playful:now>=playfulAfter,sleepy:now>=sleepyAfter
          });
          if(choice){
            start(choice,now,false);
            // Only the paired beat can use the shorter pause.
            if(follow)next=now+play.duration+(band==="night"?3:1.5)+random()*2.5;
          }
          else next=now+7+random()*8;
        }
      }
      previousActivity=activity;
      previousEmotion=a.currentEmotion;
      const target=play?.name==="pet"
        ? {...initial(),...patPose(now-play.since,play.side)}
        : play?.band?welcomeFrame(play.name,(now-play.since)/play.duration,play.band)
        : play?keyframe(play.name,(now-play.since)/play.duration):initial();
      if(bookmark&&bookmark.returnAt!==null&&!play){
        const t=now-bookmark.idleAt;
        const release=ease((t-.6)/.9)*ease((3.3-t)/1.8);
        target.y=-.004*release;
        target.tilt=.012*release;
        target.smile=(a.currentEmotion==="neutral"?.08:.21)*release;
      }
      if(follow&&!play&&now>follow.from&&now<next){
        // A single easy breath bridges the two actions. Keep the lids free to blink.
        const u=(now-follow.from)/(next-follow.from),w=Math.sin(Math.PI*u)**2;
        target.y=-.004*w;
        target.tilt=(follow.band==="night"?.013:-.008)*w;
        if(follow.warm)target.smile=.18*w;
        if(follow.band==="night")target.blink=.14*w;
      }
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
          if(!greeting.arrival){
            const u=(t-.15)/1.05;
            target.hand=ease(u/.39)*ease((1-u)/.38);
            target.waveArc=.55*w*Math.sin(u*3*Math.PI);
          }
        }
      }
      if(pose.rub>.35&&!quiet&&!gap)target.blink=Math.max(target.blink,Math.min(1,pose.rub*1.4));
      if(quiet||gap){
        for(const key of ["rub","circle","tuck","brush","stretch"])pose[key]=target[key]=0;
        pose.hand=pose.waveArc=pose.shy=target.hand=target.waveArc=target.shy=0;
        pose.leftHand=pose.leftArc=pose.stack=target.leftHand=target.leftArc=target.stack=0;
      }
      const wave=["hello","leftWave","welcome"].includes(play?.name);
      if(!explicit&&((activity==="speaking"&&play?.name==="giggle")||
        (["sad","angry"].includes(a.currentEmotion)&&wave))){
        target.hand=target.waveArc=target.shy=0;
        if(wave)target.smile=target.leftHand=target.leftArc=0;
      }
      const k=1-Math.exp(-Math.min(.1,Number.isFinite(dt)?Math.max(dt,0):0)*28);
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
