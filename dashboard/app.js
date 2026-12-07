/* WareSync - the dashboard's brain (R5, R7, R8).
   Opens the WebSocket to the Mac server, sends button presses and shows the
   simulation, the robot's state, its cell and the floor camera.

   Safety: a drive button sends its letter at once and again every 200 ms
   while it is held. Letting go, leaving the page or losing focus sends S.
   If this page dies, nothing more is sent and the robot stops by itself
   after 0.5 s. STOP stops the robot and pauses the simulation. */
(() => {
  const $ = id => document.getElementById(id);
  let sock = null, state = null, repeatMs = 200, hold = null;
  let blockMode = false, placeMode = false;

  // ---------- connection ----------
  function connect() {
    pill("srvPill", "wait", "connecting");
    sock = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
    sock.onopen = () => pill("srvPill", "ok", "connected");
    sock.onmessage = e => {
      const m = JSON.parse(e.data);
      if (m.t === "state") { state = m; repeatMs = m.repeat_ms || 200; render(); }
    };
    sock.onclose = () => {
      pill("srvPill", "bad", "no connection. Retrying");
      release(false);
      setTimeout(connect, 1000);
    };
  }
  function send(msg) {
    if (sock && sock.readyState === WebSocket.OPEN) { sock.send(JSON.stringify(msg)); return true; }
    return false;
  }
  function pill(id, cls, text) {
    const p = $(id);
    p.className = "pill " + cls;
    p.querySelector("span").textContent = text;
  }

  // ---------- STOP ----------
  function stopAll() {
    release(false);
    send({t: "stop"});
  }
  $("stop").addEventListener("pointerdown", e => { e.preventDefault(); stopAll(); });
  $("stop").addEventListener("click", e => { if (e.detail === 0) stopAll(); });   // keyboard Enter/Space

  // ---------- drive: hold = repeat ----------
  function press(btn, c) {
    release(true);
    hold = {c, btn, timer: setInterval(() => send({t: "drive", c}), repeatMs)};
    btn.classList.add("held");
    send({t: "drive", c});
  }
  function release(sendStop = true) {
    if (!hold) return;
    clearInterval(hold.timer);
    hold.btn.classList.remove("held");
    hold = null;
    if (sendStop) send({t: "drive", c: "S"});
  }
  document.querySelectorAll("[data-hold]").forEach(b => {
    b.addEventListener("pointerdown", e => { e.preventDefault(); b.setPointerCapture(e.pointerId); press(b, b.dataset.hold); });
    ["pointerup", "pointercancel", "lostpointercapture"].forEach(ev => b.addEventListener(ev, () => { if (hold && hold.btn === b) release(); }));
    b.addEventListener("contextmenu", e => e.preventDefault());
  });
  document.addEventListener("visibilitychange", () => { if (document.hidden) release(); });
  window.addEventListener("blur", () => release());

  // keyboard on a Mac: arrows drive while held, space is STOP
  const KEYS = {ArrowUp: "F", ArrowDown: "B", ArrowLeft: "L", ArrowRight: "R"};
  document.addEventListener("keydown", e => {
    if (e.code === "Space") { e.preventDefault(); stopAll(); return; }
    const c = KEYS[e.key];
    if (!c || e.repeat) return;
    e.preventDefault();
    press(document.querySelector(`[data-hold="${c}"]`), c);
  });
  document.addEventListener("keyup", e => { if (KEYS[e.key] && hold && hold.c === KEYS[e.key]) release(); });

  // ---------- one-shot robot commands ----------
  document.querySelectorAll("[data-cmd]").forEach(b => b.addEventListener("click", () => send({t: "cmd", c: b.dataset.cmd})));
  $("arrivedBtn").addEventListener("click", () => {
    const read = state && state.markers.read;
    if (read) send({t: "arrived"});
    else setPlace(true);
  });
  function setPlace(on) {
    placeMode = on;
    if (on) setBlock(false);
    toggleText($("placeBtn"), on);
    $("mapHint").textContent = on ? "Tap the cell where the real robot stands." : defaultHint;
  }
  $("placeBtn").addEventListener("click", () => setPlace(!placeMode));

  // ---------- simulation controls ----------
  const defaultHint = $("mapHint").textContent;
  $("runBtn").addEventListener("click", () => send({t: "sim", a: state && state.running ? "pause" : "run"}));
  $("resetBtn").addEventListener("click", () => send({t: "sim", a: "reset"}));
  $("locksBtn").addEventListener("click", () => send({t: "locks", on: !(state && state.sim.locks_on)}));
  function setBlock(on) {
    blockMode = on;
    if (on) placeMode = false, toggleText($("placeBtn"), false);
    toggleText($("blockBtn"), on);
    $("mapHint").textContent = on ? "Tap a cell to block it. Tap again to open it." : defaultHint;
  }
  $("blockBtn").addEventListener("click", () => setBlock(!blockMode));
  function toggleText(btn, on) {
    btn.setAttribute("aria-checked", on);
    btn.querySelector("b").textContent = on ? "On" : "Off";
  }
  $("tasks").addEventListener("click", e => {
    const b = e.target.closest("[data-task]");
    if (b) send({t: "task", r: +b.dataset.task});
  });

  WareMap.init($("map"), cell => {
    if (blockMode) send({t: "block", cell});
    else if (placeMode) { send({t: "arrived", cell}); setPlace(false); }
  });

  // ---------- show the state ----------
  function render() {
    const s = state.sim;
    $("runBtn").textContent = state.running ? "Pause" : "Run";
    toggleText($("locksBtn"), s.locks_on);
    $("stTick").textContent = s.tick;
    $("stDone").textContent = s.tasks_done;
    $("stHits").textContent = s.collisions;
    $("stHits").classList.toggle("bad", s.collisions > 0);
    $("stPrio").textContent = s.priority.length ? s.priority.join(" › ") : "–";
    const note = s.message || (!state.running ? "Paused. Press Run to continue." : "") ||
                 (!s.locks_on ? "Cell locks are off: a late robot can crash into another." : "");
    $("simMsg").hidden = !note;
    $("simMsg").textContent = note;

    const items = s.robots.map((r, i) => {
      let why = r.done ? "finished, parked" : r.pod ? `carrying the pod to cell ${id(r.drop)}` : `driving to pickup cell ${id(r.pick)}`;
      if (r.waiting) why += ` · waiting for ${r.waits_for.map(w => w === "real" ? "the real robot" : "robot " + w).join(", ")} (cell lock)`;
      if (r.late) why += " · late this step";
      return `<li><span class="dotnum" style="background:${WareMap.COLORS[i]}">${r.id}</span>
        <span class="what">Robot ${r.id}: pickup ${id(r.pick)} → drop ${id(r.drop)}<span class="why">${why}</span></span>
        <button type="button" class="btn" data-task="${r.id}">New task</button></li>`;
    });
    $("tasks").innerHTML = items.join("");

    const rb = state.robot, mk = state.markers;
    WareMap.draw(s, mk.cell);
    const controls = document.querySelectorAll("[data-hold],[data-cmd]");
    if (!rb.configured) {
      pill("robPill", "", "not set up");
      $("robMsg").hidden = false;
      $("robMsg").textContent = "No robot yet. Start the server with: python3 server/main.py --robot <robot address>";
      controls.forEach(b => b.disabled = true);
    } else {
      pill("robPill", rb.online ? "ok" : "bad", rb.online ? `online · ${rb.host}` : `offline · ${rb.host}`);
      $("robMsg").hidden = rb.online;
      $("robMsg").textContent = `No answer from the robot at ${rb.host}. Is it on and on the same Wi-Fi? ${rb.error || ""}`;
      controls.forEach(b => b.disabled = !rb.online);
      if (!rb.online) release(false);
    }
    $("rState").textContent = rb.configured ? rb.state : "–";
    $("rLift").textContent = rb.configured ? rb.lift : "–";
    $("rLink").textContent = rb.configured ? (rb.link === "ws" ? "WebSocket" : "HTTP") : "–";
    $("rRtt").textContent = rb.rtt_ms != null ? `${rb.rtt_ms} ms` : "–";
    $("rRtt").className = rb.rtt_ms == null ? "" : rb.rtt_ms <= 150 ? "good" : "badtxt";
    $("rCell").textContent = mk.cell ? `${id(mk.cell)} (${mk.source === "arrived" ? "Arrived" : "marker"})` : "not known";
    if (!mk.available) $("rMark").textContent = "markers off (no OpenCV)";
    else if (mk.read) {
      const r = mk.read;
      $("rMark").innerHTML = `ID ${r.id} · ${r.dx}, ${r.dy} cm · ${r.angle}° · ` +
        (r.centred ? `<span class="good">centred ✓</span>` : `<span class="badtxt">not centred</span>`);
    } else $("rMark").textContent = "none in view";
    camera(rb.configured && rb.camera);
  }
  const id = c => c[1] * (state ? state.sim.n : 5) + c[0];

  // ---------- floor camera: next picture when the last one has loaded ----------
  let camOn = false, camBusy = false;
  function camera(on) {
    $("camNote").textContent = on ? "Floor camera (turned 180°)" : "No camera picture yet";
    camOn = on;
    if (on && !camBusy) nextFrame();
  }
  function nextFrame() {
    if (!camOn) { camBusy = false; return; }
    camBusy = true;
    const img = new Image();
    img.onload = () => { $("cam").src = img.src; setTimeout(nextFrame, 200); };
    img.onerror = () => setTimeout(nextFrame, 1000);
    img.src = "/camera.jpg?t=" + Date.now();
  }

  connect();
})();
