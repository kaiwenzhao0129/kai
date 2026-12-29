// Keep the avatar's blink cadence and closing stroke. Only reshape recovery
// from an observed peak, so a dropped frame can never create another blink.
const smooth=t=>{
  const u=Math.min(1,Math.max(0,t));
  return u*u*(3-2*u);
};

export function eyeActing(random=Math.random,hour=()=>new Date().getHours()){
  let previous="idle",age=Infinity,duration=0,hold=0,sleepy=false;
  let side=-1,looking=false,head=0;
  return (a,dt,{enabled,activity,look,idle,ownsLids=false})=>{
    const raw=Number.isFinite(a.blinkWeight)?Math.max(0,Math.min(1,a.blinkWeight)):0;
    const peak=a.blinkPhase==="opening"&&previous!=="opening";
    previous=a.blinkPhase;
    if(!enabled||!Number.isFinite(dt)||dt<0||dt>.25){
      age=Infinity;head=0;looking=sleepy=false;
      return {blink:ownsLids?0:raw,eyes:0,pitch:0,head:0};
    }
    const step=Math.min(.1,dt);
    const calm=activity==="idle"&&["neutral","relaxed"].includes(a.currentEmotion);
    if(peak&&raw>.95){
      const h=hour();
      sleepy=calm&&idle>=45&&(h>=22||h<6);
      hold=sleepy ? .05 : .016;
      duration=sleepy ? .17+.045*random() : calm ? .115+.04*random() : .075+.025*random();
      age=0;
    }else age+=step;
    if(!calm&&sleepy){sleepy=false;age=Infinity;}
    let blink=raw;
    if(age<hold+duration){
      blink=1-smooth((age-hold)/duration);
    }else if(a.blinkPhase==="opening"&&Number.isFinite(age))blink=0;
    // Briefly linger on the real half-lid tile, never force a second closure.
    if(sleepy&&age<1.15){
      blink=Math.max(blink,.38*(1-smooth((age-.88)/.27)));
    }
    if(a.blinkPhase==="closing"){age=Infinity;sleepy=false;blink=raw;}

    // Follow the existing thinking cue. Eyes move first and release first.
    const thinking=activity==="thinking"&&look>0;
    if(thinking&&!looking)side=random()<.5?-1:1;
    looking=thinking;
    const gaze=thinking?side*look:0;
    head+=(gaze-head)*-Math.expm1(-step/.115);
    if(Math.abs(head)<.0001)head=0;
    return {blink,eyes:.42*gaze,pitch:thinking ? .036*look : 0,head:.014*head};
  };
}
