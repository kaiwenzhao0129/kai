// Coordinates are relative to the camera. Mirror once into the viewer's space.
export function directionInput(){
  let point=null, last=-Infinity, next=0, pending=null;
  function report(ui,text,active=false){
    if(ui.note.textContent!==text)ui.note.textContent=text;
    const indicator=document.getElementById("camera-indicator");
    if(indicator&&indicator.hasAttribute("data-following")!==active)
      indicator.toggleAttribute("data-following",active);
  }
  function accept(data,now,mirror=true){
    if(data.state!=="moving"||![data.x,data.y].every(v=>Number.isFinite(v)&&Math.abs(v)<=1))return;
    const x=mirror?-data.x:data.x, y=data.y;
    if(!point||Math.hypot(point.x-x,point.y-y)>.06)point={x,y};
    last=now;
  }
  function reset(){
    pending?.abort();pending=null;
    point=null;last=-Infinity;next=0;
  }
  function tick(enabled,now,ui){
    if(!enabled){
      reset();
      ui.calibration?.pause();
      report(ui,!ui.track.checked?"Off":window.KaiWorkloadBusy!==false?
        "Waiting for idle PC":window.KaiCameraState!=="ready"?"Waiting for camera":"Paused");
      return null;
    }
    if(!pending&&now>=next){
      const controller=new AbortController();
      pending=controller;
      next=now+180;
      const timer=setTimeout(()=>controller.abort(),1200);
      fetch("/vision/camera/direction",{
        method:"POST",headers:{"X-Kai-Attention":"motion"},
        cache:"no-store",signal:controller.signal
      }).then(r=>r.ok?r.json():null).then(data=>{
        if(controller!==pending)return;
        if(!data||!["waiting","moving"].includes(data.state))throw Error();
        report(ui,"Following motion",true);
        if(performance.now()-now<450){
          const sample=ui.calibration?ui.calibration.apply(data,now):data;
          if(sample)accept(sample,now,!ui.calibration?.fitted&&ui.mirror.checked);
        }
      }).catch(()=>{
        if(pending!==controller)return;
        point=null; next=performance.now()+3000;
        ui.calibration?.pause();
        report(ui,"Waiting for camera or idle PC");
      }).finally(()=>{
        clearTimeout(timer);
        if(controller===pending)pending=null;
      });
    }
    return value(now);
  }
  function value(now){
    if(now-last>500)point=null;
    return point;
  }
  return {tick,reset,accept,value};
}
