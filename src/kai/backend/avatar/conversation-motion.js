// A single envelope per cached portrait. Lip sync remains owned by the avatar.
const curve=t=>.5-.5*Math.cos(Math.PI*Math.min(1,Math.max(0,t)));
// Mouth playback and the activity feed can start and finish at different times.
// Read the existing vowel weights without changing lip sync or the feed.
export function phraseMotion(){
  let level=0,base=0,quiet=1,strong=0,voiced=0,cooldown=0;
  let armed=true,accentReady=true,age=1,sign=-1,amount=0,lean=0;
  function reset(){
    level=base=strong=voiced=cooldown=amount=lean=0;
    quiet=age=1;armed=accentReady=true;
  }
  function step(a,elapsed,enabled=true,interrupted=false){
    const dt=Number.isFinite(elapsed)?Math.max(0,Math.min(.1,elapsed)):0;
    const eligible=a.currentActivity==="speaking"||a.currentActivity==="idle";
    const muted=!enabled||!eligible||a.quietMode||a.restingTogether||a.consolidationActive;
    if(muted||elapsed>.25||!Number.isFinite(elapsed)){
      reset();
      return {lean:0,beat:0,tilt:0};
    }
    let voice=0;
    for(const v of Object.values(a.visemeCurrent||{})){
      if(Number.isFinite(v))voice=Math.max(voice,Math.min(1,v));
    }
    const speaking=voice>=.08;
    if(interrupted){
      // Consume the current phrase so releasing a pat never replays its onset.
      quiet=speaking?0:quiet+dt;
      if(speaking)armed=accentReady=false;
      else if(quiet>=.45)armed=accentReady=true;
      voiced=strong=0;
      cooldown=Math.max(0,cooldown-dt);
      level=base=voice;
      amount*=Math.exp(-28*dt);
      lean*=Math.exp(-28*dt);
      age+=dt;
      const beat=age<.46?amount*Math.sin(Math.PI*age/.46)**2:0;
      return {lean,beat,tilt:sign*.015*beat};
    }
    quiet=speaking?0:quiet+dt;
    voiced=speaking?voiced+dt:0;
    strong=voice>=.45?strong+dt:0;
    cooldown=Math.max(0,cooldown-dt);
    age+=dt;
    const approach=(v,to,tau)=>v+(to-v)*-Math.expm1(-dt/tau);
    // Hold through consonants. A longer breath allows a new onset.
    if(speaking||quiet>.22)level=approach(level,voice,voice>level ? .22 : .45);
    if(speaking)base=approach(base,voice,2);
    if(quiet>=.45){
      armed=accentReady=true;
      base=approach(base,0,.6);
    }
    const onset=armed&&voiced>=.12&&level>=.18;
    const stress=accentReady&&strong>=.12&&level-base>=.14;
    if(onset||stress){
      armed=false;
      if(stress||voice>=.45)accentReady=false;
      if(!cooldown){
        amount=stress?1:.67;
        sign=-sign;age=0;cooldown=1.1;
      }
    }
    lean=approach(lean,quiet>=.45?0:Math.min(1,level*1.6),quiet>=.45 ? .30 : .19);
    if(lean<.0001&&quiet>=.45)lean=0;
    const beat=age<.46?amount*Math.sin(Math.PI*age/.46)**2:0;
    return {lean,beat,tilt:sign*.015*beat};
  }
  return {step,reset};
}

