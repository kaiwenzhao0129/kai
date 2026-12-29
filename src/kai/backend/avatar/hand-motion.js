const clip=x=>Math.max(0,Math.min(1,x));
const ease=x=>.5-.5*Math.cos(Math.PI*clip(x));
const mix=(a,b,k)=>a+(b-a)*k;

// Signed blend lets a new request pass through a relaxed wrist before
// changing from palm to back. A brief return also handles interrupted cues.
export function handMotion(){
  let lift=0,arc=0,wrist=0,shy=0,stack=0;
  let outside=false,curled=false;
  const daily={stretch:0,tuck:0,brush:0,rub:0,circle:0,
    chin:0,offer:0,care:0,fidget:0,fingerShift:0};
  return (cue,dt,enabled)=>{
    if(!enabled||!Number.isFinite(dt)||dt<0||dt>.25){
      lift=arc=wrist=shy=stack=0;
      outside=curled=false;
      for(const key in daily)daily[key]=0;
      return null;
    }
    const target=Number.isFinite(cue.hand)?Math.max(-1,Math.min(1,cue.hand)):0;
    const sway=Number.isFinite(cue.waveArc)?Math.max(-1,Math.min(1,cue.waveArc)):0;
    const step=Math.min(.1,dt);
    const approach=(from,to,tau)=>mix(from,to,-Math.expm1(-step/tau));
    const next=approach(lift,target,target===0?.095:.045);
    // Choose the elbow route at rest and keep it through the return.
    if(lift>=-.012){
      outside=target<0&&(cue.tuck>0||cue.rub>0||cue.chin>0);
      curled=target<0&&(cue.rub>0||cue.chin>0);
    }
    lift+=Math.max(-step*3.8,Math.min(step*3.8,next-lift));
    arc=approach(arc,sway,.035);
    wrist=approach(wrist,sway,.085);
    shy=approach(shy,Number.isFinite(cue.shy)?clip(cue.shy):0,.105);
    stack=approach(stack,Number.isFinite(cue.stack)?clip(cue.stack):0,.085);
    for(const key in daily){
      const v=Number.isFinite(cue[key])?cue[key]:0;
      daily[key]=approach(daily[key],key==="circle"?Math.max(-1,Math.min(1,v)):clip(v),.055);
    }
    if(Math.abs(lift)<.012)return null;
    return {wave:lift>0,lift:Math.abs(lift),arc,wrist,shy,stack,...daily,outside,curled};
  };
}

export function armPose(arm,gesture,h,breath){
  const {wave,lift,arc,wrist,shy,stack=0}=gesture;
  const {x,y,wx,wy,length}=arm;
  const {stretch=0,tuck=0,brush=0,rub=0,circle=0}=gesture;
  const high=wave?stretch:0,contact=wave?0:clip(tuck+rub);
  const ex=x-h*(.012+(wave?.024:.012)*lift);
  const ey=y-h*(.012+(.009+.048*high+.019*contact)*lift);
  const rest=Math.atan2(ex-wx,wy-ey);
  const narrow=clip((.78-arm.base.width/h)/.22);
  const layer=stack*(arm.sign===-1?1:-1);
  const side=arm.sign===-1?1:-1;
  const raised=mix(2.76+.135*arc+.115*narrow,2.84+.05*side,high);
  const fold=mix(-2.68-.13*shy-.08*layer,-2.94-.18*tuck-.16*brush+.024*circle,contact);
  const turn=gesture.outside?2*Math.PI:0;
  const {chin=0,offer=0,care=0,fidget=0,fingerShift=0}=gesture;
  const pose=(base,thinking,open,concern,resting)=>wave?mix(base,open,offer):
    mix(mix(mix(base,thinking,chin),concern,care),resting,fidget);
  const angle=mix(rest,pose(wave?raised:fold,-2.99,2.76+.08*side,-2.47,
    -2.04+side*.04*fingerShift)+turn,lift);
  const palm=mix(2.96+.29*wrist+.15*narrow,3.23+.07*side,high);
  const inward=mix(-2.13-.38*shy+.15*stack,-2.94-.06*tuck-.34*brush-.04*circle,contact);
  const hand=mix(.10,pose(wave?palm:inward,-2.94,2.61+.1*side,-1.95,
    -1.49+side*(.12+.09*fingerShift))+turn,ease((lift-.035)/.965));
  // Project the forward sweep onto the picture plane. The arm points
  // toward the viewer midway through the reach and looks much shorter.
  const sweep=Math.sin(Math.PI*lift);
  const extension=wave?.98+.115*high:mix(.64+.24*shy+.075*layer,.90+.117*tuck+.023*circle,contact);
  const distance=pose(extension,.79,.60+.045*side,.55,.32+side*(.06+.03*fingerShift));
  let reach=mix(Math.hypot(wx-ex,wy-ey),length*distance,lift)*
    (1-(wave?.62+.10*narrow:.73)*sweep*sweep);
  const scale=(1-.34*sweep*sweep)*(1-.12*offer-.18*fidget);
  if((wave||gesture.outside)&&arm.base.width<h){
    // Reserve room for the fingertips as the hand arcs out in portrait.
    const available=ex-h*(.042+.16*scale*Math.max(0,Math.sin(hand)));
    reach=Math.min(reach,Math.max(.065*h,available/Math.max(.01,Math.sin(angle))));
  }
  return {ex,ey,angle,hand,reach:reach+(wave?0:.4*breath*h*lift),
    width:.57+.43*ease(lift*2),scale};
}

