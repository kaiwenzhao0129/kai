// Use normalized motion centers only. The camera can be rotated or mirrored.
const valid=p=>p && [p.x,p.y].every(v=>Number.isFinite(v)&&Math.abs(v)<=1);
export function stablePoint(samples){
  if(samples.length<7||!samples.every(valid))return null;
  const median=k=>samples.map(p=>p[k]).sort((a,b)=>a-b)[Math.floor(samples.length/2)];
  const x=median("x"),y=median("y");
  return samples.filter(p=>Math.hypot(p.x-x,p.y-y)<.095).length>=6?{x,y}:null;
}

export function fit(points){
  if(!Array.isArray(points)||points.length!==5||!points.every(valid))return null;
  const [c,l,r,u,d]=points;
  const x=Math.abs(r.x-l.x)>Math.abs(r.y-l.y)?"x":"y",y=x==="x"?"y":"x";
  function axis(k,other,a,b){
    const low=a[k]-c[k],high=b[k]-c[k];
    if(low*high>=0||Math.min(Math.abs(low),Math.abs(high))<.12||
      Math.max(Math.abs(low/high),Math.abs(high/low))>3||
      Math.abs(b[other]-a[other])>.4*Math.abs(high-low))return null;
    return p=>{
      const v=p[k]-c[k];
      return Math.max(-1,Math.min(1,.78*v/(v*high>=0?high:-low)));
    };
  }
  const horizontal=axis(x,y,l,r),vertical=axis(y,x,u,d);
  if(!horizontal||!vertical||[l,r].some(p=>Math.abs(vertical(p))>.36)||
    [u,d].some(p=>Math.abs(horizontal(p))>.36))return null;
  return p=>({x:horizontal(p),y:vertical(p)});
}

