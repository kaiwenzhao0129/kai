// One profile per browser origin. Never accept chat text, arbitrary labels or identities.
import {period} from "./day-routines.js";
export const memoryKey="kai.puppet.familiarity.v1";
const bands=["morning","afternoon","evening","night"];
const choices=["tea","book","phone","windowLook","stretch","hairTuck","sleepyRub"];
const size=2+bands.length*choices.length;
const empty=()=>({last:0,hello:0,day:0,scores:Array(size).fill(0)});
const minute=()=>Math.floor(Date.now()/60000);
function style(d,hour){
  if(!d?.scores.some(Boolean))return;
  const [pat,chat]=d.scores;
  const band=period(hour);
  if(band==="night")return "softSmile";
  if(pat>=4&&pat>chat){
    if(band==="morning"&&pat>=9)return "welcome";
    if(band==="afternoon")return "grateful";
    return "heartfelt";
  }
  if(chat>=4)return band==="afternoon"?"leftWave":"hello";
  return "softSmile";
}
export function familiarity(storage=()=>localStorage,clock=minute){
  let data=null,arrival=false,failed=false;
  let shared=null,listener=null,opening=true;
  const opened=clock();
  const profile=d=>shared?{...d,scores:shared}:d;
  const recent=new Map();
  function read(){
    const raw=storage().getItem(memoryKey);
    if(raw===null)return null;
    if(raw.length>512)throw Error();
    const {last,hello,day,scores}=JSON.parse(raw);
    if(![last,hello,day].every(n=>Number.isSafeInteger(n)&&n>=0)||
       !Array.isArray(scores)||scores.length!==size||
       !scores.every(n=>Number.isInteger(n)&&n>=0&&n<=12))throw Error();
    return {last,hello,day,scores};
  }
  function age(d,now){
    const day=Math.floor(now/1440);
    if(d.last>now||d.hello>now||d.day>day||now-Math.max(d.last,d.hello)>=14*1440)return empty();
    const decay=day-d.day;
    if(decay)d.scores=d.scores.map(n=>Math.max(0,n-decay));
    d.day=day;
    return d;
  }
  function write(d){
    storage().setItem(memoryKey,JSON.stringify(d));
    data=d;failed=false;
  }
  function disable(){data=null;arrival=false;failed=true;}
  function reload(first=false){
    arrival=false;recent.clear();
    try{
      const d=read(),now=clock();
      data=d&&age(d,now);failed=false;
      if(d&&JSON.stringify(data)!==storage().getItem(memoryKey))write(data);
      arrival=!!(first&&data&&profile(data).scores.some(Boolean)&&now-Math.max(data.last,data.hello)>=20);
    }catch{disable();}
  }
  reload(true);
  return {
    get enabled(){return !!data;},get failed(){return failed;},
    get pending(){return arrival;},
    resume(){
      if(data)reload(true);
      return arrival;
    },
    reload:()=>reload(),dismiss(){arrival=false;opening=false;},
    onLearn(callback){listener=callback;},
    shared(scores,initial=false){
      shared=scores;
      if(initial&&opening&&data&&clock()===opened&&scores?.some(Boolean)&&clock()-Math.max(data.last,data.hello)>=20)arrival=true;
      if(scores)opening=false;
    },
    enable(on){
      shared=null;opening=false;
      arrival=false;recent.clear();
      try{
        if(on)write(empty());
        else{storage().removeItem(memoryKey);data=null;failed=false;}
      }catch{disable();}
    },
    learn(kind,hour){
      if(!data)return;
      const band=bands.indexOf(period(hour)),item=choices.indexOf(kind);
      const index=kind==="pat"?0:kind==="chat"?1:
        band>=0&&item>=0?2+band*choices.length+item:-1;
      if(index<0)return;
      opening=false;
      arrival=false;
      const now=clock();
      if(now-(recent.get(index)??-Infinity)<2)return;
      try{
        const source=read();
        if(!source){reload();return;}
        const d=age(source,now);
        d.last=now;d.day=Math.floor(now/1440);
        d.scores[index]=Math.min(12,d.scores[index]+3);
        write(d);recent.set(index,now);
        listener?.(index);
      }catch{disable();}
    },
    preview(hour){
      return data?style(profile(age({...data},clock())),hour)??"softSmile":undefined;
    },
    greeting(hour){
      if(!arrival)return;
      opening=false;
      arrival=false;
      try{
        const now=clock(),source=read();
        if(!source){reload();return;}
        const d=age(source,now);
        if(now-Math.max(d.last,d.hello)<20)return;
        const name=style(profile(d),hour);
        if(!name)return;
        d.hello=now;write(d);
        return name;
      }catch{disable();}
    },
    favorite(band){
      if(!data||!bands.includes(band))return;
      const current=profile(age({...data},clock()));
      const start=2+bands.indexOf(band)*choices.length;
      const scores=current.scores.slice(start,start+choices.length);
      const best=Math.max(...scores);
      if(best>=4&&scores.indexOf(best)===scores.lastIndexOf(best))return choices[scores.indexOf(best)];
    }
  };
}
