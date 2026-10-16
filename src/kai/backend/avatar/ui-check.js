// Touchscreen acceptance guide. It observes nothing and sends nothing to Kai.
// Only explicit result taps and notes are saved in this browser's localStorage.
export const UI_CHECK_KEY = "kai.ui-check.v1";
export const UI_CHECK_RESULTS = ["pass", "issue", "unavailable", "skip"];

export const UI_CHECK_STEPS = [
  {
    id: "portrait", title: "Portrait home",
    action: "Turn the screen portrait. Close this menu and look at Kai and the home actions.",
    expect: "Kai's face and body stay in frame; main actions are touchable without page scrolling.",
  },
  {
    id: "landscape", title: "Landscape home",
    action: "Turn the screen landscape. Look at the same home view.",
    expect: "Kai remains centered and visible; actions fit without clipping or page scrolling.",
  },
  {
    id: "chat", title: "Chat and a fresh chat",
    action: "Open Talk, send a harmless typed test message, choose New chat, then return home.",
    expect: "The typed turn appears, New chat starts separately, and home is reachable. Do not put chat text in the note.",
  },
  {
    id: "menus", title: "Wardrobe and settings",
    action: "Open Wardrobe and Settings. Visit Look, Voice & view, Room, Kai, and UI check. Close and reopen.",
    expect: "Controls remain readable and touchable; choices stay set; Close and Escape return focus sensibly; Kai remains visible.",
  },
  {
    id: "touch", title: "Companion touch",
    action: "Try Pet, Feed, and Hug one at a time.",
    expect: "Each gives brief feedback and returns to a natural idle pose without a stuck prop.",
  },
  {
    id: "rest_quiet", title: "Rest and Quiet mode",
    action: "Start resting together, end it, then toggle Quiet mode on and back off.",
    expect: "The ongoing state and end action are clear; Quiet mode shows whether sound is paused or resumed.",
  },
  {
    id: "movement", title: "Movement and gestures",
    action: "Try Sit, Stand, Walk, Closer, Back, and Wave. Repeat after changing scenes.",
    expect: "Movement stays in frame, transitions settle, and Kai returns to idle without clipping.",
  },
  {
    id: "cup", title: "Cup sequence",
    action: "In Look, choose Pick up, wait for the grip, choose Drink, then Put down.",
    expect: "Mug moves from table to hand to mouth and back; hand releases it, table disappears, and idle pose looks natural.",
  },
  {
    id: "wave_with_cup", title: "Wave after pickup",
    action: "Choose Pick up, then Wave before choosing Put down. Repeat after reopening Wardrobe.",
    expect: "Kai puts the mug down before waving. No free-hand wave starts while the mug is held; table clears afterward.",
  },
  {
    id: "interrupt", title: "Interrupt and recover",
    action: "Interrupt a pickup or drink midway, then choose Stand and wait for idle.",
    expect: "No mug or table is stranded, queued gestures do not resume, and Kai stands naturally.",
  },
  {
    id: "status", title: "Device and connection",
    action: "Read the device label, connection time, and Room status. Check again if the service is offline.",
    expect: "Unknown, stale, failing, and unavailable readings are labeled honestly; old readings do not look fresh.",
  },
  {
    id: "voice", title: "Physical voice",
    action: "Only when ready, tap Listen yourself, speak a harmless phrase, hear playback, and interrupt it.",
    expect: "Listening, processing, speaking, interrupted, and permission/unavailable states are clear. The next turn speaks normally.",
  },
  {
    id: "camera", title: "Camera and privacy",
    action: "Read Camera status and privacy controls in Room. Do not turn the camera on for this check.",
    expect: "Camera off or unavailable is explicit. This guide never enables or captures the camera.",
  },
];

export function freshUiCheck(now = new Date().toISOString()) {
  return { version: 1, startedAt: now, finishedAt: null, index: 0, results: {} };
}

