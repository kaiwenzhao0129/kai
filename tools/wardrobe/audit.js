// Wardrobe audit - run in the browser console on the Kai page after a batch:
//   load this file, then `await __audit()` checks every set x variant and every
//   extra x variant (load errors, missing textures, pieces off the body, the full
//   body worn), and `__sheet(n)` shows page n of the contact sheets: each column
//   is the web framing on top and full body below. See CLAUDE.md, wardrobe.

// Wardrobe audit: every set x variant and every extra x variant, checked in
// numbers and rendered waist-up and full-body into contact sheets.
window.__audit = async function audit() {
  const a = window.KaiAvatar;
  const o = a.outfits;
  const THREE = a.camera.position.constructor; // Vector3
  const rows = [];
  const W = 150, H = 190;
  const shots = []; // {label, waist, full}

  // The two framings: the web page's own (head and shoulders, what the camera
  // starts at) and a full-body one for the device.
  const waist = { pos: a.camera.position.clone(), target: a.cameraTarget.clone(), fov: a.camera.fov };
  const full = { pos: new THREE(0, 0.78, 2.7), target: new THREE(0, 0.76, 0), fov: 30 };

  const size = new THREE();
  a.renderer.getSize ? null : null;

  function shoot(frame) {
    a.camera.position.copy(frame.pos);
    a.cameraTarget.copy(frame.target);
    a.camera.fov = frame.fov;
    a.camera.updateProjectionMatrix();
    a.camera.lookAt(frame.target);
    a.vrm?.update?.(0.016);
    a.renderer.render(a.scene, a.camera);
    const c = document.createElement('canvas');
    c.width = W; c.height = H;
    const src = a.renderer.domElement;
    // Centre-crop the stage to the thumbnail's aspect.
    const sa = src.width / src.height, ta = W / H;
    let sw = src.width, sh = src.height, sx = 0, sy = 0;
    if (sa > ta) { sw = sh * ta; sx = (src.width - sw) / 2; } else { sh = sw / ta; sy = (src.height - sh) / 2; }
    c.getContext('2d').drawImage(src, sx, sy, sw, sh, 0, 0, W, H);
    return c;
  }

  // Where the body is, to catch a piece that floats or sank.
  function bodyBox() {
    const box = new THREE.constructor === Function ? null : null;
    const b = { min: new THREE(1e9, 1e9, 1e9), max: new THREE(-1e9, -1e9, -1e9) };
    a.vrm.scene.traverse((m) => {
      if (!m.isSkinnedMesh || !m.visible || !/Manuka_body|Body/.test(m.name + (m.parent?.name || ''))) return;
      const p = m.geometry.attributes.position, v = new THREE();
      for (let i = 0; i < p.count; i += 11) {
        v.fromBufferAttribute(p, i); m.applyBoneTransform(i, v); v.applyMatrix4(m.matrixWorld);
        b.min.min(v); b.max.max(v);
      }
    });
    return b;
  }

  function wornReport(worn, body) {
    const issues = [];
    let meshes = 0, untextured = 0;
    for (const obj of worn?.meshes ?? []) {
      obj.traverse((m) => {
        if (!m.isMesh || !m.visible) return;
        meshes++;
        for (const mat of [m.material].flat()) {
          const img = mat?.map?.image;
          if (!mat?.map || !img || !(img.width > 0)) untextured++;
        }
        const p = m.geometry.attributes.position, v = new THREE();
        const lo = new THREE(1e9, 1e9, 1e9), hi = new THREE(-1e9, -1e9, -1e9);
        for (let i = 0; i < p.count; i += 13) {
          v.fromBufferAttribute(p, i);
          if (m.isSkinnedMesh) m.applyBoneTransform(i, v);
          v.applyMatrix4(m.matrixWorld);
          lo.min(v); hi.max(v);
        }
        const pad = 0.25;
        if (lo.y > body.max.y + pad || hi.y < body.min.y - pad || lo.x > body.max.x + pad || hi.x < body.min.x - pad) {
          issues.push(`${m.name} off the body (y ${lo.y.toFixed(2)}..${hi.y.toFixed(2)})`);
        }
        if (hi.y - lo.y > 3 || hi.x - lo.x > 3) issues.push(`${m.name} huge (${(hi.y - lo.y).toFixed(1)} m tall)`);
      });
    }
    if (untextured) issues.push(`${untextured} material(s) without a texture`);
    return { meshes, issues };
  }

  const errors = [];
  const onErr = (e) => errors.push(String(e?.message || e?.reason || e));
  window.addEventListener('error', onErr);
  window.addEventListener('unhandledrejection', onErr);

  for (const k of Object.keys(o.getState().extras || {})) o.takeOffExtra(k);

  // Sets, every variant, default parts.
  for (const [setId, set] of Object.entries(o.sets)) {
    const variants = setId === 'uniform' ? [null] : Object.keys(set.variants || {});
    for (const vid of variants) {
      errors.length = 0;
      let res = { meshes: 0, issues: [] };
      try {
        await o.select(setId, vid ?? undefined);
        await new Promise((r) => setTimeout(r, 60));
        const body = bodyBox();
        res = setId === 'uniform' ? { meshes: 0, issues: [] } : wornReport(o._worn, body);
        if (setId !== 'uniform' && !o._body) res.issues.push('full body not worn');
        const legs = body.min.y;
        if (legs > 0.15) res.issues.push(`body stops at y=${legs.toFixed(2)} (no legs?)`);
      } catch (e) { res.issues.push('select failed: ' + e.message); }
      if (errors.length) res.issues.push(...errors.map((e) => 'error: ' + e));
      const label = setId + (vid ? '/' + vid : '');
      rows.push({ label, meshes: res.meshes, issues: res.issues });
      shots.push({ label, waist: shoot(waist), full: shoot(full) });
    }
  }

  // Extras, each on the uniform... and on a bare set, one variant each plus all.
  await o.select('todaybikini');
  for (const [xid, x] of Object.entries(o.extras)) {
    for (const vid of Object.keys(x.variants || {})) {
      errors.length = 0;
      let res = { meshes: 0, issues: [] };
      try {
        for (const k of Object.keys(o.getState().extras || {})) o.takeOffExtra(k);
        await o.wearExtra(xid, vid);
        await new Promise((r) => setTimeout(r, 60));
        res = wornReport(o._extraOn.get(xid)?.worn, bodyBox());
      } catch (e) { res.issues.push('wear failed: ' + e.message); }
      if (errors.length) res.issues.push(...errors.map((e) => 'error: ' + e));
      const label = 'extra ' + xid + '/' + vid;
      rows.push({ label, meshes: res.meshes, issues: res.issues });
      shots.push({ label, waist: shoot(waist), full: shoot(full) });
    }
  }
  for (const k of Object.keys(o.getState().extras || {})) o.takeOffExtra(k);
  await o.select('uniform');
  shoot(waist);
  window.removeEventListener('error', onErr);
  window.removeEventListener('unhandledrejection', onErr);
  window.__shots = shots;
  window.__rows = rows;
  return rows;
};

// One page of the contact sheet, drawn over the whole window.
window.__sheet = function sheet(page, perPage = 10) {
  const shots = window.__shots.slice(page * perPage, (page + 1) * perPage);
  const W = 150, H = 190, cols = 10, pad = 4;
  const c = document.createElement('canvas');
  c.width = cols * (W + pad);
  c.height = 2 * (H + pad) + 34;
  const x = c.getContext('2d');
  x.fillStyle = '#ffffff'; x.fillRect(0, 0, c.width, c.height);
  x.font = '11px sans-serif'; x.fillStyle = '#111';
  shots.forEach((s, i) => {
    const X = i * (W + pad);
    x.drawImage(s.waist, X, 0);
    x.drawImage(s.full, X, H + pad);
    x.fillText(s.label.slice(0, 26), X + 2, 2 * (H + pad) + 14);
  });
  let el = document.getElementById('__sheet');
  if (!el) {
    el = document.createElement('img');
    el.id = '__sheet';
    el.style.cssText = 'position:fixed;left:0;top:0;width:100vw;height:auto;z-index:99999;background:#fff';
    document.body.append(el);
  }
  el.src = c.toDataURL();
  return `${shots.length} on page ${page} of ${Math.ceil(window.__shots.length / perPage)}`;
};
