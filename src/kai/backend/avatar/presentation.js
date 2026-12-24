import { turnCues } from "./listening-cue.js";
import { headSide } from "./pat-pose.js";
import { directionInput } from "./direction.js";
import { faceBoundary, expressionLayers, drawMood, lids } from "./expression-layers.js";
import { Vector3 } from "three";
import { conversationMotion, followThrough } from "./conversation-motion.js";
import { mountSample } from "./frame-sample.js";
import { cues, reactionPlayer, accents } from "./reactions.js";

// Blend common expressions from cropped tiles. Model-specific expressions
// still require a new base when their target changes.
const moods=["neutral","sad","angry","relaxed","surprised","browDown","squint","happy"];
const channels=[...moods,"blink","blinkLeft","aa","ih","ou","ee","oh"];

// The controller's neutral thinking preset is already represented by the
// directional eye tiles. Keep custom poses for models without paired eyes.
function tiledLook(a,name){
  return name==="lookUp" && a.currentActivity==="thinking" &&
    a.vrm.humanoid.getRawBoneNode("leftEye") && a.vrm.humanoid.getRawBoneNode("rightEye");
}

function surface(w,h) {
  const canvas=document.createElement("canvas");
  canvas.width=w; canvas.height=h;
  return canvas;
}

// Bake a private, in-memory set of expression plates in the current outfit.
// No second WebGL context, model download, capture permission or server write.
function plates(a,camera,w,h) {
  const {scene,renderer,wardrobe,vrm}=a, root=wardrobe.root;
  const em=vrm.expressionManager;
  const visible=scene.children.map(n=>[n,n.visible]);
  const initial=em.expressions.map(e=>[e.expressionName,e.weight]);
  const eyes=["leftEye","rightEye"].map(n=>vrm.humanoid.getRawBoneNode(n)).filter(Boolean);
  const rotations=eyes.map(eye=>eye.quaternion.clone());
  const bg=scene.background;
  const meshes=[];
  root.traverseVisible(n=>{if(n.isMesh)meshes.push(n);});
  const twin=meshes.find(n=>/^Manuka_hair_twin(?:_?baked)?$/i.test(n.name));
  // Manuka's raw eye axes face away from the portrait camera.
  const eyeSign=meshes.some(n=>/^Manuka_/i.test(n.name))?-1:1;
  // Capture a little extra torso so a tilt cannot expose a cut-off edge.
  const portrait=camera.clone();
  const fullHeight=Math.ceil(h*1.14);
  portrait.projectionMatrix.elements[5]*=h/fullHeight;
  portrait.projectionMatrix.elements[9]=h/fullHeight-1;
  portrait.projectionMatrixInverse.copy(portrait.projectionMatrix).invert();
  const shot=(view=portrait,height=fullHeight)=>{
    renderer.render(scene,view);
    const pic=surface(w,height);
    pic.getContext("2d").drawImage(renderer.domElement,0,0,w,height);
    return pic;
  };
  try {
    root.visible=false;
    const room=shot(camera,h);
    scene.background=null;
    // Three.js skips a branch only when visible is strictly false.
    for(const [node,wasVisible] of visible) node.visible=node===root||(wasVisible&&node.isLight===true);
    const shapes=channels.filter(name=>em.getExpression(name));
    for(const name of shapes) em.setValue(name,0);
    for(const name of new Set([...Object.keys(a.exprCurrent),...Object.keys(a.exprTarget)])) {
      if(!shapes.includes(name)&&em.getExpression(name)) em.setValue(name,tiledLook(a,name)?0:Math.min(1,(a.exprTarget[name]||0)*a.presentation.express));
    }
    em.update();
    let hair=null;
    if(twin){
      for(const m of meshes)m.visible=m===twin;
      // Capture offscreen tips too. They may swing into view in portrait.
      const span=Math.max(1,1.08*h/w);
      const wide=portrait.clone();
      wide.projectionMatrix.elements[0]/=span;
      wide.projectionMatrixInverse.copy(wide.projectionMatrix).invert();
      const layer=shot(wide);
      for(const m of meshes)m.visible=true;
      const alpha=layer.getContext("2d").getImageData(0,0,w,fullHeight).data;
      let l=w,r=-1,t=fullHeight,b=-1;
      for(let i=3;i<alpha.length;i+=4)if(alpha[i]>4){
        const x=(i>>2)%w,y=Math.floor(i/4/w);
        l=Math.min(l,x);r=Math.max(r,x);t=Math.min(t,y);b=Math.max(b,y);
      }
      if(r>l&&b-t>h*.2){
        const tile=surface(r-l+1,b-t+1);
        tile.getContext("2d").drawImage(layer,-l,-t);
        hair={tile,l:w/2+(l-w/2)*span,t,span};
        twin.visible=false;
      }
      layer.width=0;
    }
    for(const eye of eyes)eye.rotation.x=eye.rotation.y=0;
    const base=shot(), variants={};
    // Keep only pixels around each changed feature. The two channels can
    // then overlap in time without the mouth undoing a blink.
    const raw=base.getContext("2d").getImageData(0,0,w,h).data;
    const gaze=eyes.length===2?{left:[-.15,0],right:[.15,0],up:[0,.12],down:[0,-.1]}:{};
    for(const name of [...Object.keys(gaze),...shapes.filter(n=>n!=="blink"),"halfLid","blink"]){
      const preset=name==="halfLid"?"blink":name;
      if(name in gaze)for(const eye of eyes){
        eye.rotation.y=eyeSign*gaze[name][0];eye.rotation.x=-eyeSign*gaze[name][1];
      }
      else if(em.getExpression(preset))em.setValue(preset,name==="halfLid" ? .5 : 1);
      else continue;
      em.update();
      const pic=shot(), data=pic.getContext("2d").getImageData(0,0,w,h).data;
      let l=w,r=-1,t=h,b=-1;
      for(let i=0;i<data.length;i+=4){
        if(Math.abs(data[i]-raw[i])+Math.abs(data[i+1]-raw[i+1])+Math.abs(data[i+2]-raw[i+2])<12)continue;
        const x=(i/4)%w,y=Math.floor(i/4/w);
        l=Math.min(l,x);r=Math.max(r,x);t=Math.min(t,y);b=Math.max(b,y);
      }
      if(r>=l){
        const tile=surface(r-l+1,b-t+1);
        tile.getContext("2d").drawImage(pic,-l,-t);
        variants[name]={tile,l,t};
      }
      pic.width=0;
      if(name in gaze)for(const eye of eyes)eye.rotation.x=eye.rotation.y=0;
      else em.setValue(preset,0);
    }
    return {room,base,variants,hair,movement:conversationMotion(),follow:followThrough(),
      boundary:faceBoundary(variants),expression:expressionLayers()};
  } finally {
    for(const m of meshes)m.visible=true;
    for(const [node,value] of visible) node.visible=value;
    scene.background=bg;
    eyes.forEach((eye,i)=>eye.quaternion.copy(rotations[i]));
    for(const [name,value] of initial) em.setValue(name,value);
    em.update();
  }
}