export function readUiCheck(storage, now = new Date().toISOString()) {
  let raw;
  try { raw = JSON.parse(storage.getItem(UI_CHECK_KEY) || "null"); } catch { raw = null; }
  if (!raw || raw.version !== 1 || !raw.results || typeof raw.results !== "object")
    return freshUiCheck(now);
  const results = {};
  for (const step of UI_CHECK_STEPS) {
    const item = raw.results[step.id];
    if (!item || typeof item !== "object") continue;
    results[step.id] = {
      status: UI_CHECK_RESULTS.includes(item.status) ? item.status : null,
      note: typeof item.note === "string" ? item.note.slice(0, 400) : "",
      checkedAt: typeof item.checkedAt === "string" ? item.checkedAt : null,
      viewport: item.viewport && Number.isFinite(item.viewport.width)
        && Number.isFinite(item.viewport.height) ? {
          width: item.viewport.width, height: item.viewport.height,
          orientation: item.viewport.orientation === "portrait" ? "portrait" : "landscape",
        } : null,
    };
  }
  return {
    version: 1,
    startedAt: typeof raw.startedAt === "string" ? raw.startedAt : now,
    finishedAt: typeof raw.finishedAt === "string" ? raw.finishedAt : null,
    index: Number.isInteger(raw.index)
      ? Math.max(0, Math.min(UI_CHECK_STEPS.length - 1, raw.index)) : 0,
    results,
  };
}

export function markUiCheck(state, stepId, status, note, when, viewport) {
  if (!UI_CHECK_STEPS.some((step) => step.id === stepId)) return state;
  if (status !== null && !UI_CHECK_RESULTS.includes(status)) return state;
  const previous = state.results[stepId] || {};
  return {
    ...state, finishedAt: null,
    results: { ...state.results, [stepId]: {
      status, note: String(note || "").slice(0, 400),
      checkedAt: status ? (when || previous.checkedAt) : null,
      viewport: status ? (viewport || previous.viewport) : null,
    } },
  };
}

export function uiCheckViewport(width, height) {
  return { width, height, orientation: height > width ? "portrait" : "landscape" };
}

export function uiCheckSummary(state) {
  const labels = { pass: "Pass", issue: "Issue found",
    unavailable: "Not available", skip: "Skip" };
  const counts = { pass: 0, issue: 0, unavailable: 0, skip: 0, open: 0 };
  const rows = UI_CHECK_STEPS.map((step, index) => {
    const item = state.results[step.id];
    const status = item?.status || "open";
    counts[status] += 1;
    const size = item?.viewport
      ? `${item.viewport.width}×${item.viewport.height} ${item.viewport.orientation}`
      : "size not recorded";
    return `${index + 1}. ${step.title}: ${labels[status] || "Not recorded"}` +
      (item?.checkedAt ? ` · ${item.checkedAt} · ${size}` : "");
  });
  return ["Kai UI check — local browser results",
    `Started: ${state.startedAt}`,
    `Finished: ${state.finishedAt || "unfinished"}`,
    `Pass ${counts.pass} · Issue ${counts.issue} · Not available ${counts.unavailable}` +
      ` · Skip ${counts.skip} · Not recorded ${counts.open}`,
    ...rows,
    "Notes stay in this browser and are not included in this summary.",
  ].join("\n");
}

