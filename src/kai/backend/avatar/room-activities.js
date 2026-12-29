// Timings in seconds. Prop distances use thousandths of portrait height.
export const activities={
  tea:["Sip tea",4.75,165],book:["Read a book",9.2,240],
  phone:["Check phone",4.9,210],windowLook:["Look out the window",4.5,120]
};
const ease=x=>.5-.5*Math.cos(Math.PI*Math.min(1,Math.max(0,x)));
const mix=(a,b,k)=>a+(b-a)*k;

export function activityDuration(name,continuation){
  if(name==="windowLook"&&continuation)return 3.15;
  if(name==="book"&&continuation==="second")return 5.6;
  return activities[name][1];
}
export function choreography(name,t,side=-1,continuation){
  const shorter=name==="windowLook"&&continuation;
  const second=name==="book"&&continuation==="second";
  const duration=activityDuration(name,continuation),remaining=duration-t;
  const hold=(a,b,c,d)=>ease((t-a)/(b-a))*ease((d-t)/(d-c));
  const look=hold(.025,.32,duration-.68,duration-.24);
  const lean=hold(.16,.7,duration-.6,duration-.03);
  const lift=ease((t-.17)/.87)*ease((remaining-.17)/.89);
  const frame={name,t,lift,look,lean,yaw:0,pitch:-.073*look,tilt:0,blink:0,
    dip:.009*lean,shift:0,sip:0,turn:0,tap:0};
  if(name==="windowLook"){
    const direction=side<0?-1:1;
    const gaze=hold(.02,.21,duration-1.02,duration-.72);
    frame.yaw=direction*(shorter?.11:.145)*gaze;
    frame.pitch=.037*gaze;
    frame.tilt=direction*(shorter?.045:.072)*lean;
    frame.shift=direction*.022*lean;
    frame.dip=-.004*lean;
    frame.blink=shorter?hold(1.37,1.46,1.5,1.67):hold(2.23,2.32,2.36,2.53);
  }else if(name==="tea"){
    frame.sip=hold(1.13,1.88,2.6,3.42);
    frame.blink=hold(1.58,1.99,2.48,2.97);
    frame.pitch*=1-frame.sip;
    frame.dip+=.006*frame.sip;
  }else if(name==="book"){
    const line=Math.max(0,t-1)%1.52;
    frame.yaw=.066*look*(ease(line/1.32)*ease((1.52-line)/.2)*2-1);
    frame.turn=second?1:ease((t-4.32)/.72);
    frame.tilt=.016*lean*(1-2*frame.turn);
    frame.blink=second?hold(2.71,2.81,2.86,3.02):hold(4.31,4.41,4.46,4.62);
  }else{
    frame.tap=hold(1.75,1.99,2.08,2.39);
    frame.yaw=(.049-.025*frame.tap)*look;
    frame.pitch-=.016*frame.tap;
    frame.tilt=.026*lean;
    frame.blink=hold(2.76,2.85,2.89,3.03);
  }
  return frame;
}

// Retain the last grip through a short stow on speech, touch or replacement.
export function roomActivities(){
  let current=null,release=0;
  return (name,t,dt,enabled,continuation)=>{
    if(!enabled||!Number.isFinite(dt)||dt<0||dt>.25){
      current=null;release=0;return null;
    }
    if(current&&(current.name!==name||release)){
      release+=dt;
      const k=1-ease(release/.42);
      if(k>0){
        const frame={...current,blink:0};
        for(const key of ["lift","lean","yaw","pitch","dip","tilt","shift","sip"])frame[key]*=k;
        return frame;
      }
      current=null;release=0;
    }
    if(!Object.hasOwn(activities,name)||!Number.isFinite(t)||t<0)return null;
    current=choreography(name,t,-1,continuation);
    return current;
  };
}

// One coordinate system for the prop and both grips. The rim is the cup's
// pivot so the sip can tilt without moving its point of contact.
export function placement(f,mouth=380,breath=0){
  const {name,lift,sip,tap,turn}=f;
  if(name==="windowLook"||lift<=0)return null;
  const tea=name==="tea",book=name==="book";
  const x=tea?-34*(1-sip):book?0:74;
  const y=mix(1040,tea?mix(550,mouth,sip):book?493:511,lift)-breath*(1-sip)*lift;
  const angle=tea?.045-.21*sip:book?.018*Math.sin(turn*Math.PI):.085-.11*tap;
  function grip(dx,dy,hand){
    return {x:x+dx*Math.cos(angle)-dy*Math.sin(angle),
      y:y+dx*Math.sin(angle)+dy*Math.cos(angle),hand};
  }
  const page=Math.sin(Math.PI*turn);
  return {x,y,angle,alpha:ease(lift/.19),
    right:tea?grip(-112,95,-2.12):book?grip(-161,146,-2.33):null,
    left:book?grip(161-48*page,146-55*page,-2.33-.14*page):
      tea?null:grip(74-6*tap,139,-2.36-.09*tap)};
}

export function gripPose(arm,anchor,height,body,alpha){
  const sign=arm.sign,unit=height/1000;
  const ex=arm.x-.018*height,ey=arm.y-.015*height;
  const targetX=arm.base.width/2+sign*(anchor.x*unit+height*body.headX);
  const targetY=anchor.y*unit+height*body.headY;
  // Reach from the real resting wrist before the object clears the frame.
  const dx=mix(arm.wx??targetX,targetX,alpha)-ex;
  const dy=mix(arm.wy??targetY,targetY,alpha)-ey;
  return {ex,ey,angle:Math.atan2(-dx,dy),hand:mix(.1,anchor.hand,alpha),
    reach:Math.max(1,Math.hypot(dx,dy)),width:mix(.57,.89,alpha),scale:.91,alpha};
}