function paint(ctx,p,a,motion,cue,dt) {
  const {width:w,height:h}=p.room;
  ctx.clearRect(0,0,w,h);
  ctx.drawImage(p.room,0,0);
  const time=a.time;
  const {breath,listen,focus,emphasis,shift}=p.movement(a,dt,cue.ambient);
  const express=a.presentation.express;
  const face=p.expression(a,cue,dt,express,motion>0&&!a.quietMode&&!a.consolidationActive);
  const k=Math.min(motion,1.1);
  const tilt=motion*(.015*shift+a.poseCurrent.tilt*.33+.023*listen)+cue.tilt*k;
  const x=motion*.008*shift+k*w/h*cue.x*.55;
  const follow=p.follow(a,dt,Math.max(focus,cue.settle),tilt,x,motion,cue.authored,cue.target);
  const yaw=follow.yaw+cue.eyes*.15*Math.min(1,motion);
  const pitch=follow.pitch+.036*cue.look*Math.min(1,motion);
  const vertical=pitch/(pitch>0 ? .12 : .1);
  const horizontal=yaw/.15;
  const total=Math.max(1,Math.abs(horizontal)+Math.abs(vertical));
  const vy=vertical/total,hx=horizontal/total/Math.max(.001,1-Math.abs(vy));
  ctx.save();
  ctx.translate(w/2+h*(x+follow.dx),
    h*(.71+follow.dy+motion*(-.003*breath-.004*listen+.006*emphasis)+k*cue.y));
  ctx.rotate(tilt+follow.roll);
  const scale=1+motion*(.024+.025*listen+.004*breath+.005*emphasis)+k*cue.zoom;
  ctx.scale(scale,scale);
  ctx.translate(-w/2,-.71*h);
  p.transform=ctx.getTransform();
  if(p.hair){
    const {tile,l,t,span}=p.hair;
    ctx.save();
    ctx.translate(l,t);
    ctx.transform(span,0,follow.angle,1,0,0);
    ctx.drawImage(tile,0,0);
    ctx.restore();
  }
  ctx.drawImage(p.base,0,0);
  const half=!!p.variants.halfLid;
  const [mid,closed]=lids(face.blink,half);
  const [squint,joy]=lids(face.eyes,half);
  for(const [name,{tile,l,t}] of Object.entries(p.variants)){
    if(moods.includes(name)){
      const weight=a.exprCurrent[name]||0;
      if(name==="happy"){
        if(squint>0&&half)drawMood(ctx,p.variants.halfLid,p.boundary,squint,0);
        const smile=p.variants.relaxed&&p.boundary!==null;
        drawMood(ctx,p.variants[name],p.boundary,smile?joy:Math.max(joy,face.smile),
          smile?face.open:Math.max(face.smile,face.open));
      }else{
        const lower=name==="relaxed"?Math.max(weight*face.mouth,face.smile):weight*face.mouth;
        drawMood(ctx,p.variants[name],p.boundary,weight,lower);
      }
      continue;
    }
    const value=name==="blink"?closed:name==="halfLid"?mid:
      name==="left"?-hx:name==="right"?hx:name==="up"?vy:name==="down"?-vy:
      name==="blinkLeft"?lids(face.wink,false)[1]:
      Math.max(a.visemeCurrent[name]||0,face.talking?0:(cue[name]||0)*express);
    if(value>.01){ctx.globalAlpha=Math.min(1,value);ctx.drawImage(tile,l,t);}
  }
  ctx.globalAlpha=1;
  accents(ctx,p,cue,time,express*Math.min(1,motion));
  ctx.restore();
}