export function mountUiCheck({ documentRef = document, storage = null,
  windowRef = window } = {}) {
  const byId = (id) => documentRef.getElementById(id);
  if (!byId("ui-check-title")) return;
  if (!storage) {
    try { storage = windowRef.localStorage; }
    catch { storage = { getItem: () => null, setItem: () => { throw Error(); } }; }
  }
  let state = readUiCheck(storage);
  const message = byId("ui-check-message");
  const persist = () => {
    try { storage.setItem(UI_CHECK_KEY, JSON.stringify(state)); }
    catch { message.textContent = "Browser storage unavailable; this check will not resume after reload."; }
  };
  const render = () => {
    const step = UI_CHECK_STEPS[state.index];
    const item = state.results[step.id];
    const done = UI_CHECK_STEPS.filter((entry) => state.results[entry.id]?.status).length;
    byId("ui-check-progress").textContent =
      `Step ${state.index + 1} of ${UI_CHECK_STEPS.length} · ${done} recorded`;
    byId("ui-check-title").textContent = step.title;
    byId("ui-check-action").textContent = step.action;
    byId("ui-check-expect").textContent = step.expect;
    byId("ui-check-note").value = item?.note || "";
    byId("ui-check-done-at").textContent = item?.checkedAt
      ? `Recorded ${new Date(item.checkedAt).toLocaleString()} · ` +
        (item.viewport
          ? `${item.viewport.width}×${item.viewport.height} ${item.viewport.orientation}`
          : "size unavailable")
      : "Not recorded yet";
    for (const button of documentRef.querySelectorAll("[data-ui-check-result]"))
      button.setAttribute("aria-pressed", String(button.dataset.uiCheckResult === item?.status));
    byId("ui-check-back").disabled = state.index === 0;
    byId("ui-check-next").disabled = state.index === UI_CHECK_STEPS.length - 1;
    byId("ui-check-finished").hidden = !state.finishedAt;
    byId("ui-check-summary").textContent = uiCheckSummary(state);
  };
  for (const button of documentRef.querySelectorAll("[data-ui-check-result]")) {
    button.addEventListener("click", () => {
      const step = UI_CHECK_STEPS[state.index];
      state = markUiCheck(state, step.id, button.dataset.uiCheckResult,
        byId("ui-check-note").value, new Date().toISOString(),
        uiCheckViewport(windowRef.innerWidth, windowRef.innerHeight));
      persist(); render();
      message.textContent = "Result saved in this browser.";
    });
  }
  byId("ui-check-note").addEventListener("input", () => {
    const step = UI_CHECK_STEPS[state.index];
    const item = state.results[step.id];
    state = markUiCheck(state, step.id, item?.status || null,
      byId("ui-check-note").value, item?.checkedAt, item?.viewport);
    persist();
  });
  const go = (direction) => {
    state = { ...state, index: Math.max(0,
      Math.min(UI_CHECK_STEPS.length - 1, state.index + direction)) };
    persist(); render();
    byId("ui-check-title").focus();
  };
  byId("ui-check-back").addEventListener("click", () => go(-1));
  byId("ui-check-next").addEventListener("click", () => go(1));
  byId("ui-check-try").addEventListener("click", () => byId("settings-close").click());
  byId("ui-check-finish").addEventListener("click", () => {
    state = { ...state, finishedAt: new Date().toISOString() };
    persist(); render();
    byId("ui-check-finished").scrollIntoView({ block: "nearest" });
  });
  byId("ui-check-resume").addEventListener("click", () => {
    state = { ...state, finishedAt: null };
    persist(); render();
    byId("ui-check-title").focus();
  });
  byId("ui-check-copy").addEventListener("click", async () => {
    try {
      await windowRef.navigator.clipboard.writeText(uiCheckSummary(state));
      message.textContent = "Summary copied. Notes were excluded.";
    } catch { message.textContent = "Copy unavailable here. Use Download summary."; }
  });
  byId("ui-check-download").addEventListener("click", () => {
    const blob = new Blob([uiCheckSummary(state)], { type: "text/plain;charset=utf-8" });
    const url = windowRef.URL.createObjectURL(blob);
    const link = documentRef.createElement("a");
    link.href = url;
    link.download = "kai-ui-check.txt";
    documentRef.body.append(link);
    link.click();
    link.remove();
    windowRef.setTimeout(() => windowRef.URL.revokeObjectURL(url), 0);
    message.textContent = "Summary downloaded. Notes were excluded.";
  });
  render();
}
