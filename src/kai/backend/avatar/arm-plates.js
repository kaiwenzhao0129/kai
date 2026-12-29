import {Vector3} from "three";

// Capture two views of the actual hand. All bone edits are temporary, even
// if a renderer fails or a replacement model lacks a particular finger.
export function armPlates(vrm,meshes,camera,shot,surface,w,h,fullHeight,side="right",layers){
  const skin=meshes.find(m=>m.visible&&/^Manuka_body(?:_?baked)?$/i.test(m.name));
  const body=layers?.body?.length?layers.body:[skin];
  if(!body.some(m=>m?.visible&&meshes.includes(m)))return null;
  const clothing=layers?.clothing??[];
  // The oversized tee binds its loose cuffs to the upper sleeve. Twisting
  // the wrist through a half turn stretches that fabric across the palm.
  const loose=layers?.setId==="inuinubone"&&clothing.filter(m=>m.visible&&/^long_?t/i.test(m.name));
  const dressedArm=new Set(loose?.length?body:[...body,...clothing]);
  const sign=side==="left"?-1:1;
  const bone=n=>vrm.humanoid.getRawBoneNode(side+n);
  const elbow=bone("LowerArm"),hand=bone("Hand");
  const fingers=["Index","Middle","Ring","Little"].map(n=>bone(n+"Proximal"));
  const joints=[elbow,hand,...fingers];
  if(joints.some(j=>!j?.parent))return null;
  const curl=["Index","Middle","Ring","Little"].flatMap(n=>
    [bone(n+"Intermediate"),bone(n+"Distal")]);
  if(curl.every(j=>j?.parent))joints.push(...curl);
  const visible=meshes.filter(m=>m.visible);
  const saved=joints.map(j=>j.quaternion.clone()),scale=elbow.scale.clone();
  const pos=j=>j.getWorldPosition(new Vector3());
  const point=(j,cam=camera)=>{
    const v=pos(j).project(cam);
    return [(1+sign*v.x)*w/2,(1-v.y)*fullHeight/2];
  };
  const [x,y]=point(elbow),[wx,wy]=point(hand);
  if(!(x<w/2&&wx<x&&wy>y&&y>.57*h&&y<.85*h))return null;
  const axis=new Vector3(-.88*sign,-.47,0).normalize();
  function rotate(j,world){
    const parent=j.parent.getWorldQuaternion(j.quaternion.clone());
    j.quaternion.premultiply(parent.clone().invert().multiply(world).multiply(parent));
    j.updateWorldMatrix(false,true);
  }
  const aim=(j,child)=>rotate(j,j.quaternion.clone().setFromUnitVectors(pos(child).sub(pos(j)).normalize(),axis));
  const twist=angle=>rotate(elbow,elbow.quaternion.clone().setFromAxisAngle(axis,angle));
  const wide=camera.clone(),span=Math.max(1,1.24*h/w);
  wide.projectionMatrix.elements[0]/=span;
  wide.projectionMatrixInverse.copy(wide.projectionMatrix).invert();
  try{
    let sleeve=null;
    if(loose?.length){
      for(const m of visible)m.visible=loose.includes(m);
      const fabric=shot(),len=Math.hypot(wx-x,wy-y);
      const r=Math.ceil(.06*h);
      sleeve=surface(r*2,Math.ceil(len));
      const c=sleeve.getContext("2d");
      c.translate(r,0);
      c.rotate(Math.atan2(wx-x,wy-y));
      c.scale(sign,1);
      c.drawImage(fabric,sign<0?x-w:-x,-y);
      fabric.width=0;
      for(const m of visible)m.visible=true;
    }
    elbow.scale.setScalar(.001);
    const base=shot();
    elbow.scale.copy(scale);
    const bracelet=sign<0&&visible.find(m=>/^Manuka_costume_bracelet(?:_?baked)?$/i.test(m.name));
    for(const m of visible)m.visible=dressedArm.has(m);
    aim(elbow,hand);aim(hand,fingers[1]);
    const v=pos(fingers[0]).sub(pos(fingers[3])).projectOnPlane(axis);
    const across=new Vector3(.47*sign,-.88,0).normalize();
    twist(Math.atan2(v.clone().cross(across).dot(axis),v.dot(across)));
    const [ex,ey]=point(elbow,wide),[hx,hy]=point(hand,wide);
    const length=Math.hypot((hx-ex)*span,hy-ey);
    if(!(length>.16*h&&length<.34*h))return null;
    const angle=Math.atan2(hy-ey,(hx-ex)*span);
    const radius=Math.ceil(.086*h),pivot=Math.round(.048*h);
    function capture(){
      const pic=shot(wide),tile=surface(radius*2,Math.ceil(length+.25*h));
      const ctx=tile.getContext("2d");
      ctx.translate(radius,pivot);
      ctx.rotate(Math.PI/2-angle);ctx.scale(span,1);
      // Store both sides in the same local coordinates for the joint solver.
      ctx.scale(sign,1);
      ctx.drawImage(pic,sign<0?ex-w:-ex,-ey);
      pic.width=0;
      return tile;
    }
    const back=capture();
    let sleepy=null,grip=null;
    if(joints.length===14){
      // Curl toward the palm, leaving the index finger loose beside the lid.
      const before=joints.map(j=>j.quaternion.clone());
      function bent(amounts){
        fingers.forEach((j,i)=>{
          const bend=sign*amounts[i];
          for(const [joint,k] of [[j,1],[curl[2*i],1.25],[curl[2*i+1],.72]])
            rotate(joint,j.quaternion.clone().setFromAxisAngle(across,bend*k));
        });
        const result=capture();
        joints.forEach((j,i)=>j.quaternion.copy(before[i]));
        elbow.updateWorldMatrix(false,true);
        return result;
      }
      if(sign>0)sleepy=bent([.20,.54,.68,.78]);
      grip=bent([.56,.61,.66,.71]);
    }
    // Isolate the visible bracelet once. Baking it into both moving pieces
    // would split the band when the hand bends independently of the wrist.
    let cuff=null;
    if(bracelet){
      bracelet.visible=true;
      const dressed=capture();
      bracelet.visible=false;
      const top=Math.floor(pivot+length-.055*h),height=Math.ceil(.1*h);
      const patch=dressed.getContext("2d").getImageData(0,top,2*radius,height);
      const bare=back.getContext("2d").getImageData(0,top,2*radius,height).data;
      for(let i=0;i<bare.length;i+=4){
        const delta=Math.abs(patch.data[i]-bare[i])+Math.abs(patch.data[i+1]-bare[i+1])+
          Math.abs(patch.data[i+2]-bare[i+2])+Math.abs(patch.data[i+3]-bare[i+3]);
        if(delta<14)patch.data[i+3]=0;
      }
      const tile=surface(2*radius,height);
      tile.getContext("2d").putImageData(patch,0,0);
      cuff={tile,y:top-pivot-length};
      dressed.width=0;
    }
    twist(Math.PI);
    fingers.forEach((j,i)=>rotate(j,j.quaternion.clone().setFromAxisAngle(
      new Vector3(0,0,sign),[-.18,-.05,.07,.23][i])));
    const palm=capture();
    return {base,back,palm,cuff,sleeve,sleepy,grip,radius,pivot,length,x,y,wx,wy,sign};
  }finally{
    elbow.scale.copy(scale);
    joints.forEach((j,i)=>j.quaternion.copy(saved[i]));
    elbow.updateWorldMatrix(false,true);
    for(const m of visible)m.visible=true;
  }
}

// The hands rest on opposite sides of the apron. Swap only the right
// half of the right-arm base when entering or leaving a two-hand pose.
export function armBase(p,right,left){
  if(!right)return left?p.left.base:p.base;
  const base=p.arm.base;
  if(!!p.paired!==!!left){
    const src=left?p.left.base:p.base;
    const x=Math.floor(base.width/2),w=base.width-x,h=base.height;
    const ctx=base.getContext("2d");
    ctx.clearRect(x,0,w,h);
    ctx.drawImage(src,x,0,w,h,x,0,w,h);
    p.paired=!!left;
  }
  return base;
}
