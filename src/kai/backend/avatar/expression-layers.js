const clamp=x=>Math.min(1,Math.max(0,x));
const ease=x=>{const u=clamp(x);return u*u*(3-2*u);};

// Locate the gap between eyelids and lips using each outfit's own tiles.
// An open vowel can also move the jaw and cheeks, so use its centre.
export function faceBoundary({blink,aa,oh}) {
  const mouth=aa||oh;
  if(!blink||!mouth)return null;
  const lid=blink.t+blink.tile.height;
  const centre=mouth.t+mouth.tile.height*.5;
  if(centre<=lid||centre-lid>blink.tile.width)return null;
  return Math.round(lid+.24*(centre-lid));
}

export function expressionLayers(){
  let joyTime=0,smile=0,wasHappy=false,restore=1;
  return (a,cue,elapsed,express,animate)=>{
    const dt=Number.isFinite(elapsed)?Math.min(.1,Math.max(0,elapsed)):0;
    const talking=a.currentActivity==="speaking"||Object.values(a.visemeCurrent).some(v=>v>.02);
    const happy=a.currentEmotion==="happy";
    if(!happy)joyTime=0;
    else if(!animate||elapsed>.25||talking)joyTime=2;
    else joyTime=wasHappy?joyTime+dt:0;
    wasHappy=happy;
    // A brief delighted squint opens into a sustained, closed-mouth smile.
    const joy=a.exprCurrent.happy||0;
    const peak=happy?1-ease((joyTime-.52)/.19):0;
    const wink=clamp(cue.blinkLeft*express);
    const eyes=clamp(Math.max(joy*peak,cue.happy*express))*(1-wink);
    const laugh=clamp(Math.max(joy*peak,cue.laugh*express));
    const target=clamp(Math.max(joy,cue.smile*express,cue.happy*express));
    smile+= (target-smile)*(-Math.expm1(-dt*(target>smile?18:9)));
    const vowel=clamp(Math.max(cue.aa,cue.oh)*express);
    // Voice owns the lower face, including the silences between syllables.
    restore=talking?0:Math.min(1,restore+dt/.11);
    const mouth=ease(restore)*(1-vowel);
    const blink=Math.max((cue.naturalBlink??a.blinkWeight)*(1-ease(wink*5)),
      a._squint||0,cue.blink*express);
    return {talking,eyes,wink,blink:clamp(blink)*(1-eyes),mouth,
      open:laugh*mouth,smile:smile*(1-laugh)*mouth};
  };
}

// Pass through a true half-closed lid. Keep crossfades short so two lash
// lines don't hang in view during slower reactions such as a yawn.
export function lids(closure,half){
  return half ? [ease((closure-.17)/.17),ease((closure-.64)/.17)]
    : [0,ease((closure-.37)/.26)];
}

export function drawMood(ctx,{tile,l,t},boundary,upper,lower){
  const draw=(y,h,weight)=>{
    if(h<=0||weight<=.01)return;
    ctx.globalAlpha=clamp(weight);
    ctx.drawImage(tile,0,y,tile.width,h,l,t+y,tile.width,h);
  };
  if(boundary===null){
    draw(0,tile.height,Math.min(upper,lower));
    return;
  }
  const split=Math.max(0,Math.min(tile.height,boundary-t));
  draw(0,split,upper);
  draw(split,tile.height-split,lower);
}
