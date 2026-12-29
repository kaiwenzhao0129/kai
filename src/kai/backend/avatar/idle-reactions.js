const upbeat = ["softSmile","nod","curious","glance"];
const subdued = ["sigh","glance"];
const pools = {
  neutral:["glance","curious","nod","sigh","softSmile"],
  happy:upbeat, excited:upbeat, relaxed:upbeat,
  sad:subdued, angry:subdued, annoyed:subdued, concerned:subdued,
  confused:["curious","glance"], surprised:["glance","curious"]
};

// Relative weights, sampled only when the next idle beat is due.
const morning={glance:3,curious:5,nod:2,sigh:1,softSmile:2};
const day={glance:3,curious:3,nod:2,sigh:1,softSmile:2};
const evening={glance:3,curious:1,nod:1,sigh:2,softSmile:4};
const night={glance:3,curious:1,nod:1,sigh:4,softSmile:3};

export function chooseIdle(emotion="neutral", recent=[], rng=Math.random, context={}) {
  const key=typeof emotion==="string"?emotion.trim().toLowerCase():"neutral";
  const pool=Object.hasOwn(pools,key)?pools[key]:pools.neutral;
  const {hour,idle=0,warm=false,playful=true,sleepy=true}=context;
  const h=Number.isInteger(hour)&&hour>=0&&hour<24?hour:12;
  const weights=h<6||h>=22?night:h<12?morning:h<18?day:evening;
  const r=rng(), chance=pool===subdued ? .64 : weights===night ? .66 : .82;
  if(!Number.isFinite(r)||r<0||r>=chance)return null;
  const options=pool.map(name=>[name,weights[name]+(warm&&name==="softSmile"?4:0)]);
  if(pool===upbeat||key==="neutral"){
    if(warm){
      if(playful&&weights!==night){
        options.push(["wink",1.5]);
        if(weights===day && (key==="happy"||key==="excited"))options.push(["giggle",1]);
      }
    }else if(sleepy&&Number.isFinite(idle)&&idle>=45&&key!=="excited"){
      if(weights===night||weights===evening)options.push(["yawn",weights===night?2:1]);
      if(weights===night&&idle>=90)options.push(["doze",1.5]);
    }
  }
  // Share the normal idle slot and its probability of doing nothing.
  // Keep drowsy poses together so they share the existing sleep cooldown.
  if(!warm&&Number.isFinite(idle)&&["neutral","happy","relaxed"].includes(key)){
    const room=context.room;
    if(room){
      const available=name=>room.now>=(room.ready[name]??0);
      if(room.window&&idle>=32&&available("windowLook"))options.push(["windowLook",2]);
      if(room.props){
        if(idle>=48&&available("tea"))options.push(["tea",weights===morning?3:1.8]);
        if(idle>=75&&available("book"))options.push(["book",weights===evening?4:2]);
        if(idle>=60&&weights!==night&&available("phone"))options.push(["phone",1.6]);
      }
    }
    if(context.tuck&&idle>=25)options.unshift(["hairTuck",1.6]);
    if(context.stretch&&idle>=55)
      options.unshift(["stretch",weights===morning||weights===evening?2.2:1]);
    if(context.rub&&sleepy&&idle>=65&&weights===night&&key!=="happy")
      options.unshift(["sleepyRub",3]);
  }
  const last=recent.slice(-2);
  let choices=options.filter(([name])=>!last.includes(name));
  if(!choices.length)choices=options.filter(([name])=>name!==last.at(-1));
  let pick=r/chance*choices.reduce((sum,[,weight])=>sum+weight,0);
  for(const [name,weight] of choices){
    pick-=weight;
    if(pick<0)return name;
  }
  return null;
}

export function softSmile(t){
  if(!(t>0&&t<1))return {smile:0,tilt:0,y:0,blush:0};
  const pulse=power=>Math.sin(Math.PI*t**power)**2;
  // Lips first, then posture and cheek colour. Coordinates are stage fractions.
  return {smile:.92*pulse(.84),tilt:.026*pulse(1.08),y:.005*pulse(1.12),blush:.24*pulse(1.25)};
}