export function conversationMotion(random=Math.random) {
  let listen=0, emphasis=0, focus=0, phase=0, cycle=4.8, depth=1;
  let rest=0, from=0, to=0, age=0, duration=1.6, pause=.65, weight=0;
  return (a,elapsed,ambient=true)=>{
    const dt=Number.isFinite(elapsed)?Math.min(.1,Math.max(0,elapsed)):0;
    const ease=(from,to,rate)=>from+(to-from)*(-Math.expm1(-rate*dt));
    const quiet=a.quietMode||a.consolidationActive;
    const attentive=!quiet&&a.currentActivity==="listening";
    const speaking=!quiet&&a.currentActivity==="speaking";
    const voice=speaking?Math.min(1,Math.max(0,...Object.values(a.visemeCurrent))):0;
    listen=ease(listen,attentive?1:0,attentive?6:4);
    focus=ease(focus,attentive?1:0,attentive?13:5);
    emphasis=ease(emphasis,voice,voice>emphasis?10:4);
    // Vary timing only between breaths so there are no phase jumps.
    phase+=dt/cycle;
    if(phase>=1){
      phase-=1;
      cycle=4.2+random()*1.1;
      depth=.8+random()*.2;
    }
    const t=phase*4.8;
    const lift=t<1.5?curve(t/1.5):1-curve((t-1.5)/2.4);
    const breath=lift*depth*(1-.4*listen-.45*emphasis)*(quiet ? .55 : 1);
    // Shift weight, then stay still for a while. No repeating pendulum.
    const resting=ambient&&!quiet&&a.currentActivity==="idle"&&!a.restingTogether;
    weight=ease(weight,resting?1:0,resting?2:6);
    if(resting){
      age+=dt;
      if(age>=duration+pause){
        age-=duration+pause;
        from=to;
        to=(from>0?-1:1)*(.32+.68*random());
        duration=1.35+random()*1.5;
        pause=.65+random()*2.5;
      }
      rest=from+(to-from)*curve(age/duration);
    }
    return {listen,emphasis,focus,breath,shift:rest*weight};
  };
}

export function followThrough(){
  let yaw=0,pitch=0,hold=0,tx=0,ty=0,angle=0,speed=0,previous;
  let leadX=0,leadY=0,headX=0,headY=0;
  let tracking=false;
  return (a,elapsed,focus,tilt,x,motion,authored=false,target=null)=>{
    const dt=Number.isFinite(elapsed)?Math.max(0,Math.min(.1,elapsed)):0;
    const live=a.pointerGaze?.until>a.time;
    const direct=live||a.gazeBase.yaw||(a.gazeBase.pitch&&a.gazeBase.pitch!==.05);
    const quiet=a.quietMode||a.consolidationActive||!motion;
    const gain=quiet?0:direct?1:1-.82*focus;
    const use=!!target&&!direct&&!quiet&&!authored;
    const releasing=tracking&&!use&&!direct&&!authored&&!quiet;
    if(use)tracking=true;
    const gx=use ? .145*target.x : a.gazeCurrent.yaw*gain;
    const gy=use?-.092*target.y:a.gazeCurrent.pitch*gain;
    hold-=dt;
    if(tracking||direct||quiet||a.currentActivity!=="idle"||hold<=0||Math.hypot(gx-tx,gy-ty)>.055){
      tx=gx;ty=gy;hold=.8+.65*Math.random();
    }
    const ease=-Math.expm1(-(releasing?6:24)*dt);
    yaw+=(tx-yaw)*ease;pitch+=(ty-pitch)*ease;
    if(!use&&(!releasing||Math.hypot(tx-yaw,ty-pitch)<.01))tracking=false;
    if(quiet)yaw=pitch=0;
    // Eyes settle first. A short filter ignores tiny saccades, then the head
    // catches up. Bound the follow even at the edges of a portrait display.
    const axis=v=>Math.sign(v)*Math.min(1,Math.max(0,Math.abs(v)-.035)/.19);
    if(quiet||elapsed>.25)leadX=leadY=headX=headY=0;
    else {
      const lag=-Math.expm1(-dt/.085), catchUp=-Math.expm1(-dt/.23);
      leadX+=((authored?0:axis(yaw))-leadX)*lag;
      leadY+=((authored?0:axis(pitch))-leadY)*lag;
      headX+=(leadX-headX)*catchUp;
      headY+=(leadY-headY)*catchUp;
    }
    const k=Math.min(1.1,motion)*(tracking&&a.currentActivity==="speaking" ? .6 : 1);
    const dx=.008*headX*k,dy=-.005*headY*k,roll=.021*headX*k;
    // A sideways impulse trails the head. Gravity pulls the tips toward vertical.
    const driver=tilt+roll-2*(x+dx);
    if(quiet||elapsed>.25||previous===undefined){angle=speed=0;previous=driver;}
    if(dt>0&&!quiet){
      speed+=Math.max(-.7,Math.min(.7,(driver-previous)*7));
      const steps=Math.ceil(dt*120),step=dt/steps;
      for(let i=0;i<steps;i++){
        speed+=step*(98*((tilt+roll)*.36-angle)-12*speed);
        angle=Math.max(-.054,Math.min(.054,angle+step*speed));
      }
    }
    previous=driver;
    return {yaw,pitch,angle,dx,dy,roll};
  };
}
