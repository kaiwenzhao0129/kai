// A sample covers consecutive displayed animation callbacks, including stalls.
// These are browser timings, not GPU counters or physical presentation times.
export function makeSample(mode, size) {
  let start, last, warm, draws;
  const frames = [], builds = [];
  return {
    rebuild(ms) { if (start !== undefined) builds.push(ms); },
    tick(now, glFrames) {
      warm ??= now;
      if (now - warm < 5000) return { warm: true, left: Math.ceil((5000-now+warm)/1000) };
      if (start === undefined) {
        start = last = now;
        draws = glFrames;
      } else if (now > last) {
        frames.push(now - last);
        last = now;
      }
      const elapsed = last - start;
      if (elapsed < 60000) return { left: Math.ceil((60000-elapsed)/1000) };
      frames.sort((a,b) => a-b);
      const percentile = p => frames[Math.ceil(p*frames.length)-1];
      return { result: {
        mode, size, elapsed, frames: frames.length, fps: frames.length*1000/elapsed,
        median: percentile(.5), p95: percentile(.95), worst: frames.at(-1),
        long: frames.filter(ms => ms > 50).length, draws: glFrames - draws,
        rebuilds: builds.length, maxRebuild: builds.length ? Math.max(...builds) : null,
      }};
    },
  };
}

export function mountSample(box, labels, avatar, view) {
  const section = document.createElement("details");
  section.className = "kai-sample";
  section.innerHTML = `<style>
.kai-sample {border-top:1px solid #ffffff30;margin-top:12px;padding-top:8px}
.kai-sample summary {font-weight:600;padding:12px 0;cursor:pointer;color:#cbebdf}
.kai-sample p {font-size:13px;line-height:1.45;margin:0 0 10px;color:#cee2db}
.kai-sample button {width:100%;border:1px solid #a1e4cd;border-radius:12px;color:#b8f9de}
.kai-sample table {width:100%;font:12px system-ui;font-variant-numeric:tabular-nums;text-align:right;color:inherit;margin-top:8px}
.kai-sample :is(th,td) {padding:6px 0}
.kai-sample tr>*:first-child {text-align:left}
.kai-sample small {display:block;font-size:12px;color:#c0ded5;margin-top:8px}
</style><summary>Measure smoothness</summary>
<p role="status">Stay in one view for a 5-second warm-up and a 60-second test. Results stay in this tab.</p>
<button type="button">Test this view</button>
<div></div>`;
  box.append(section);
  const message=section.querySelector("p"), button=section.querySelector("button");
  const output=section.querySelector("div");
  let sample=null, size, model, mode, scene;
  const results=new Map();
  function finish(text) {
    sample=null;
    model=null;
    button.textContent="Test this view";
    message.textContent=text;
  }
  const cancel=()=>{if(sample) finish("Stopped. Keep the same view, stage size and room for the full test.");};
  button.onclick=()=>{
    if(sample){finish("Test cancelled.");return;}
    if(view.state.split || view.state.active!==view.state.mode || document.hidden){
      finish("End comparison and let the current action finish first.");return;
    }
    mode=view.state.mode;
    model=avatar.vrm;
    scene=window.KaiCanvas?.scene;
    const gl=avatar.renderer.domElement;
    size=gl.width+" × "+gl.height;
    button.textContent="Stop test";
    sample=makeSample(mode,size);
    message.textContent="Warming up…";
  };
  document.addEventListener("visibilitychange",cancel);
  window.addEventListener("resize",cancel);
  window.addEventListener("kai-scene",cancel);
  avatar.wardrobe.addEventListener("layerchange",cancel);
  function tick(now,active,split,ready) {
    if(!sample)return;
    const gl=avatar.renderer.domElement;
    const current=gl.width+" × "+gl.height;
    if(split || active!==mode || document.hidden || model!==avatar.vrm ||
      scene!==window.KaiCanvas?.scene || (size && size!==current)) return cancel();
    if(!ready)return;
    const step=sample.tick(now,avatar.renderer.info.render.frame);
    if(!step.result){
      const text=labels[mode]+(step.warm?" warming up · ":" · ")+step.left+" s left";
      if(message.textContent!==text)message.textContent=text;
      return;
    }
    const r=step.result;
    if([...results.values()].some(row=>row.size!==size))results.clear();
    results.set(mode,r);
    finish(labels[mode]+" complete. Select another view to compare.");
    output.innerHTML=`<table aria-label="Frame timing results"><thead><tr><th>View</th><th>FPS</th><th>Median</th><th>P95</th><th>Slow</th></tr></thead><tbody>${
      [...results.values()].map(v=>`<tr><td>${labels[v.mode]}</td><td>${v.fps.toFixed(1)}</td><td>${v.median.toFixed(1)}</td><td>${v.p95.toFixed(1)}</td><td>${v.long}</td></tr>`).join("")
    }</tbody></table><small>${size} stage · Times in ms. P95 covers 95% of frames. Slow counts frames over 50 ms.</small>
    <small>Last run · ${r.draws} WebGL draws${r.rebuilds?" · slowest 2D rebuild "+r.maxRebuild.toFixed(0)+" ms":""}</small>`;
    section.dispatchEvent(new CustomEvent("kai-sample-complete",{detail:r}));
  }
  return {tick,cancel,rebuild(ms){sample?.rebuild(ms);}};
}