export function calibration(ui,reset){
  const box=ui.track.closest(".reactions");
  const start=box.querySelector(".calibrate"),clear=box.querySelector(".clear-fit");
  const dialog=document.createElement("dialog");
  dialog.className="kai-calibration";
  dialog.innerHTML=`<div class="aim" aria-hidden="true"></div>
    <div class="gaze-preview" hidden><canvas width="600" height="600"></canvas>
    <div class="targets" aria-label="Retry a position"><i hidden></i></div></div>
    <section><small></small><h2></h2><p></p><progress max="7" value="0"></progress>
    <footer><button type="button">Cancel</button><button type="button" hidden>Save</button></footer></section>`;
  document.body.append(dialog);
  const [cancel,save]=dialog.querySelectorAll("button");
  const aim=dialog.querySelector(".aim"),bar=dialog.querySelector("progress");
  const title=dialog.querySelector("h2"),hint=dialog.querySelector("p");
  const steps=[["center",50,50],["left",16,50],["right",84,50],["up",50,16],["down",50,84]];
  const preview=dialog.querySelector(".gaze-preview"),dot=preview.querySelector("i");
  const ctx=preview.querySelector("canvas").getContext("2d");
  let draft=null,index=0,drawn=0;
  const retries=steps.map(([label,x,y],i)=>{
    const b=document.createElement("button");
    b.type="button";b.textContent=label;b.setAttribute("aria-label","Retry "+label);
    b.style.left=x+"%";b.style.top=y+"%";
    b.onclick=()=>{index=i;prompt();};
    preview.querySelector(".targets").append(b);
    return b;
  });
  function clearMarker(){
    dot.hidden=true;
    for(const b of retries)b.classList.remove("current");
  }
  let key,map,points=[],samples=[],after=0,last=0;
  function buttons(){
    ui.mirror.disabled=!!map;
    clear.disabled=!map;
    start.disabled=!ui.track.checked;
    start.textContent=map?"Recalibrate gaze":"Calibrate gaze";
  }
  function load(){
    close();
    key="kai.gaze.v1."+screen.orientation?.angle+"."+(innerWidth>=innerHeight?"wide":"tall");
    map=null;
    try{map=fit(JSON.parse(localStorage.getItem(key)));}catch{}
    buttons();
  }
  function prompt(){
    reset();draft=null;preview.hidden=save.hidden=true;
    aim.hidden=bar.hidden=false;
    samples=[];bar.value=0;after=performance.now()+1200;
    const [label,x,y]=steps[index];
    aim.style.left=x+"%";aim.style.top=y+"%";
    dialog.querySelector("section").style.top=y>50?"6%":"62%";
    dialog.querySelector("small").textContent="GAZE   ·   "+(index+1)+" / 5";
    title.textContent=index?"Move "+label:"Sit at the center";
    hint.textContent="Gently wiggle one hand beside your face until the bar fills.";
  }
  start.onclick=()=>{
    points=[];index=0;
    dialog.showModal();prompt();
  };
  function close(){
    reset();draft=null;points=[];samples=[];dot.hidden=true;
    if(dialog.open)dialog.close();
  }
  function review(){
    draft=fit(points);
    aim.hidden=bar.hidden=true;
    clearMarker();
    preview.hidden=save.hidden=false;
    save.disabled=!draft;
    dialog.querySelector("section").style.top="58%";
    dialog.querySelector("small").textContent="GAZE   ·   REVIEW";
    title.textContent=draft?"Check Kai’s gaze":"Check your positions";
    hint.textContent=draft?"Move left and right. Tap a position to retry, or save on this display.":
      "The readings overlap or drift off axis. Tap a position to retry.";
    retries.forEach((b,i)=>{
      const p=points[i],c=points[0];
      const weak=i>0&&Math.hypot(p.x-c.x,p.y-c.y)<.12;
      const label=steps[i][0];
      b.textContent=label[0].toUpperCase()+label.slice(1)+(weak?" !":"");
      b.classList.toggle("weak",weak);
    });
  }
  cancel.onclick=close;
  dialog.oncancel=e=>{e.preventDefault();close();};
  document.addEventListener("visibilitychange",()=>{if(document.hidden)close();});
  window.addEventListener("blur",()=>{if(dialog.open)close();});
  clear.onclick=()=>{
    try{localStorage.removeItem(key);}catch{}
    reset();map=null;buttons();
  };
  save.onclick=()=>{
    if(!draft||preview.hidden)return;
    try{localStorage.setItem(key,JSON.stringify(points));}
    catch{hint.textContent="Storage unavailable. Your previous settings are unchanged.";return;}
    map=draft;buttons();close();
  };
  ui.track.addEventListener("change",buttons);
  screen.orientation?.addEventListener("change",load);
  matchMedia("(orientation: portrait)").addEventListener("change",load);
  load();
  return {
    get active(){return dialog.open;},
    draw(canvas,now){
      if(!dialog.open||preview.hidden||now-drawn<40)return;
      drawn=now;
      const side=Math.min(canvas.width,canvas.height*.6);
      ctx.drawImage(canvas,(canvas.width-side)/2,0,side,side,0,0,600,600);
      if(now-last>500)clearMarker();
    },
    pause(){
      if(!dialog.open)return;
      if(!preview.hidden){clearMarker();return;}
      samples=[];bar.value=0;
      hint.textContent="Waiting for camera and idle PC. Keep motion enabled.";
    },
    apply(data,now){
      if(!dialog.open)return map&&valid(data)?{state:data.state,...map(data)}:data;
      if(!preview.hidden){
        if(!draft||data.state!=="moving"||!valid(data))return null;
        const p=draft(data);
        const x=50+p.x*44,y=50+p.y*44;
        const hit=steps.findIndex(([,cx,cy])=>Math.abs(cx-x)<15&&Math.abs(cy-y)<9);
        retries.forEach((b,i)=>b.classList.toggle("current",hit===i));
        last=now;dot.hidden=hit!==-1;
        dot.style.left=x+"%";dot.style.top=y+"%";
        return {state:"moving",...p};
      }
      if(now<after)return null;
      if(now-last>600){samples=[];bar.value=0;}
      if(data.state!=="moving"||!valid(data)){
        hint.textContent="Gently move one hand beside your face.";
        return null;
      }
      last=now;samples.push({x:data.x,y:data.y});
      if(samples.length>7)samples.shift();
      bar.value=samples.length;
      const point=stablePoint(samples);
      if(!point){
        hint.textContent=samples.length<7?"Keep the movement small.":"Move more slowly in one spot.";
        return null;
      }
      points[index]=point;
      if(points.length<5){index++;prompt();}
      else review();
      return null;
    },
    get fitted(){return !!(dialog.open?draft:map);}
  };
}
