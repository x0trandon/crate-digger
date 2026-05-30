"use strict";

const $ = (sel) => document.querySelector(sel);

let tracks = [];      // remaining (non-tossed) tracks
let idx = 0;          // current index into `tracks`
let removed = [];     // {track, index} stack mirroring server undo
let ws = null;        // wavesurfer instance

// ---------- helpers ----------
function fmtTime(s) {
  if (s == null || isNaN(s)) return "0:00";
  s = Math.floor(s);
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}

function fmtSpecs(t) {
  const bits = [];
  if (t.bit_depth && t.sample_rate)
    bits.push(`${t.bit_depth}-bit / ${(t.sample_rate / 1000).toFixed(1)} kHz`);
  else if (t.sample_rate) bits.push(`${(t.sample_rate / 1000).toFixed(1)} kHz`);
  if (t.format) bits.push(t.format);
  if (t.duration) bits.push(fmtTime(t.duration));
  if (t.size) bits.push(`${(t.size / 1048576).toFixed(1)} MB`);
  if (!t.has_art) bits.push("⚠ no art");
  return bits.join("  ·  ");
}

function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.add("hidden"), 1600);
}

// ---------- loading ----------
async function loadFolder(folder) {
  if (!folder) return;
  let res;
  try {
    res = await fetch(`/api/tracks?folder=${encodeURIComponent(folder)}`);
  } catch (e) {
    toast("request failed");
    return;
  }
  if (!res.ok) {
    toast(`could not open folder (${res.status})`);
    return;
  }
  const data = await res.json();
  tracks = data.tracks;
  removed = [];
  idx = 0;
  $("#folder-input").value = data.folder;
  if (!tracks.length) {
    toast("no audio files found");
    return;
  }
  $("#empty").classList.add("hidden");
  $("#player").classList.remove("hidden");
  $("#sidebar").classList.remove("hidden");
  renderSidebar();
  render();
}

// ---------- rendering ----------
function render() {
  if (!tracks.length) {
    $("#player").classList.add("hidden");
    $("#progress").textContent = "all done — crate dug 🎉";
    if (ws) ws.empty();
    return;
  }
  idx = Math.max(0, Math.min(idx, tracks.length - 1));
  const t = tracks[idx];

  $("#progress").textContent = `${idx + 1} / ${tracks.length}`;
  $("#title").textContent = t.title || t.name;
  $("#artist").textContent = t.artist || "—";
  $("#album").textContent = [t.album, t.year].filter(Boolean).join("  ·  ");
  $("#specs").textContent = fmtSpecs(t);
  $("#path").textContent = t.path;

  const art = $("#art");
  if (t.has_art) {
    art.src = `/api/art/${t.id}`;
    art.style.visibility = "visible";
  } else {
    art.removeAttribute("src");
    art.style.visibility = "hidden";
  }

  loadWave(t);
  highlightSidebar();
}

function loadWave(t) {
  if (ws) {
    ws.destroy();
    ws = null;
  }
  ws = WaveSurfer.create({
    container: "#waveform",
    height: 110,
    waveColor: "#586273",
    progressColor: "#ff5500",
    cursorColor: "#ffb38a",
    barWidth: 2,
    barGap: 1,
    barRadius: 2,
    url: `/api/audio/${t.id}`,
  });
  ws.on("timeupdate", (s) => ($("#cur").textContent = fmtTime(s)));
  ws.on("ready", () => ($("#dur").textContent = fmtTime(ws.getDuration())));
  ws.on("finish", () => next());
}

function renderSidebar() {
  const bar = $("#sidebar");
  bar.innerHTML = "";
  tracks.forEach((t, i) => {
    const row = document.createElement("div");
    row.className = "row";
    row.dataset.i = i;
    row.innerHTML = `<span class="n">${i + 1}</span><span class="t">${
      t.title || t.name
    }</span>`;
    row.onclick = () => {
      idx = i;
      render();
      ws && ws.once("ready", () => ws.play());
    };
    bar.appendChild(row);
  });
}

function highlightSidebar() {
  document.querySelectorAll("#sidebar .row").forEach((r) => {
    r.classList.toggle("active", Number(r.dataset.i) === idx);
  });
  const active = document.querySelector("#sidebar .row.active");
  if (active) active.scrollIntoView({ block: "nearest" });
}

// ---------- actions ----------
function playPause() {
  ws && ws.playPause();
}
function seek(delta) {
  if (ws) ws.setTime(Math.max(0, ws.getCurrentTime() + delta));
}
function next() {
  if (idx < tracks.length - 1) {
    idx++;
    render();
  } else {
    toast("end of crate");
  }
}
function prev() {
  if (idx > 0) {
    idx--;
    render();
  }
}

async function toss() {
  if (!tracks.length) return;
  const t = tracks[idx];
  const res = await fetch(`/api/delete/${t.id}`, { method: "POST" });
  if (!res.ok) {
    toast("delete failed");
    return;
  }
  removed.push({ track: t, index: idx });
  tracks.splice(idx, 1);
  renderSidebar();
  if (idx >= tracks.length) idx = tracks.length - 1;
  render();
  toast(`tossed → Trash: ${t.title || t.name}`);
}

async function undo() {
  if (!removed.length) {
    toast("nothing to undo");
    return;
  }
  const res = await fetch("/api/undo", { method: "POST" });
  if (!res.ok) {
    toast("undo failed");
    return;
  }
  const { track, index } = removed.pop();
  tracks.splice(Math.min(index, tracks.length), 0, track);
  idx = index;
  renderSidebar();
  render();
  toast(`restored: ${track.title || track.name}`);
}

// ---------- keyboard ----------
document.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT") return; // don't hijack the folder box
  switch (e.key) {
    case " ":
      e.preventDefault();
      playPause();
      break;
    case "ArrowRight":
      seek(5);
      break;
    case "ArrowLeft":
      seek(-5);
      break;
    case "j":
    case "J":
      prev();
      break;
    case "k":
    case "K":
      next();
      break; // K = keep & advance (keep is the default; tossing is explicit)
    case "d":
    case "D":
      toss();
      break;
    case "u":
    case "U":
      undo();
      break;
  }
});

document.querySelectorAll(".controls .btn").forEach((b) => {
  b.onclick = () => {
    const k = b.dataset.key;
    if (k === " ") playPause();
    else if (k === "d") toss();
    else if (k === "k") next();
    else if (k === "u") undo();
  };
});

// ---------- boot ----------
$("#open-form").addEventListener("submit", (e) => {
  e.preventDefault();
  loadFolder($("#folder-input").value.trim());
});

(async function boot() {
  const params = new URLSearchParams(location.search);
  let folder = params.get("folder");
  if (!folder) {
    try {
      const cfg = await (await fetch("/api/config")).json();
      folder = cfg.initial_folder;
    } catch (e) {}
  }
  if (folder) {
    $("#folder-input").value = folder;
    loadFolder(folder);
  }
})();
