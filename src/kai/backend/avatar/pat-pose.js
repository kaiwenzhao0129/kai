const clamp = (v, lo, hi) => (Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : 0);
const smooth = (x) => {
  const c = clamp(x, 0, 1);
  return c * c * (3 - 2 * c);
};
const bell = (t, a, p, b) => {
  if (t <= a || t >= b) return 0;
  return t < p ? smooth((t - a) / (p - a)) : 1 - smooth((t - p) / (b - p));
};

export function patPose(t, side = 0) {
  const time = Number.isFinite(t) ? t : 0;
  if (time <= 0 || time >= 1.65) {
    return { tilt: 0, y: 0, eyes: 0, blink: 0, smile: 0, blush: 0, heart: 0 };
  }
  const s = clamp(side, -1, 1);
  const ant = -0.15 * bell(time, 0, 0.08, 0.18);
  const lean = bell(time, 0.12, 0.48, 1.55);
  const press = Math.min(1, 0.9 * bell(time, 0.1, 0.42, 1.48) + 0.22 * bell(time, 0.56, 0.78, 1.25));
  return {
    tilt: clamp(0.07 * s * (ant + lean), -0.07, 0.07),
    y: clamp(0.018 * press, 0, 0.018),
    eyes: clamp(0.55 * s * bell(time, 0, 0.24, 1.45), -1, 1),
    blink: clamp(bell(time, 0.04, 0.22, 0.95), 0, 1),
    smile: clamp(0.85 * bell(time, 0.08, 0.38, 1.6), 0, 1),
    blush: 0.4 * bell(time, 0.18, 0.6, 1.65),
    heart: 0.76 * bell(time, 0.22, 0.55, 1.45)
  };
}

// Coordinates are in the cached portrait, before sway, tilt and zoom.
// A centre hit has side zero. Only null denotes a miss.
export function headSide(point, rect, width, height, matrix, eyes) {
  if (!matrix || !eyes || !(rect.width > 0 && rect.height > 0)) return null;
  const {a,b,c,d,e,f}=matrix, det=a*d-b*c;
  const x=(point.clientX-rect.left)*width/rect.width-e;
  const y=(point.clientY-rect.top)*height/rect.height-f;
  const span=eyes.tile.width;
  if (!(span>10 && span<width*.72 && Math.abs(det)>1e-6)) return null;
  const u=((x*d-y*c)/det-eyes.l)/span-.5;
  const v=((y*a-x*b)/det-eyes.t-eyes.tile.height*.5)/span;
  if (!((u/.86)**2+((v+.39)/.89)**2<=1)) return null;
  return clamp(u/.62,-1,1);
}