export function drawArm(ctx,arm,gesture,h,breath,body,layer="all"){
  const {ex,ey,angle,hand,reach,width,scale}=gesture.anchor??armPose(arm,gesture,h,breath);
  const {radius:r,pivot:p,length}=arm;
  const tile=gesture.anchor?.alpha>.18&&arm.grip?arm.grip:gesture.wave?arm.palm:gesture.curled&&arm.sleepy?arm.sleepy:arm.back;
  // Start below the elbow crease so the upper arm never leaks into the tile.
  const top=p+Math.round(.035*h),end=p+length,join=.012*h;
  ctx.save();
  if(arm.sign===-1){ctx.translate(arm.base.width,0);ctx.scale(-1,1);}
  ctx.translate(ex-h*body.headX*(arm.sign??1),ey-h*body.headY);
  ctx.rotate(angle);
  ctx.save();
  // Round the elbow around the projected joint. The two wrist views have
  // opposite soft-tissue offsets at the cut, which taper out at the wrist.
  const cap=h*.027,offset=(gesture.wave?.009:-.009)*h;
  ctx.beginPath();
  ctx.arc(0,0,cap,Math.PI,2*Math.PI);
  ctx.lineTo(.035*h,.053*h);ctx.lineTo(r,reach+join);
  ctx.lineTo(-r,reach+join);ctx.lineTo(-.035*h,.053*h);
  ctx.closePath();
  ctx.clip();
  if(gesture.anchor){
    ctx.beginPath();
    ctx.arc(0,reach,.021*h,0,Math.PI);
    ctx.lineTo(-r,-cap);ctx.lineTo(r,-cap);ctx.closePath();ctx.clip();
  }
  ctx.transform(1,0,-offset/reach,1,offset,0);
  if(layer!=="hand")ctx.drawImage(tile,0,top,r*2,end-top+3,-r,-cap,r*2,reach+cap+join);
  if(layer!=="hand"&&arm.sleeve){
    const cloth=arm.sleeve,half=cloth.width/2;
    ctx.drawImage(cloth,-half,-cap,cloth.width,reach+cap);
  }
  ctx.restore();
  if(layer==="forearm"){ctx.restore();return;}
  ctx.translate(0,reach);
  ctx.save();
  ctx.rotate(hand-angle);
  ctx.scale(width,scale);
  if(gesture.anchor){
    ctx.beginPath();ctx.arc(0,0,.021*h,Math.PI,2*Math.PI);
    ctx.lineTo(r,.11*h);ctx.lineTo(r,.25*h);ctx.lineTo(-r,.25*h);
    ctx.lineTo(-r,.11*h);ctx.closePath();ctx.clip();
  }
  ctx.drawImage(tile,0,end-join,r*2,tile.height-end+join,-r,-join,r*2,tile.height-end+join);
  ctx.restore();
  if(arm.cuff){
    ctx.rotate(.25*(hand-angle));
    ctx.drawImage(arm.cuff.tile,-r,arm.cuff.y);
  }
  ctx.restore();
}