function framePortrait(a,cam,motion) {
  const head=a.vrm.humanoid.getRawBoneNode("head").getWorldPosition(new Vector3());
  const height=Math.max(.71,.50/cam.aspect);
  cam.fov=26;
  cam.zoom=1;
  cam.position.set(head.x*.5,head.y-.075,head.z+height/(2*Math.tan(13*Math.PI/180)));
  cam.lookAt(cam.position.x,cam.position.y,head.z);
  cam.rotateZ(motion*.004*Math.sin(a.time*.68));
  cam.updateProjectionMatrix();
}

function side(ctx,source,right,title){
  const w=ctx.canvas.width,h=ctx.canvas.height;
  const vertical=h>w;
  const x=right&&!vertical?w/2:0,y=right&&vertical?h/2:0;
  const width=vertical?w:w/2,height=vertical?h/2:h;
  ctx.save();
  ctx.beginPath();ctx.rect(x,y,width,height);ctx.clip();
  ctx.drawImage(source,x,y,width,height);
  ctx.fillStyle="#102223ed";ctx.fillRect(x+18,y+16,122,34);
  ctx.fillStyle="#bcf8de";ctx.font="600 15px system-ui";ctx.fillText(title,x+32,y+39);
  ctx.restore();
}
const labels = {classic:"Classic", studio:"VTuber 3D", puppet:"VTuber 2D"};
const key = "kai.presentation.v1";

