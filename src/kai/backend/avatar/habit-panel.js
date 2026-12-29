import {period} from "./day-routines.js";
import {habitSync,linkKey} from "./habit-sync.js";
const hours={morning:8,afternoon:14,evening:19,night:23};
export function habitPanel(root,memory,player,cues,a,canPreview){
  const find=name=>root.querySelector("."+name);
  const remember=find("remember"),forget=find("forget"),note=find("memory-note");
  const choices=find("choices"),preview=find("try"),learned=find("learned");
  const connect=find("connect"),refresh=find("refresh"),erase=find("erase"),linkNote=find("link-note");
  const remote=habitSync(memory,sync);
  let clearing=false;
  let band=period(new Date().getHours()),playing=false,confirming=false,checkAt=0;
  const buttons=Object.keys(hours).map(key=>{
    const b=document.createElement("button");
    b.type="button";b.textContent=key[0].toUpperCase()+key.slice(1);
    b.onclick=()=>{cancel();band=key;sync();};
    find("bands").append(b);
    return b;
  });
  function cancel(){
    clearing=false;
    player.endPreview();playing=false;confirming=false;
  }
  function sync(){
    if(!memory.enabled){cancel();if(remote.linked)remote.stop();}
    remember.checked=memory.enabled;
    choices.hidden=!memory.enabled;
    forget.hidden=!memory.enabled&&!memory.failed;
    forget.textContent=confirming?"Confirm local deletion":"Forget local habits";
    connect.textContent=remote.linked?"Disconnect":"Connect";
    connect.disabled=remote.busy&&!remote.linked;
    refresh.disabled=remote.busy||!remote.linked;
    erase.hidden=!remote.linked;erase.disabled=remote.busy;
    erase.textContent=clearing?"Confirm shared deletion":"Clear shared habits";
    linkNote.textContent=clearing?"Disconnect everyone and erase shared counts? Local habits stay on each device.":remote.status;
    preview.textContent=playing?"Stop preview":"Preview greeting";
    const message=memory.failed?"Storage unavailable. Check site data to clear history.":
      confirming?"Tap again to clear this browser’s history for Kai’s habits.":
      playing?"Preview only · No changes saved":memory.enabled?(remote.linked?"On · "+remote.status:"On · This browser only"):"Off";
    if(note.textContent!==message)note.textContent=message;
    if(!memory.enabled)return;
    buttons.forEach((button,i)=>button.setAttribute("aria-pressed",String(Object.keys(hours)[i]===band)));
    const favorite=memory.favorite(band),name=memory.preview(hours[band]);
    const text=["Greeting · "+cues[name][0],favorite?"Favorite · "+cues[favorite][0]:"No favorite yet"].join("\n");
    learned.style.whiteSpace="pre-line";
    if(learned.textContent!==text)learned.textContent=text;
  }
  connect.onclick=()=>{cancel();if(remote.linked)remote.unlink();else void remote.run("join");sync();};
  refresh.onclick=()=>{cancel();void remote.run();sync();};
  erase.onclick=()=>{
    if(!clearing){cancel();clearing=true;sync();return;}
    clearing=false;void remote.run("reset");sync();
  };
  remember.onchange=()=>{const on=remember.checked;cancel();if(!on)remote.unlink();memory.enable(on);sync();};
  forget.onclick=()=>{
    if(!confirming){cancel();confirming=true;sync();return;}
    cancel();remote.unlink();memory.enable(false);sync();remember.focus();
  };
  preview.onclick=()=>{
    if(playing){cancel();sync();return;}
    confirming=false;
    const h=hours[band];
    playing=canPreview()&&player.preview(memory.preview(h),a.time,h,a.pointerGaze);
    sync();
    if(!playing)note.textContent="Wait for idle. Enable automatic reactions and motion, and turn off tracking.";
  };
  root.ontoggle=event=>{if(event.target!==root)return;if(!root.open)cancel();sync();};
  find("sharing").ontoggle=()=>{clearing=false;sync();};
  window.addEventListener("online",remote.wake);
  document.addEventListener("visibilitychange",remote.wake);
  window.addEventListener("storage",event=>{
    if(event.key===linkKey||event.key===null)remote.reload();
  });
  remote.reload();
  root.addEventListener("keydown",event=>{
    if(event.key!=="Escape")return;
    cancel();sync();root.open=false;root.querySelector("summary").focus();
  });
  function tick(){
    if(playing&&(!player.previewing||!canPreview())){cancel();sync();}
    if(root.open&&a.time>=checkAt){checkAt=a.time+5;sync();}
  }
  return {sync,tick};
}
