import {postureBands} from "./posture.js";
import {hairOffsets} from "./secondary-motion.js";

// Use backing pixels (which already include devicePixelRatio) exactly once.
export function screenSize(width,height){
  if(!(width>0&&height>0))return {w:0,h:0};
  const ratio=Math.min(1,5120/Math.max(width,height),Math.sqrt((3840*2160)/(width*height)));
  return {w:Math.floor(width*ratio),h:Math.floor(height*ratio)};
}
export function portraitWidth(width,height){
  return width-2*Math.max(0,Math.floor((width-1.28*height)/2));
}

// A new plate or destination always needs its entire background. Subsequent
// frames restore the portrait plus a margin for rotation, reach and props.
export function restoreRoom(ctx,plate){
  const {room,base}=plate;
  const {width,height}=room;
  const edge=Math.max(0,Math.floor((width-base.width)/2-.29*height));
  const inset=plate.paintedOn===ctx?edge:0;
  const span=width-2*inset;
  ctx.clearRect(inset,0,span,height);
  ctx.drawImage(room,inset,0,span,height,inset,0,span,height);
  plate.paintedOn=ctx;
  return edge;
}

// Bake model-specific trim once alongside the expression tiles. The separate
// ear layer sits behind the bangs. Use the normal depth-tested image to trim
// the tie where it disappears under the apron.
export function trimLayers(meshes,shot,surface,w,h){
  const ears=meshes.find(m=>/^Manuka_kemono_ear(?:_?baked)?$/i.test(m.name));
  const tie=meshes.find(m=>/^Manuka_costume_tie(?:_?baked)?$/i.test(m.name));
  if(!ears||!tie||!ears.visible||!tie.visible)return null;
  const visible=meshes.filter(m=>m.visible);
  for(const m of visible)m.visible=m===ears||m===tie;
  const layer=shot();
  for(const m of visible)m.visible=true;
  const pixels=layer.getContext("2d").getImageData(0,0,w,h).data;
  const bounds=()=>({l:w,r:-1,t:h,b:-1});
  const left=bounds(),right=bounds(),knot=bounds();
  for(let i=3;i<pixels.length;i+=4){
    if(pixels[i]<5)continue;
    const x=(i>>2)%w,y=Math.floor(i/4/w);
    const box=y>h*.34?knot:x<w/2?left:right;
    box.l=Math.min(box.l,x);box.r=Math.max(box.r,x);
    box.t=Math.min(box.t,y);box.b=Math.max(box.b,y);
  }
  // Unusual camera framing or a modified outfit: keep the integrated base.
  if([left,right,knot].some(b=>b.r-b.l<4||b.b-b.t<6||b.b-b.t>h*.21)||
     left.r>=right.l-2||Math.max(left.b,right.b)>=knot.t-h*.05){
    layer.width=0;return null;
  }
  function crop(b){
    const tile=surface(b.r-b.l+1,b.b-b.t+1);
    tile.getContext("2d").drawImage(layer,-b.l,-b.t);
    return {...b,tile};
  }
  const earL=crop(left),earR=crop(right);
  layer.width=0;
  ears.visible=false;
  const dressed=shot();
  tie.visible=false;
  const base=shot();
  const {l,t,r,b}=knot,tw=r-l+1,th=b-t+1;
  const patch=dressed.getContext("2d").getImageData(l,t,tw,th);
  const under=base.getContext("2d").getImageData(l,t,tw,th).data;
  dressed.width=0;
  let bottom=-1;
  for(let i=0;i<under.length;i+=4){
    const delta=Math.abs(patch.data[i]-under[i])+Math.abs(patch.data[i+1]-under[i+1])+
      Math.abs(patch.data[i+2]-under[i+2]);
    if(delta<=9)patch.data[i+3]=0;
    else bottom=Math.floor(i/4/tw);
  }
  if(bottom<5){
    ears.visible=tie.visible=true;base.width=0;return null;
  }
  const tile=surface(tw,bottom+1);
  tile.getContext("2d").putImageData(patch,0,0);
  return {earL,earR,tie:{tile,l,t},base};
}

