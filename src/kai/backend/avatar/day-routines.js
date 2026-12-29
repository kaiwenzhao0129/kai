// First beat, follow-up. The player owns the clock and all cue cooldowns.
const pairs={
  morning:[["stretch","tea"],["windowLook","stretch"],["tea","softSmile"]],
  afternoon:[["hairTuck","book"],["phone","glance"],["book","sigh"]],
  evening:[["windowLook","sigh"],["tea","book"],["hairTuck","softSmile"]],
  night:[["sigh","doze"],["sleepyRub","sigh"],["yawn","hairTuck"]]
};
export function period(h){
  if(!Number.isInteger(h)||h<0||h>23)return null;
  return h<6||h>=22?"night":h<12?"morning":h<18?"afternoon":"evening";
}
export function planRoutine(band, idle, friendly, recent, last, available, rng,favorite){
  if(!band||idle<({morning:55,afternoon:75,evening:65,night:90})[band])return;
  const choices=pairs[band].filter(pair=>pair.every(n=>available(n)&&!recent.includes(n)));
  if(!choices.length)return;
  // After company, acknowledge the person before turning back to the room.
  if(friendly&&!recent.includes("softSmile")){
    const focus=choices.flat().find(n=>["tea","book","windowLook","hairTuck","sigh"].includes(n));
    if(focus&&last!=="softSmile")return ["softSmile",focus];
  }
  const varied=choices.filter(pair=>pair[0]!==last);
  const pool=varied.length?varied:choices;
  // One extra ticket, preserving the quiet slot and all eligibility rules.
  const preferred=pool.find(pair=>pair.includes(favorite));
  if(preferred)pool.push(preferred);
  const r=rng();
  if(r>=0&&r<.8)return pool[Math.floor(r/.8*pool.length)];
}
