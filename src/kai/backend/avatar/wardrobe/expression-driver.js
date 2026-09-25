// Module 35 · Companion — Mood + idle driver (reference implementation).
//
// Why continuity works: every timer (blink, breathing phase) and the mood target
// live HERE, not on the VRM. The driver re-reads `wardrobe.vrm` each frame, so a
// swap just changes what it writes into. On `vrmchange` it snaps weights to their
// targets so the new avatar appears already mid-smirk rather than easing in.
//
// If Kai already has its own emotion system, keep it — just (1) read `wardrobe.vrm`
// every frame and (2) on `vrmchange`, write your current weights without lerping.

import { DEFAULT_MOODS } from './catalog.js';

export class ExpressionDriver extends EventTarget {
  constructor(wardrobe, { moods = DEFAULT_MOODS, easing = 8, breathing = true } = {}) {
    super();
    this.wardrobe = wardrobe;
    this.moods = moods;
    this.easing = easing;
    this.breathing = breathing;

    this.mood = 'neutral';
    this.intensity = 1;
    this._current = {};     // expressionName → weight actually applied
    this._t = 0;            // breathing phase
    this._blinkIn = 2 + Math.random() * 3;
    this._blinkT = -1;      // ≥0 while a blink is in progress

    wardrobe.addEventListener('vrmchange', () => this.snap());
  }

  setMood(mood, intensity = 1) {
    if (!this.moods[mood] && !this._charMoods()?.[mood]) {
      console.warn(`[ExpressionDriver] unknown mood "${mood}"`);
      return;
    }
    this.mood = mood;
    this.intensity = intensity;
    this.dispatchEvent(new CustomEvent('moodchange', { detail: { mood, intensity } }));
  }

  /** Jump straight to target weights on the current VRM (called on swap). */
  snap() {
    const target = this._target();
    this._current = { ...target };
    this._write(this.wardrobe.vrm, target);
  }

  update(delta) {
    const vrm = this.wardrobe.vrm;
    this._t += delta;
    if (!vrm) return;

    // ease mood weights
    const target = this._target();
    const k = 1 - Math.exp(-this.easing * delta);
    for (const name of new Set([...Object.keys(this._current), ...Object.keys(target)])) {
      const cur = this._current[name] ?? 0;
      const next = cur + ((target[name] ?? 0) - cur) * k;
      if (next < 1e-3 && !target[name]) delete this._current[name];
      else this._current[name] = next;
    }
    const out = { ...this._current };

    // blink (layered on top of mood; suppressed when the mood already closes the eyes)
    this._blinkIn -= delta;
    if (this._blinkIn <= 0 && this._blinkT < 0) this._blinkT = 0;
    if (this._blinkT >= 0) {
      this._blinkT += delta;
      const b = Math.sin(Math.min(this._blinkT / 0.16, 1) * Math.PI);
      out.blink = Math.max(out.blink ?? 0, b);
      if (this._blinkT >= 0.16) { this._blinkT = -1; this._blinkIn = 2 + Math.random() * 4; }
    }
    this._write(vrm, out);

    // breathing + tiny head drift on normalized bones (phase persists across swaps)
    if (this.breathing && vrm.humanoid) {
      const chest = vrm.humanoid.getNormalizedBoneNode('chest') ?? vrm.humanoid.getNormalizedBoneNode('spine');
      if (chest) chest.rotation.x = Math.sin(this._t * 1.6) * 0.015;
      const neck = vrm.humanoid.getNormalizedBoneNode('neck');
      if (neck) {
        neck.rotation.y = Math.sin(this._t * 0.37) * 0.04;
        neck.rotation.z = Math.sin(this._t * 0.23 + 1) * 0.02;
      }
    }
  }

  _charMoods() {
    const w = this.wardrobe;
    const id = w.characterId ?? w._pending?.characterId;
    return w.catalog.characters[id]?.moods;
  }

  /** Character-specific mapping if the model actually has those expressions, else the default. */
  _target() {
    const em = this.wardrobe.vrm?.expressionManager;
    const custom = this._charMoods()?.[this.mood];
    let map = this.moods[this.mood] ?? {};
    if (custom && em && Object.keys(custom).some((n) => em.getExpression(n))) map = custom;
    const out = {};
    for (const [n, w] of Object.entries(map)) out[n] = w * this.intensity;
    return out;
  }

  _write(vrm, weights) {
    const em = vrm?.expressionManager;
    if (!em) return;
    for (const exp of em.expressions) {
      const name = exp.expressionName;
      // don't stomp expressions we don't manage (e.g. lip-sync visemes aa/ih/ou/ee/oh, lookAt)
      if (/^(aa|ih|ou|ee|oh|look(Up|Down|Left|Right))$/.test(name)) continue;
      em.setValue(name, weights[name] ?? 0);
    }
  }
}
