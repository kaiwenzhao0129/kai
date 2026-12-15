// A single envelope per cached portrait. Lip sync remains owned by the avatar.
export function conversationMotion() {
  let listen=0, emphasis=0, focus=0, phase=0;
  return (a,elapsed)=>{
    const dt=Number.isFinite(elapsed)?Math.min(.1,Math.max(0,elapsed)):0;
    const ease=(from,to,rate)=>from+(to-from)*(-Math.expm1(-rate*dt));
    const quiet=a.quietMode||a.consolidationActive;
    const attentive=!quiet&&a.currentActivity==="listening";
    const speaking=!quiet&&a.currentActivity==="speaking";
    const voice=speaking?Math.min(1,Math.max(0,...Object.values(a.visemeCurrent))):0;
    listen=ease(listen,attentive?1:0,attentive?6:4);
    focus=ease(focus,attentive?1:0,attentive?13:5);
    emphasis=ease(emphasis,voice,voice>emphasis?10:4);
    phase+=dt*(1.53+.17*Math.sin(.39*a.time)+.2*emphasis);
    const breath=Math.sin(phase+.12*Math.sin(phase))*(1-.42*listen-.3*emphasis);
    return {listen,emphasis,focus,breath};
  };
}

export function followThrough(){
  let yaw=0,pitch=0,hold=0,tx=0,ty=0,angle=0,speed=0,previous;
  return (a,elapsed,focus,tilt,x,motion)=>{
    const dt=Number.isFinite(elapsed)?Math.max(0,Math.min(.1,elapsed)):0;
    const live=a.pointerGaze?.until>a.time;
    const direct=live||a.gazeBase.yaw||a.gazeBase.pitch;
    const quiet=a.quietMode||a.consolidationActive||!motion;
    const gain=quiet?0:direct?1:1-.82*focus;
    const gx=a.gazeCurrent.yaw*gain,gy=a.gazeCurrent.pitch*gain;
    hold-=dt;
    if(direct||quiet||a.currentActivity!=="idle"||hold<=0||Math.hypot(gx-tx,gy-ty)>.055){
      tx=gx;ty=gy;hold=.8+.65*Math.random();
    }
    const ease=-Math.expm1(-24*dt);
    yaw+=(tx-yaw)*ease;pitch+=(ty-pitch)*ease;
    // A sideways impulse trails the head. Gravity pulls the tips toward vertical.
    const driver=tilt-2*x;
    if(quiet||elapsed>.25||previous===undefined){angle=speed=0;previous=driver;}
    if(dt>0&&!quiet){
      speed+=Math.max(-.7,Math.min(.7,(driver-previous)*7));
      const steps=Math.ceil(dt*120),step=dt/steps;
      for(let i=0;i<steps;i++){
        speed+=step*(98*(tilt*.36-angle)-12*speed);
        angle=Math.max(-.054,Math.min(.054,angle+step*speed));
      }
    }
    previous=driver;
    return {yaw,pitch,angle};
  };
}
