// Compact, device-local room information. No personal data or network requests.
export function timeZoneOrNull(value) {
  try { return new Intl.DateTimeFormat('en', { timeZone: value }).resolvedOptions().timeZone; }
  catch { return null; }
}

export function roomTimeZone() {
  let saved;
  try { saved = localStorage.getItem('kai.room-timezone'); } catch {}
  return timeZoneOrNull(saved || Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC') || 'UTC';
}

export function roomClock(now, timeZone, locale) {
  if (!timeZoneOrNull(timeZone) || !Number.isFinite(now.getTime())) return null;
  return {
    time: new Intl.DateTimeFormat(locale, { timeZone, hour: 'numeric', minute: '2-digit' }).format(now),
    date: new Intl.DateTimeFormat(locale, { timeZone, weekday: 'short', month: 'short', day: 'numeric' }).format(now),
  };
}

export function roomHour(now = new Date()) {
  return Number(new Intl.DateTimeFormat('en-GB', {
    timeZone: roomTimeZone(), hour: '2-digit', hourCycle: 'h23',
  }).format(now));
}

export function signalView(signal, now, ttl = 30000) {
  if (!signal || !Number.isFinite(signal.at)) return { state: 'unknown', text: 'Connection unknown' };
  if (!signal.connected) return { state: 'unavailable', text: 'Connection unavailable' };
  if (now < signal.at || now - signal.at > ttl) return { state: 'stale', text: 'Connection stale' };
  return { state: 'current', text: 'Connected' };
}

export function mountRoomInfo() {
  const byId = (id) => document.getElementById(id);
  const clock = byId('room-clock'), connection = byId('room-connection');
  if (!clock || !connection) return;
  const zone = byId('room-timezone'), showClock = byId('room-clock-enabled');
  const showConnection = byId('room-connection-enabled'), error = byId('room-info-note');
  let signal = null, timeZone = roomTimeZone();
  const read = (key, fallback) => {
    try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; }
  };
  const save = (key, value) => { try { localStorage.setItem(key, value); } catch {} };
  zone.value = timeZone;
  showClock.checked = read('kai.room-clock', 'on') === 'on';
  showConnection.checked = read('kai.room-connection', 'on') === 'on';
  save('kai.room-timezone', timeZone);
  function render() {
    const now = new Date(), formatted = roomClock(now, timeZone);
    clock.hidden = !showClock.checked;
    clock.dataset.state = formatted ? 'current' : 'unavailable';
    byId('room-time').textContent = formatted?.time || 'Time unavailable';
    byId('room-date').textContent = formatted?.date || '';
    byId('room-zone').textContent = timeZone.replaceAll('_', ' ');
    byId('room-time').dateTime = formatted ? now.toISOString() : '';
    const status = signalView(signal, performance.now());
    connection.hidden = !showConnection.checked;
    connection.dataset.state = status.state;
    connection.textContent = status.text;
    connection.title = status.text +
      (typeof location !== 'undefined' ? ' · ' + location.host : '') +
      (signal?.wallAt
      ? ' · signal ' + new Date(signal.wallAt).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
      : ' · no signal yet');
  }
  zone.addEventListener('change', () => {
    const valid = timeZoneOrNull(zone.value.trim());
    zone.setAttribute('aria-invalid', String(!valid));
    error.textContent = valid ? '' : 'Use an IANA time zone, for example America/Los_Angeles. The previous zone is still active.';
    if (!valid) return;
    timeZone = valid;
    zone.value = valid;
    save('kai.room-timezone', valid);
    render();
  });
  for (const [control, key] of [[showClock, 'kai.room-clock'], [showConnection, 'kai.room-connection']]) {
    control.addEventListener('change', () => { save(key, control.checked ? 'on' : 'off'); render(); });
  }
  window.addEventListener('kai-room-signal', (event) => {
    signal = { connected: event.detail?.connected === true,
      at: performance.now(), wallAt: Date.now() };
    render();
  });
  document.addEventListener('visibilitychange', render);
  render();
  setInterval(render, 1000);
}
