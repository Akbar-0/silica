"use strict";
globalThis.FloorplanChat = function ({snapshot, applyAnswer, canApply, renderStatus, onAgentInfo}) {
  const I = globalThis.FloorplanI18n;
  const tr = (k, v) => (I ? I.t(k, v) : k);
  const storageKey = "virtuoso-floorplan:pending:" + FLOORPLAN_DATA.revision;
  let pending = null, timer = null, status = "", statusKey = null, statusVars = null, agentName = "AI";
  try { pending = JSON.parse(sessionStorage.getItem(storageKey)); } catch { /* session only */ }

  function actionText(action, options) {
    const keyMap = {
      floorplan: "actFloorplan",
      routing: "actRouting",
      reverse_import: "actReverse",
      generate_oa: "actGenerateOa"
    };
    const base = tr(keyMap[action] || "actDefault");
    if (action === "generate_oa" && options && options.independentReview) return base + tr("actWithReview");
    return base;
  }

  function persist() {
    try {
      if (pending) sessionStorage.setItem(storageKey, JSON.stringify(pending));
      else sessionStorage.removeItem(storageKey);
    } catch { /* Still usable until this tab is closed. */ }
  }

  function show(text, key, vars) {
    status = text;
    statusKey = key || null;
    statusVars = vars || null;
    renderStatus();
  }

  function finish(text, key, vars) {
    clearTimeout(timer);
    pending = null;
    persist();
    show(text, key, vars);
  }

  function later(ms = 700) {
    clearTimeout(timer);
    timer = setTimeout(poll, ms);
  }

  async function api(path, body) {
    const options = { cache: "no-store" };
    if (body !== undefined) {
      options.method = "POST";
      options.headers = { "Content-Type": "application/json", "X-Floorplan": "1" };
      options.body = JSON.stringify(body);
    }
    const fetcher = I ? I.fetchWithTimeout : (u, o) => fetch(u, o);
    const res = await fetcher("/api/" + path, options, 6000);
    if (!res.ok) throw Object.assign(Error(tr("chatReqFail", { status: res.status })), { status: res.status });
    return res.json();
  }

  async function refreshInfo() {
    if (I ? !I.isLocalHost() : (!["127.0.0.1", "localhost", "::1", "[::1]"].includes(location.hostname) || location.protocol !== "http:")) return;
    try {
      const info = await api("info");
      if (info && info.agentName) {
        agentName = info.agentName;
        if (onAgentInfo) onAgentInfo(info);
      }
    } catch { /* offline or server not yet started */ }
  }

  async function poll() {
    const job = pending;
    if (!job) return;
    try {
      // A repeated POST with the same id is safe, including after a lost reply.
      const res = job.sent
        ? await api("requests/" + job.id)
        : await api("requests", { id: job.id, snapshot: job.snapshot });
      if (pending !== job) return;
      job.sent = true;
      persist();
      if (job.cancel) {
        await api("requests/" + job.id + "/cancel", {});
        if (pending === job) finish(tr("chatCancelled"), "chatCancelled");
        return;
      }
      if (res.status === "ready") {
        if (!canApply()) { later(); return; }
        const result = await applyAnswer(job.snapshot, res.answer, agentName);
        finish(result);
        return;
      }
      if (res.status === "cancelled") { finish(tr("chatCancelled"), "chatCancelled"); return; }
      const label = actionText(job.snapshot.action, job.snapshot.actionOptions);
      if (res.status === "thinking") {
        show(tr("chatThinking", { agent: agentName, label }), "chatThinking", { agent: agentName, action: job.snapshot.action, options: job.snapshot.actionOptions });
      } else {
        show(tr("chatQueued", { label }), "chatQueued", { action: job.snapshot.action, options: job.snapshot.actionOptions });
      }
      later();
    } catch (e) {
      if (pending !== job) return;
      if (e.status === 404 && job.sent) { finish(tr("chatNotFound"), "chatNotFound"); return; }
      if ([400, 403, 413].includes(e.status)) { finish(e.message); return; }
      show(tr("chatReconnecting"), "chatReconnecting");
      later(2200);
    }
  }

  return {
    get pending() { return Boolean(pending); },
    get status() { return status; },
    get agentName() { return agentName; },
    refreshLang() {
      if (!statusKey) return;
      const v = Object.assign({}, statusVars || {});
      if (v.action) v.label = actionText(v.action, v.options);
      status = tr(statusKey, v);
      renderStatus();
    },
    start() {
      refreshInfo();
      if (pending) { show(tr("chatResuming"), "chatResuming"); later(0); }
    },
    submit(action = "floorplan", options = {}) {
      if (pending) return;
      if (I ? !I.isLocalHost() : (!["127.0.0.1", "localhost", "::1", "[::1]"].includes(location.hostname) || location.protocol !== "http:")) {
        show(tr("chatNeedServer"), "chatNeedServer");
        return;
      }
      const snap = snapshot(action, options);
      const id = I ? I.uuid() : (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()));
      pending = { id, snapshot: snap, sent: false, cancel: false };
      persist();
      const label = actionText(action, options);
      show(tr("chatSubmitting", { label }), "chatSubmitting", { action, options });
      later(0);
    },
    cancel() {
      if (!pending) return;
      pending.cancel = true;
      persist();
      show(tr("chatCancelling"), "chatCancelling");
    }
  };
};
