// Distances in portrait heights. Drive this from completed cues, never vowels.
const bound=(v,max)=>Number.isFinite(v)?Math.max(-max,Math.min(v,max)):0;
const still=()=>({headX:0,headY:0,shoulderX:0,shoulderY:0});

export function posture(){
  let pose=still();
  return (cue,elapsed)=>{
    const gain=bound(cue.motion,1.1);
    if(gain<=0||elapsed<0||elapsed>.25||!Number.isFinite(elapsed)){
      pose=still();
      return {...pose};
    }
    const {listen=0,think=0,beat=0,lean=0,settle=0,shift=0,
      roll=0,side=0,dip=0,accent=0}=cue;
    // The head follows a thinking glance and comes forward to listen.
    // Authored reactions carry their own direction and take precedence.
    const x=bound(side*.32+roll*.072+gain*(.009*think+.004*listen+
      .004*shift+.22*accent),.015);
    const y=bound(dip*.38+gain*(.004*listen-.005*Math.abs(think)-
      .004*lean+.008*beat+.003*settle),.009);
    // Exact response of two cascaded first-order filters for a held target.
    // Sampling at different frame rates preserves the head/shoulder delay.
    const dt=Math.min(.1,elapsed),a=.145,b=.30;
    const fast=Math.exp(-dt/a),slow=Math.exp(-dt/b);
    const echo=a/(b-a)*(slow-fast);
    function axis(head,shoulder,target){
      const delta=pose[head]-target;
      pose[shoulder]=pose[shoulder]*slow+.38*(target*(1-slow)+delta*echo);
      pose[head]=target+delta*fast;
    }
    axis("headX","shoulderX",x);
    axis("headY","shoulderY",y);
    return {...pose};
  };
}

// Coordinates relative to the head matrix. Each band shares both edge
// endpoints with its neighbor. The new displacement ends at the waist.
export function postureBands(h,t,chest,pose){
  const {headX,headY,shoulderX,shoulderY}=pose;
  const neck=Math.round(t-.03*h),shoulders=Math.round(t+.105*h);
  const waist=Math.round(t+.27*h);
  const dx=h*(shoulderX-headX),dy=h*(shoulderY-headY);
  return [
    [neck,0,0],
    [t,.20*dx,.20*dy-h*chest],
    [shoulders,dx,dy-.61*h*chest],
    [waist,-h*headX,-h*headY]
  ];
}