export function tails(ctx,hair,pose){
  const {tile,l,t,span}=hair;
  const h=tile.height,w=tile.width;
  const rows=[0,.14,.40,.70,1].map(f=>Math.round(f*h));
  for(const side of [-1,1]){
    const offsets=hairOffsets(pose,side);
    if(side===1&&pose.brush){
      offsets[2]+=.013*pose.brush;
      offsets[3]+=.009*pose.brush;
      offsets[4]+=.005*pose.brush;
    }
    const x=side<0?0:Math.floor(w/2),width=side<0?Math.floor(w/2):w-x;
    for(let i=0;i<4;i++){
      const y=rows[i],height=rows[i+1]-y;
      ctx.save();
      ctx.translate(l+x*span+offsets[i]*h,t+y);
      ctx.transform(span,0,(offsets[i+1]-offsets[i])*h/height,1,0,0);
      const size=height+(i<3?1:0);
      ctx.drawImage(tile,x,y,width,size,0,0,width,size);
      ctx.restore();
    }
  }
}

export function ear(ctx,part,angle){
  const {tile,l,t}=part;
  const x=tile.width*.5,y=tile.height*.84;
  ctx.save();
  ctx.translate(l+x,t+y);ctx.rotate(angle);
  ctx.drawImage(tile,-x,-y);
  ctx.restore();
}

export function outfit(ctx,parts,pose,h,body){
  const {base,tie}=parts;
  const {tile,l,t}=tie,w=base.width;
  if(body&&(body.headX||body.headY||body.shoulderX||body.shoulderY)){
    const edges=postureBands(h,t,pose.chest,body);
    const neck=edges[0][0];
    ctx.drawImage(base,0,0,w,neck+1,0,0,w,neck+1);
    for(let i=0;i<edges.length;i++){
      const [row,x,y]=edges[i];
      const [end,u,v]=edges[i+1]??[base.height,x,y];
      const height=end-row;
      if(height<=0)continue;
      const shear=(u-x)/height,stretch=1+(v-y)/height;
      ctx.save();
      ctx.translate(x,row+y);
      ctx.transform(1,0,shear,stretch,0,0);
      const size=height+(i<3?1:0);
      ctx.drawImage(base,0,row,w,size,0,0,w,size);
      ctx.restore();
    }
    const [,x,y]=edges[1], [end,u,v]=edges[2];
    ctx.save();
    ctx.translate(l+x,t+y);
    ctx.transform(1,0,(u-x)/(end-t)+pose.tie,1+(v-y)/(end-t),0,0);
    ctx.drawImage(tile,0,0);
    ctx.restore();
    return;
  }
  const lift=h*pose.chest;
  // Shoulder rise tapers to zero at the neck and waist. Keep the face
  // registered with its expression tiles and the knot with its collar.
  const neck=Math.round(t-h*.03),waist=Math.min(base.height,Math.round(t+h*.27));
  ctx.drawImage(base,0,0,w,neck+1,0,0,w,neck+1);
  ctx.drawImage(base,0,neck,w,t-neck+1,0,neck,w,t-neck+1-lift);
  ctx.drawImage(base,0,t,w,waist-t+1,0,t-lift,w,waist-t+1+lift);
  ctx.drawImage(base,0,waist,w,base.height-waist,0,waist,w,base.height-waist);
  ctx.save();
  ctx.translate(l,t-lift);
  ctx.transform(1,0,pose.tie,1+lift/(waist-t),0,0);
  ctx.drawImage(tile,0,0);
  ctx.restore();
}

// Multi-material glTF parts can be groups. Preserve their identity when
// collecting the visible mesh leaves for garment and loose cuff captures.
export function portraitMeshes(layers){
  const body=[],clothing=[],looseSleeves=[];
  for(const part of layers?.body??[]){
    part.traverseVisible(node=>{if(node.isMesh)body.push(node);});
  }
  for(const part of layers?.clothing??[]){
    const loose=layers.setId==="inuinubone"&&/^long_?t/i.test(part.name);
    part.traverseVisible(node=>{
      if(!node.isMesh)return;
      clothing.push(node);
      if(loose)looseSleeves.push(node);
    });
  }
  return {body,clothing,looseSleeves};
}
