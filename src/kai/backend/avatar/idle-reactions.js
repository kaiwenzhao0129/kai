const upbeat = ["softSmile","nod","curious","glance"];
const subdued = ["sigh","glance"];
const pools = {
  neutral:["glance","curious","nod","sigh","softSmile"],
  happy:upbeat, excited:upbeat, relaxed:upbeat,
  sad:subdued, angry:subdued, annoyed:subdued, concerned:subdued,
  confused:["curious","glance"], surprised:["glance","curious"]
};

export function chooseIdle(emotion="neutral", recent=[], rng=Math.random) {
  const key=typeof emotion==="string"?emotion.trim().toLowerCase():"neutral";
  const pool=Object.hasOwn(pools,key)?pools[key]:pools.neutral;
  const r=rng(), chance=pool===subdued ? .64 : .85;
  if(!Number.isFinite(r)||r<0||r>=chance)return null;
  const last=recent.slice(-2);
  let choices=pool.filter(name=>!last.includes(name));
  if(!choices.length)choices=pool.filter(name=>name!==last.at(-1));
  return choices[Math.floor(r/chance*choices.length)]??null;
}

export function softSmile(t){
  if(!(t>0&&t<1))return {smile:0,tilt:0,y:0,blush:0};
  const pulse=power=>Math.sin(Math.PI*t**power)**2;
  // Lips first, then posture and cheek colour. Coordinates are stage fractions.
  return {smile:.92*pulse(.84),tilt:.026*pulse(1.08),y:.005*pulse(1.12),blush:.24*pulse(1.25)};
}