function controls(panel, select, compare, trigger) {
  const box = document.createElement("div");
  box.className = "kai-views";
  box.innerHTML = `<style>
.kai-views {background:#102223f2;color:#f0f8f4;border:1px solid #ffffff24;padding:15px;border-radius:19px;font:14px/1.4 system-ui;box-shadow:0 6px 22px #0002;margin:0 0 12px}
.kai-views strong {font-size:15px}
.kai-views nav {display:flex;gap:4px;margin:12px 0;background:#0003;border-radius:13px;padding:4px}
.kai-views button {font:600 13px/1.25 system-ui;color:#d1e2df;background:none;border:0;border-radius:10px;cursor:pointer;padding:7px;min-height:44px;flex:1}
.kai-views button[aria-pressed=true] {color:#112e28;background:#aff0d6}
.kai-views footer {display:flex;align-items:center;gap:10px}
.kai-views footer button {border:1px solid #ffffff45;flex:none;padding:8px 13px}
.kai-views output {font-size:12px;color:#c6dad7;flex:1}
.kai-views button:focus-visible {outline:2px solid #fcd180}
.kai-views input {width:100%;accent-color:#adedd1;min-height:32px!important;margin:0}
.kai-views label {font-size:13px;display:flex;gap:10px;align-items:center;white-space:nowrap}
.kai-views .reactions:not([hidden]) {display:grid;grid-template-columns:1fr auto;gap:6px;margin:8px 0}
.kai-views .reactions select {background:#203739;color:#eefaf4;border:1px solid #ffffff40;border-radius:10px;font:600 14px system-ui;min-width:0;width:100%;padding:8px}
.kai-views .reactions button {background:#aff0d6;color:#112e28;padding:8px 15px}
.kai-views .reactions label {grid-column:1/-1;justify-content:flex-start}
.kai-views .reactions input {width:18px}
#camera-indicator[data-following]::after {content:" · Motion on"}
.kai-comparing #stage :is(.scene-shortcut,.room-info,.scene-caption) {visibility:hidden}
</style><strong>Character rendering</strong>
<nav aria-label="Character rendering">${Object.entries(labels).map(([id,name])=>`<button type="button" data-view="${id}">${name}</button>`).join("")}</nav>
<section><label>Motion <input type="range" min="0" max="100" value="55"></label>
<label>Expression <input type="range" min="0" max="100" value="55"></label></section>
<div class="reactions" hidden><select aria-label="2D reaction">${Object.entries(cues).map(([id,[title]])=>`<option value="${id}">${title}</option>`).join("")}</select>
<button type="button">Play</button><label><input type="checkbox" checked>Automatic idle reactions</label>
<label><input type="checkbox" class="track">Follow movement this session</label>
<label><input type="checkbox" class="mirror" checked>Mirror camera direction</label>
<small style="grid-column:1/-1">Uses the Venus camera while the PC is idle. No video saved. <b class="tracking"></b></small></div>
<footer><output></output><button type="button">Compare</button></footer>`;
  panel.prepend(box);
  const buttons = box.querySelectorAll("[data-view]");
  buttons.forEach(b=>b.onclick=()=>select(b.dataset.view));
  const toggle = box.querySelector("footer button");
  toggle.onclick = compare;
  const [motion,expression,auto] = box.querySelectorAll("input");
  const picker=box.querySelector(".reactions");
  picker.querySelector("button").onclick=()=>trigger(picker.querySelector("select").value);
  return {motion,expression,auto,track:box.querySelector(".track"),mirror:box.querySelector(".mirror"),
    note:box.querySelector(".tracking"),status:box.querySelector("output"),update(mode,split){
    picker.hidden=mode!=="puppet";
    buttons.forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.view===mode)));
    box.querySelector("section").hidden = mode==="classic";
    toggle.textContent = split?"End comparison":"Compare";
    toggle.setAttribute("aria-pressed",String(split));
  }};
}
export function installPresentation(a,panel){
  const gl=a.renderer.domElement;
  const overlay=surface(1,1),ctx=overlay.getContext("2d");
  overlay.style.cssText="position:absolute;inset:0;width:100%;height:100%;pointer-events:none;display:none!important";
  overlay.setAttribute("aria-hidden","true");
  a.container.append(overlay);
  const camera=a.camera.clone(), reference=a.camera.clone(), flat=surface(1,1);
  let mode="classic", split=false, cache=null, signature="", frames=0, start=performance.now(), fps=0;
  let active="classic",lastInfo="",previous="classic";
  const reset=()=>{cache=null;signature="";};
  const player=reactionPlayer();
  const direction=directionInput();
  const turn=turnCues();
  let lastTurnFrame=0;
  document.addEventListener("visibilitychange",()=>{
    direction.tick(false,0,ui);
    lastTurnFrame=0;
    if(active==="puppet"&&!split)
      player.visibility(document.hidden,performance.now()/1000,a.time);
  });
  const react=name=>mode==="puppet"&&player.start(name,a.time);
  const ui=controls(panel,select,compare,react);
  ui.track.onchange=ui.mirror.onchange=()=>direction.tick(false,0,ui);
  const sample=mountSample(panel.querySelector(".kai-views"),labels,a,{
    get state(){return {mode,active,split};}
  });
  const end=document.createElement("button");
  end.type="button";
  end.textContent="End comparison";
  end.style.cssText="position:fixed;z-index:1000;left:50%;bottom:14%;transform:translateX(-50%);background:#112b29;color:#bcf8de;border:1px solid #8bcab6;border-radius:30px;padding:12px 19px;min-height:46px;font:600 14px system-ui";
  end.hidden=true;
  document.body.append(end);
  end.onclick=compare;
  function splitView(on){
    if(on!==split)reset();
    split=on;
    end.hidden=!on;
    document.body.classList.toggle("kai-comparing",on);
    if(on)document.getElementById("settings-close")?.click();
  }
  const strength=()=>matchMedia("(prefers-reduced-motion: reduce)").matches?0:ui.motion.valueAsNumber/55;
  function visible(value){
    overlay.style.setProperty("display",value?"block":"none","important");
    gl.style.opacity=value?"0":"";
  }
  function persist(){
    try{localStorage.setItem(key,JSON.stringify({mode,motion:ui.motion.value,expression:ui.expression.value,auto:ui.auto.checked}));}catch{}
  }
  function select(next,save=true){
    direction.tick(false,0,ui);
    if(!Object.hasOwn(labels,next))return;
    sample.cancel();
    player.stop(a.time);
    mode=next; splitView(false); reset(); visible(false);
    frames=0;fps=0;start=performance.now();
    ui.update(mode,split);
    if(save)persist();
  }
  function compare(){
    player.observe(null);
    sample.cancel();
    if(split){select(previous,false);return;}
    previous=mode;
    if(mode==="classic")mode="studio";
    splitView(true);ui.update(mode,true);
    frames=0;fps=0;start=performance.now();
  }
  try{
    const saved=JSON.parse(localStorage.getItem(key));
    if(saved){ui.motion.value=saved.motion;ui.expression.value=saved.expression;ui.auto.checked=saved.auto!==false;select(saved.mode,false);}
  }catch{}
  ui.update(mode,false);
  ui.motion.onchange=persist;
  ui.auto.onchange=persist;
  ui.expression.onchange=()=>{reset();persist();};
  for(const event of ["vrmchange","loadend","layerchange"])a.wardrobe.addEventListener(event,reset);
  let settlingUntil=a.time+.5;
  for(const event of ["kai-scene","kai-room-asset","resize"])window.addEventListener(event,()=>{
    reset();settlingUntil=a.time+.5;
  });
  window.addEventListener("keydown",e=>{if(split&&e.key==="Escape")compare();});
  let lastTime=a.time;
  function draw(){
    try{
      const state=a.body.state;
      const busy=state.walking||state.gesture||state.holding||a.orbit.active||state.patting||
        (state.sit>.01&&state.sit<.99)||window.KaiCanvas?.items?.length;
      if(busy&&active==="puppet")player.stop(a.time);
      active=busy?"classic":mode;
      if(active!=="puppet"||split)direction.tick(false,0,ui);
      const now=performance.now();
      sample.tick(now,active,split,!!a.vrm&&(mode!=="puppet"||!!cache));
      frames++;
      if(now-start>1000){fps=Math.round(frames*1000/(now-start));frames=0;start=now;}
      const info=(active!==mode?"Action · Classic":split?"Comparing":cues[player.name]?.[0]||labels[mode])+(fps?"  ·  "+fps+" fps":"");
      if(info!==lastInfo){ui.status.textContent=info;lastInfo=info;}
      if(active==="classic"||!a.vrm){
        if(cache)reset();
        if(overlay.style.display!=="none")visible(false);
        return false;
      }
      const ratio=Math.min(1,1280/Math.max(gl.width,gl.height));
      const w=Math.round(gl.width*ratio),h=Math.round(gl.height*ratio);
      if(!w||!h)return false;
      if(overlay.width!==w||overlay.height!==h){
        overlay.width=flat.width=w;overlay.height=flat.height=h;reset();
      }
      camera.aspect=split?(h>w?2*w/h:w/(2*h)):w/h;
      framePortrait(a,camera,strength());
      if(split){
        ctx.fillStyle="#102223";
        ctx.fillRect(0,0,w,h);
        reference.copy(a.camera);
        reference.aspect=camera.aspect;
        reference.updateProjectionMatrix();
        a.renderer.render(a.scene,reference);
        side(ctx,gl,false,labels.classic);
      }
      if(mode==="studio"||a.time<settlingUntil){
        a.renderer.render(a.scene,camera);
        if(split)side(ctx,gl,true,labels.studio);
        visible(split);
      } else {
        const custom=Object.entries(a.exprTarget).filter(([name])=>!channels.includes(name)&&!tiledLook(a,name));
        const sig=JSON.stringify([custom,state.sit>.5,window.KaiCanvas?.scene]);
        if(!cache||signature!==sig){
          const before=performance.now();
          cache=plates(a,camera,w,h);signature=sig;frames=0;start=performance.now();
          sample.rebuild(start-before);
        }
        const motion=strength();
        const dt=a.time-lastTime;
        // Attention.USER is (0, .05) in the companion controller.
        const directed=a.pointerGaze?.until>a.time || a.gazeBase.yaw!==0 ||
          (a.gazeBase.pitch!==0 && a.gazeBase.pitch!==.05);
        const enabled=ui.track.checked&&!split&&motion>0&&!document.hidden&&
          !a.quietMode&&!a.consolidationActive&&!a.restingTogether&&!directed&&
          window.KaiWorkloadBusy===false&&window.KaiCameraState==="ready";
        const target=direction.tick(enabled,now,ui);
        const cue=player.sample(a,ui.auto.checked,motion,dt,!!target);
        const allowed=ui.auto.checked && motion>0 && !player.name && !a.quietMode && !a.consolidationActive && !document.hidden;
        const {dip,look,settle}=turn(a.currentActivity,dt,allowed && lastTurnFrame>0 &&
          now-lastTurnFrame<250,directed||!!target);
        lastTurnFrame=now;
        lastTime=a.time;
        paint(split?flat.getContext("2d"):ctx,cache,a,motion,{
          ...cue,target,look,settle,ambient:allowed&&!directed&&!target,authored:!!player.name,eyes:cue.eyes-.42*look,
          y:cue.y+.014*dip-.003*settle,tilt:cue.tilt+.011*dip-.014*look,
          zoom:cue.zoom+.009*settle
        },dt);
        if(split)side(ctx,flat,true,labels.puppet);
        visible(true);
      }
      return true;
    }catch(error){
      console.warn("Presentation fallback",error);select("classic");return false;
    }
  }
  return {draw,select,compare,reset,react,
    observe(value,seen){
      const enabled=active==="puppet"&&!split&&ui.auto.checked&&strength()>0&&!document.hidden;
      player.observe(enabled?value:null,seen,Date.now(),performance.now()/1000,a.time);
    },
    headSide(event){
      if(active!=="puppet"||split||!cache?.variants.blink)return undefined;
      return headSide(event,gl.getBoundingClientRect(),overlay.width,overlay.height,
        cache.transform,cache.variants.blink);
    },
    pat(side=0){
      if(active!=="puppet"||split||!cache)return false;
      if(strength()&&!a.quietMode&&!a.consolidationActive&&!document.hidden)
        player.pat(a.time,side);
      return true;
    },
    get reaction(){return player.name;},
    get camera(){return active==="classic"?a.camera:camera;},
    get state(){return {mode,active,split,fps,hair:!!cache?.hair,features:Object.keys(cache?.variants||{})};},
    get express(){return mode==="classic"?1:ui.expression.valueAsNumber/55;},
    pose(dt){
      if(mode!=="studio"||!a.vrm)return;
      const head=a.vrm.humanoid.getNormalizedBoneNode("head");
      if(!head)return;
      const restore=head.quaternion.clone(), k=strength();
      head.rotation.z+=k*(.024*Math.sin(a.time*1.4)+.034*Math.sin(a.time*.65));
      head.rotation.x+=k*(.014*Math.sin(a.time*2.35)+.025*Math.max(0,...Object.values(a.visemeCurrent)));
      return ()=>head.quaternion.copy(restore);
    }
  };
}
