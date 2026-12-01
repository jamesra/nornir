// Mosaic review question set: two-tile placement, flicker and pair views. Built by build_questions.py.
// Offsets are tile b's image origin in tile a's image frame, full-resolution px, [dy, dx].
// Answers autosave to the answer endpoint (answer_server.py behind the rogue1 proxy) and to localStorage;
// "Download answers" is the fallback when the endpoint is unreachable.
(function () {
  "use strict";
  const ENDPOINT = "/_review/answers";
  const setPath = location.pathname.replace(/\/[^/]*$/, "").replace(/^\/+/, "");
  const storeKey = "review:" + setPath;
  let doc = null;
  let answers = {};
  let saveTimer = null;

  function el(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v);
    }
    for (const kid of kids) if (kid != null) e.append(kid);
    return e;
  }

  function loadImage(src) {
    return new Promise((resolve, reject) => {
      const im = new Image();
      im.onload = () => resolve(im);
      im.onerror = () => reject(new Error("could not load " + src));
      im.src = src;
    });
  }

  function storeLocal() {
    try { localStorage.setItem(storeKey, JSON.stringify(answers)); } catch (e) { /* private mode */ }
  }

  function readLocal() {
    try { return JSON.parse(localStorage.getItem(storeKey) || "{}") || {}; } catch (e) { return {}; }
  }

  function setStatus(text, cls) {
    const s = document.getElementById("save");
    s.textContent = text;
    s.className = cls || "";
  }

  function progress() {
    const n = doc.questions.length;
    const done = doc.questions.filter(q => answers[q.id]).length;
    document.getElementById("progress").textContent = `${done} of ${n} answered`;
  }

  function saveSoon() {
    storeLocal();
    progress();
    clearTimeout(saveTimer);
    setStatus("saving…");
    saveTimer = setTimeout(saveNow, 400);
  }

  async function saveNow() {
    try {
      const r = await fetch(ENDPOINT, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ set: setPath, answers: answers }),
      });
      if (!r.ok) throw new Error(r.status + " " + (await r.text()).slice(0, 120));
      setStatus("saved " + new Date().toLocaleTimeString(), "ok");
    } catch (e) {
      setStatus("NOT saved to the server (" + e.message + "). Use Download answers.", "err");
    }
  }

  function record(q, value, card) {
    const note = card.querySelector("textarea").value.trim();
    answers[q.id] = Object.assign({ type: q.type, at: new Date().toISOString() }, value, note ? { note } : {});
    showAnswer(q, card);
    saveSoon();
  }

  function describe(a) {
    if (!a) return "";
    if (a.answer === "placed") return `answered: B at dy ${a.offset[0]}, dx ${a.offset[1]} full-res px`;
    return "answered: " + a.answer;
  }

  function showAnswer(q, card) {
    const a = answers[q.id];
    card.classList.toggle("answered", !!a);
    card.querySelector(".answer").textContent = describe(a);
    card.querySelectorAll("button[data-choice]").forEach(b => b.classList.toggle("chosen", !!a && a.answer === b.dataset.choice));
  }

  function noteBox(q) {
    const t = el("textarea", { rows: "2", placeholder: "Optional note" });
    if (answers[q.id] && answers[q.id].note) t.value = answers[q.id].note;
    t.addEventListener("change", () => { if (answers[q.id]) { answers[q.id].note = t.value.trim(); saveSoon(); } });
    return t;
  }

  function card(q, kindLabel) {
    const c = el("section", { class: "q", id: "q-" + q.id },
      el("h2", { text: `${q.id} · ${kindLabel}` }),
      q.note ? el("p", { class: "note", text: q.note }) : null);
    return c;
  }

  function finishCard(q, c, buttons) {
    c.append(el("div", { class: "bar" }, ...buttons), noteBox(q), el("p", { class: "answer" }));
    showAnswer(q, c);
    return c;
  }

  // ---- two-tile placement --------------------------------------------------------------------------------
  function placement(q) {
    const c = card(q, `place tile ${q.b.id} (orange) on tile ${q.a.id} (blue)`);
    const A = q.a, B = q.b;
    const aw = A.w * A.ds, ah = A.h * A.ds, bw = B.w * B.ds, bh = B.h * B.ds;
    const prev = answers[q.id] && answers[q.id].answer === "placed" ? answers[q.id].offset : null;
    let off = (prev || q.start || [0, Math.round(aw * 0.9)]).slice();
    // World region (full-res, A's frame): every offset where the tiles can still overlap, plus the start.
    const x0 = Math.min(-1.1 * bw, off[1] - 0.1 * bw), x1 = Math.max(aw + 0.1 * bw, off[1] + 1.1 * bw);
    const y0 = Math.min(-1.1 * bh, off[0] - 0.1 * bh), y1 = Math.max(ah + 0.1 * bh, off[0] + 1.1 * bh);
    const stage = el("div", { class: "stage" });
    const world = el("div", { class: "world" });
    const imA = el("img", { class: "a", src: A.src, alt: "tile " + A.id, draggable: "false" });
    const imB = el("img", { class: "b", src: B.src, alt: "tile " + B.id, draggable: "false", tabindex: "0" });
    world.append(imA, imB);
    stage.append(world);
    const readout = el("span", { class: "readout" });
    let z = 0;

    function overlapFrac() {
      const w = Math.min(aw, off[1] + bw) - Math.max(0, off[1]);
      const h = Math.min(ah, off[0] + bh) - Math.max(0, off[0]);
      return w > 0 && h > 0 ? (w * h) / (bw * bh) : 0;
    }

    function layout() {
      world.style.width = (x1 - x0) * z + "px";
      world.style.height = (y1 - y0) * z + "px";
      Object.assign(imA.style, { left: -x0 * z + "px", top: -y0 * z + "px", width: aw * z + "px", height: ah * z + "px" });
      Object.assign(imB.style, { left: (off[1] - x0) * z + "px", top: (off[0] - y0) * z + "px", width: bw * z + "px", height: bh * z + "px" });
      readout.textContent = `B at dy ${Math.round(off[0])}, dx ${Math.round(off[1])} full-res px · overlap ${(100 * overlapFrac()).toFixed(0)}% of B`;
    }

    function centreOn(fy, fx) {
      stage.scrollLeft = (fx - x0) * z - stage.clientWidth / 2;
      stage.scrollTop = (fy - y0) * z - stage.clientHeight / 2;
    }

    function setZoom(nz) {
      const cx = (stage.scrollLeft + stage.clientWidth / 2) / z + x0;
      const cy = (stage.scrollTop + stage.clientHeight / 2) / z + y0;
      z = nz;
      layout();
      centreOn(cy, cx);
    }

    let drag = null;
    imB.addEventListener("pointerdown", e => {
      e.preventDefault();
      imB.setPointerCapture(e.pointerId);
      drag = { id: e.pointerId, x: e.clientX, y: e.clientY, off: off.slice() };
    });
    imB.addEventListener("pointermove", e => {
      if (!drag || e.pointerId !== drag.id) return;
      off = [drag.off[0] + (e.clientY - drag.y) / z, drag.off[1] + (e.clientX - drag.x) / z];
      layout();
    });
    const endDrag = e => { if (drag && e.pointerId === drag.id) drag = null; };
    imB.addEventListener("pointerup", endDrag);
    imB.addEventListener("pointercancel", endDrag);

    function nudge(dy, dx) {
      const step = Math.max(1, Math.round(2 / z));
      off = [off[0] + dy * step, off[1] + dx * step];
      layout();
    }
    imB.addEventListener("keydown", e => {
      const k = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[e.key];
      if (k) { e.preventDefault(); nudge(k[0] * (e.shiftKey ? 10 : 1), k[1] * (e.shiftKey ? 10 : 1)); }
    });

    const opacity = el("input", { type: "range", min: "0", max: "1", step: "0.05", value: "0.5" });
    opacity.addEventListener("input", () => { imB.style.opacity = opacity.value; });
    imB.style.opacity = "0.5";
    const hide = el("button", { type: "button", text: "Hold: hide B" });
    const show = v => { imB.style.visibility = v ? "visible" : "hidden"; };
    hide.addEventListener("pointerdown", () => show(false));
    ["pointerup", "pointerleave", "pointercancel"].forEach(ev => hide.addEventListener(ev, () => show(true)));

    const nudgePad = el("div", { class: "nudge" },
      el("span"), el("button", { type: "button", text: "↑", onclick: () => nudge(-1, 0) }), el("span"),
      el("button", { type: "button", text: "←", onclick: () => nudge(0, -1) }), el("span"),
      el("button", { type: "button", text: "→", onclick: () => nudge(0, 1) }),
      el("span"), el("button", { type: "button", text: "↓", onclick: () => nudge(1, 0) }), el("span"));

    c.append(stage,
      el("div", { class: "bar" }, readout),
      el("div", { class: "bar" },
        el("label", {}, "B opacity", opacity), hide,
        el("button", { type: "button", text: "Zoom +", onclick: () => setZoom(z * 1.5) }),
        el("button", { type: "button", text: "Zoom −", onclick: () => setZoom(z / 1.5) }),
        el("button", { type: "button", text: "Reset", onclick: () => { off = (q.start || [0, Math.round(aw * 0.9)]).slice(); layout(); centreOn(off[0] / 2 + ah / 4, off[1] / 2 + aw / 4); } }),
        nudgePad));
    finishCard(q, c, [
      el("button", { type: "button", class: "primary", "data-choice": "placed", text: "Save placement",
        onclick: () => record(q, { answer: "placed", offset: [Math.round(off[0]), Math.round(off[1])] }, c) }),
      el("button", { type: "button", "data-choice": "no overlap", text: "No overlap", onclick: () => record(q, { answer: "no overlap" }, c) }),
      el("button", { type: "button", "data-choice": "skip", text: "Skip", onclick: () => record(q, { answer: "skip" }, c) }),
    ]);

    requestAnimationFrame(() => {
      const width = stage.clientWidth || 600;
      z = Math.max(0.45 * width, Math.min(0.8 * width, 320)) / aw;
      layout();
      centreOn((off[0] + bh / 2 + ah / 2) / 2, (off[1] + bw / 2 + aw / 2) / 2);
    });
    return c;
  }

  // ---- pair compositing shared by flicker and pair views -----------------------------------------------------
  function pairRegion(q) {
    const aw = q.a.w * q.a.ds, ah = q.a.h * q.a.ds, bw = q.b.w * q.b.ds, bh = q.b.h * q.b.ds;
    let y0 = 0, x0 = 0, y1 = ah, x1 = aw;
    for (const v of q.versions) {
      y0 = Math.min(y0, v.offset[0]); x0 = Math.min(x0, v.offset[1]);
      y1 = Math.max(y1, v.offset[0] + bh); x1 = Math.max(x1, v.offset[1] + bw);
    }
    return { y0, x0, y1, x1, aw, ah, bw, bh };
  }

  function drawPair(canvas, imgs, q, region, offset, mode, label) {
    const maxPx = 1000;
    const k = maxPx / Math.max(region.x1 - region.x0, region.y1 - region.y0);
    canvas.width = Math.round((region.x1 - region.x0) * k);
    canvas.height = Math.round((region.y1 - region.y0) * k);
    const g = canvas.getContext("2d");
    g.fillStyle = "#000";
    g.fillRect(0, 0, canvas.width, canvas.height);
    const ra = [-region.x0 * k, -region.y0 * k, region.aw * k, region.ah * k];
    const rb = [(offset[1] - region.x0) * k, (offset[0] - region.y0) * k, region.bw * k, region.bh * k];
    const drawA = () => g.drawImage(imgs.a, ...ra);
    const drawB = () => g.drawImage(imgs.b, ...rb);
    if (mode === "a") { drawB(); drawA(); }
    else if (mode === "blend") { drawA(); g.globalAlpha = 0.5; drawB(); g.globalAlpha = 1; }
    else { drawA(); drawB(); }
    g.lineWidth = 2;
    g.strokeStyle = "#4aa3ff"; g.strokeRect(...ra);
    g.strokeStyle = "#ffb000"; g.strokeRect(...rb);
    if (label) {
      g.font = "bold 28px system-ui, sans-serif";
      g.fillStyle = "rgba(0,0,0,.6)"; g.fillRect(8, 8, g.measureText(label).width + 16, 40);
      g.fillStyle = "#ffeb3b"; g.fillText(label, 16, 38);
    }
  }

  function choiceButtons(q, c) {
    return q.choices.map(ch => el("button", { type: "button", "data-choice": ch, text: ch, onclick: () => record(q, { answer: ch }, c) }))
      .concat([el("button", { type: "button", "data-choice": "skip", text: "Skip", onclick: () => record(q, { answer: "skip" }, c) })]);
  }

  function modeSelect(onchange) {
    const s = el("select", {},
      el("option", { value: "b", text: "B on top" }), el("option", { value: "a", text: "A on top" }),
      el("option", { value: "blend", text: "50/50 blend" }));
    s.addEventListener("change", () => onchange(s.value));
    return el("label", {}, "Draw", s);
  }

  // ---- flicker ---------------------------------------------------------------------------------------------
  function flicker(q) {
    const tiles = q.images ? "" : ` tiles ${q.a.id} (blue) & ${q.b.id} (orange)`;
    const c = card(q, "flicker" + tiles);
    const canvas = el("canvas", { class: "view" });
    let frames = [], i = 0, timer = null, period = 700, mode = "b", imgs = null, region = null;

    function draw() {
      if (q.images) {
        const im = frames[i];
        canvas.width = im.naturalWidth; canvas.height = im.naturalHeight;
        const g = canvas.getContext("2d");
        g.drawImage(im, 0, 0);
        const label = q.images[i].label;
        g.font = "bold 28px system-ui, sans-serif";
        g.fillStyle = "rgba(0,0,0,.6)"; g.fillRect(8, 8, g.measureText(label).width + 16, 40);
        g.fillStyle = "#ffeb3b"; g.fillText(label, 16, 38);
      } else {
        drawPair(canvas, imgs, q, region, q.versions[i].offset, mode, q.versions[i].label);
      }
    }
    const n = () => (q.images ? q.images.length : q.versions.length);
    function tick() { i = (i + 1) % n(); draw(); }
    function play() { clearInterval(timer); timer = setInterval(tick, period); playBtn.textContent = "Pause"; }
    function pause() { clearInterval(timer); timer = null; playBtn.textContent = "Play"; }
    const playBtn = el("button", { type: "button", text: "Pause", onclick: () => (timer ? pause() : play()) });
    const speed = el("input", { type: "range", min: "100", max: "2000", step: "50", value: String(period) });
    const speedOut = el("span", { class: "readout", text: period + " ms" });
    speed.addEventListener("input", () => { period = +speed.value; speedOut.textContent = period + " ms"; if (timer) play(); });

    const controls = [el("label", {}, "Frame", speed, speedOut), playBtn,
      el("button", { type: "button", text: "Step", onclick: () => { pause(); tick(); } })];
    if (!q.images) controls.push(modeSelect(v => { mode = v; draw(); }));
    c.append(canvas, el("div", { class: "bar" }, ...controls));
    finishCard(q, c, choiceButtons(q, c));

    const ready = q.images ? Promise.all(q.images.map(x => loadImage(x.src))).then(f => { frames = f; })
      : Promise.all([loadImage(q.a.src), loadImage(q.b.src)]).then(([a, b]) => { imgs = { a, b }; region = pairRegion(q); });
    ready.then(() => { draw(); play(); }).catch(e => c.append(el("p", { class: "answer", text: e.message })));
    return c;
  }

  // ---- pair side by side -------------------------------------------------------------------------------------
  function pair(q) {
    const c = card(q, `tiles ${q.a.id} (blue) & ${q.b.id} (orange), one view per version`);
    const grid = el("div", { class: "pairs" });
    const canvases = q.versions.map(v => {
      const cv = el("canvas", { class: "view" });
      grid.append(el("figure", {}, cv, el("figcaption", { text: `${v.label}: B at dy ${Math.round(v.offset[0])}, dx ${Math.round(v.offset[1])}` })));
      return cv;
    });
    let imgs = null, mode = "b";
    const region = pairRegion(q);
    const draw = () => q.versions.forEach((v, j) => drawPair(canvases[j], imgs, q, region, v.offset, mode, v.label));
    c.append(grid, el("div", { class: "bar" }, modeSelect(v => { mode = v; draw(); })));
    finishCard(q, c, choiceButtons(q, c));
    Promise.all([loadImage(q.a.src), loadImage(q.b.src)]).then(([a, b]) => { imgs = { a, b }; draw(); })
      .catch(e => c.append(el("p", { class: "answer", text: e.message })));
    return c;
  }

  function download() {
    const blob = new Blob([JSON.stringify({ set: setPath, answers: answers }, null, 1)], { type: "application/json" });
    const a = el("a", { href: URL.createObjectURL(blob), download: "answers.json" });
    document.body.append(a); a.click(); a.remove();
  }

  async function start() {
    doc = await (await fetch("questions.json", { cache: "no-store" })).json();
    document.title = doc.title;
    document.getElementById("title").textContent = doc.title;
    document.getElementById("intro").innerHTML = doc.intro || "";
    document.getElementById("download").addEventListener("click", download);
    answers = readLocal();
    try {
      const r = await fetch(ENDPOINT + "?set=" + encodeURIComponent(setPath), { cache: "no-store" });
      if (r.ok) {
        const server = (await r.json()).answers || {};
        for (const [k, v] of Object.entries(server)) if (!answers[k] || (v.at || "") > (answers[k].at || "")) answers[k] = v;
        const localNewer = Object.entries(answers).some(([k, v]) => !server[k] || (v.at || "") > (server[k].at || ""));
        setStatus("server answers loaded", "ok");
        if (localNewer) saveSoon();  // answers given while the server was unreachable
      } else {
        setStatus("answer server unreachable (" + r.status + "); answers stay in this browser until it is back", "err");
      }
    } catch (e) {
      setStatus("answer server unreachable; answers stay in this browser until it is back", "err");
    }
    const main = document.getElementById("questions");
    for (const q of doc.questions) main.append({ placement, flicker, pair }[q.type](q));
    progress();
  }

  start().catch(e => { document.getElementById("questions").textContent = "Could not load questions.json: " + e.message; });
})();
