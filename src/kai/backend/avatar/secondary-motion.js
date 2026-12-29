// Portrait-local distances use stage height. Positive roll is clockwise.
const limit=(x,m)=>Number.isFinite(x)?Math.max(-m,Math.min(m,x)):0;
const rest=()=>({earL:0,earR:0,mid:0,tip:0,spread:0,tie:0,chest:0});

export function secondaryMotion(){
  let pose=rest(),speed=rest(),last=null,carry=0;
  const step=1/120;
  function spring(key,target,w,damping,bound){
    let v=speed[key]+step*(w*w*(target-pose[key])-2*w*damping*speed[key]);
    const value=pose[key]+step*v;
    pose[key]=limit(value,bound);
    speed[key]=value===pose[key]?v:0;
  }
  return (input,elapsed)=>{
    const gain=limit(input.motion,1.1);
    if(!(gain>0)||!Number.isFinite(elapsed)||elapsed<0||elapsed>.25){
      pose=rest();speed=rest();carry=0;last=null;
      return {...pose};
    }
    if(!elapsed)return {...pose};
    const roll=limit(input.roll,.22),turn=limit(input.yaw,.22)*Math.min(1,gain);
    const lateral=roll-2*limit(input.x,.1)+turn*.18;
    const vertical=limit(input.y,.08),breath=limit(input.breath,1);
    const perk=limit(input.perk,1),laugh=limit(input.laugh,1);
    if(last){
      const swing=limit(lateral-last.lateral,.28);
      const bounce=limit(vertical-last.vertical,.08);
      // Inertia at the tips, with a smaller opposite flick at the ears.
      speed.mid+=swing*3.6;
      speed.tip+=swing*4.8;
      speed.tie+=swing*2.6;
      speed.spread+=bounce*3;
      speed.earL-=swing*4+bounce*9;
      speed.earR-=swing*4-bounce*9;
    }
    last={lateral,vertical};
    carry+=Math.min(.1,elapsed);
    while(carry+1e-10>=step){
      carry-=step;
      const lift=gain*(.078*perk+.012*breath+.04*laugh);
      const point=turn*.13-roll*.17;
      spring("earL",point+lift,21,.68,.12);
      spring("earR",point-lift,19,.71,.12);
      spring("mid",roll*.34+turn*.044,10,.74,.062);
      spring("tip",pose.mid*.8+roll*.4+turn*.065,7,.64,.115);
      spring("spread",gain*(.009*breath+.019*laugh+.006*perk),8,.72,.042);
      spring("tie",roll*.68+turn*.05+gain*.018*breath,8,.82,.105);
      spring("chest",gain*(.004*breath+.0025*laugh+.001*perk),9,.86,.007);
    }
    return {...pose};
  };
}

// Keep the top of each tail fixed. Integrate the bend down the length so
// neighboring strips share the same boundary even when their slopes differ.
export function hairOffsets(pose,side){
  const mid=pose.mid+side*pose.spread*.45,tip=pose.tip+side*pose.spread;
  return [0,0,.26*mid,.46*mid+.10*tip,.50*mid+.36*tip];
}
