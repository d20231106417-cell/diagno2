"use strict";
/* Diagno front end - plain JavaScript, no build step. Talks to the FastAPI backend under /api. */

const SHORT = { algebra: "Algebra", geometri: "Geometry", pecahan: "Fractions", statistik: "Statistics",
  nombor: "Whole no.", trigonometri: "Trigo.", persamaan: "Linear eq.", nisbah: "Ratio" };
const S = { config: { demo_logins: true }, token: localStorage.getItem("diagno_token"), user: null, school: "", codes: [], topicName: {},
  classes: [], classId: Number(localStorage.getItem("diagno_class")) || null };

const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (x) => Math.round(x * 100) + "%";

/* ---------------------------------------------------------------- api */
function detail(d) {
  if (!d) return "";
  if (typeof d.detail === "string") return d.detail;
  if (Array.isArray(d.detail)) return d.detail.map((x) => String(x.msg || "").replace(/^Value error, /, "")).join(" ");
  return "";
}
async function api(path, o = {}) {
  const headers = {};
  if (S.token) headers.Authorization = "Bearer " + S.token;
  let body;
  if (o.form) body = o.form;
  else if (o.body !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(o.body); }
  let res;
  try { res = await fetch("/api" + path, { method: o.method || "GET", headers, body }); }
  catch (e) { throw new Error("Cannot reach the server. Check that it is still running."); }
  if (res.status === 401 && path !== "/login") { logout(true); throw new Error("Please log in again."); }
  if (o.blob) { if (!res.ok) throw new Error("Download failed."); return res.blob(); }
  let data = null;
  try { data = await res.json(); } catch (e) { /* no body */ }
  if (!res.ok) throw new Error(detail(data) || res.statusText);
  return data;
}
async function downloadReport(id, name) {
  const blob = await api(`/reports/${id}/download`, { blob: true });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

/* ---------------------------------------------------------------- ui helpers */
let toastTimer;
function toast(msg, bad = false) {
  const t = $("#toast"); t.textContent = msg; t.className = "show" + (bad ? " bad" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.className = ""), 3800);
}
async function act(fn) { try { return await fn(); } catch (e) { toast(e.message, true); } }

function openModal({ title, body, submit = "Save", onSubmit, onClose }) {
  const wrap = document.createElement("div");
  wrap.className = "modal-bg";
  wrap.innerHTML = `<form class="modal" role="dialog" aria-modal="true" aria-label="${esc(title)}"><h2>${esc(title)}</h2>
    <div>${body}</div><p class="form-error" hidden></p>
    <div class="modal-actions"><button type="button" class="btn ghost" data-close>Cancel</button><button class="btn primary">${esc(submit)}</button></div></form>`;
  document.body.appendChild(wrap);
  const form = $("form", wrap);
  const close = () => { wrap.remove(); document.removeEventListener("keydown", onKey); if (onClose) onClose(); };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  document.addEventListener("keydown", onKey);
  $("[data-close]", wrap).onclick = close;
  wrap.addEventListener("mousedown", (e) => { if (e.target === wrap) close(); });
  form.onsubmit = async (e) => {
    e.preventDefault();
    const err = $(".form-error", form), btn = $(".btn.primary", form);
    err.hidden = true; btn.disabled = true;
    try { await onSubmit(Object.fromEntries(new FormData(form))); close(); }
    catch (ex) { err.textContent = ex.message; err.hidden = false; btn.disabled = false; }
  };
  const first = $("input,select", form); if (first) first.focus();
  return close;
}
function confirmBox(message, okLabel = "Delete") {
  return new Promise((resolve) => {
    openModal({ title: "Please confirm", body: `<p>${esc(message)}</p>`, submit: okLabel,
      onSubmit: async () => resolve(true), onClose: () => resolve(false) });
  });
}
const head = (title, sub, tools = "") => `<header class="page-head"><div><h1>${esc(title)}</h1>${sub ? `<p>${esc(sub)}</p>` : ""}</div><div class="tools">${tools}</div></header>`;
const emptyBox = (msg) => `<div class="empty">${msg}</div>`;
const noClass = (v) => { v.innerHTML = head("No class yet", "") + emptyBox(`Create a class first on the <a href="#/classes">Classes</a> page.`); };

async function loadClasses() {
  S.classes = await api("/classes");
  if (!S.classes.find((c) => c.id === S.classId)) S.classId = S.classes[0] ? S.classes[0].id : null;
  localStorage.setItem("diagno_class", S.classId || "");
}
function picker() {
  if (!S.classes.length) return "";
  return `<label class="pick">Class <select id="classPick">${S.classes.map((c) =>
    `<option value="${c.id}" ${c.id === S.classId ? "selected" : ""}>${esc(c.name)}${S.user.role === "admin" ? " - " + esc(c.teacher) : ""}</option>`).join("")}</select></label>`;
}
function bindPicker() {
  const el = $("#classPick");
  if (el) el.onchange = () => { S.classId = Number(el.value); localStorage.setItem("diagno_class", S.classId); route(); };
}
const heat = (score) => `hsl(${Math.round(Math.max(0, Math.min(100, score)) * 1.2)} 68% 82%)`;

/* ---------------------------------------------------------------- auth + shell */
function renderLogin() {
  $("#app").innerHTML = `<div class="login"><section class="login-art"><h1>Diagno</h1>
    <p class="big">Find the topics your students will struggle with, <em>before</em> the exam does.</p>
    <ul><li>Upload quiz scores as a CSV file</li><li>The AI flags weak topics and explains why</li><li>Download a PDF report for a student or a whole class</li></ul></section>
    <form class="login-form" id="loginForm"><h2>Log in</h2>
    <label>Email<input name="email" type="email" required autocomplete="username"></label>
    <label>Password<input name="password" type="password" required autocomplete="current-password"></label>
    <p class="form-error" id="loginErr" hidden></p><button class="btn primary wide">Log in</button>
    ${S.config.demo_logins ? `<div class="demo"><p class="muted">Demo accounts:</p>
    <button type="button" class="chip" data-e="guru@diagno.my" data-p="guru123">Teacher</button>
    <button type="button" class="chip" data-e="admin@diagno.my" data-p="admin123">Administrator</button></div>`
      : `<p class="muted" style="margin-top:22px;font-size:13px">Use the login details you were given.</p>`}</form></div>`;
  const f = $("#loginForm");
  f.querySelectorAll(".chip").forEach((b) => (b.onclick = () => { f.elements.email.value = b.dataset.e; f.elements.password.value = b.dataset.p; }));
  f.onsubmit = async (e) => {
    e.preventDefault();
    const err = $("#loginErr"); err.hidden = true;
    try {
      const r = await api("/login", { method: "POST", body: { email: f.elements.email.value, password: f.elements.password.value } });
      S.token = r.token; localStorage.setItem("diagno_token", r.token);
      location.hash = "#/dashboard"; boot();
    } catch (ex) { err.textContent = ex.message; err.hidden = false; }
  };
}
function logout(silent) {
  localStorage.removeItem("diagno_token"); S.token = null; S.user = null; renderLogin();
  if (!silent) toast("You are logged out.");
}
function renderShell() {
  const nav = [["dashboard", "Dashboard"], ["classes", "Classes"], ["students", "Students"], ["upload", "Upload marks"],
    ["analysis", "AI analysis"], ["reports", "Reports"], ["model", "AI model"], ["review", "Expert review"]];
  if (S.user.role === "admin") nav.push(["admin", "Admin"]);
  $("#app").innerHTML = `<div class="shell"><aside class="side"><a class="brand" href="#/dashboard">Diagno</a>
    <nav id="nav" aria-label="Main">${nav.map(([k, l]) => `<a href="#/${k}" data-k="${k}">${l}</a>`).join("")}</nav>
    <div class="who"><strong>${esc(S.user.name)}</strong><span>${S.user.role === "admin" ? "Administrator" : "Mathematics teacher"}</span>
    <button class="link" id="logout">Log out</button></div></aside><main id="view" tabindex="-1"></main></div>`;
  $("#logout").onclick = () => logout();
}

/* ---------------------------------------------------------------- router */
const ROUTES = {};
async function route() {
  if (!S.user) return;
  let key = (location.hash.replace(/^#\//, "") || "dashboard").split("?")[0];
  if (!ROUTES[key] || (key === "admin" && S.user.role !== "admin")) key = "dashboard";
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("on", a.dataset.k === key));
  const v = $("#view");
  v.innerHTML = `<p class="muted">Loading...</p>`;
  try { await ROUTES[key](v); bindPicker(); }
  catch (e) { v.innerHTML = `<h1>Something went wrong</h1><p class="err">${esc(e.message)}</p>`; }
}
window.addEventListener("hashchange", route);

/* ---------------------------------------------------------------- dashboard */
ROUTES.dashboard = async (v) => {
  const d = await api("/dashboard");
  const sorted = Object.entries(d.topic_weak_pct).sort((a, b) => b[1] - a[1]);
  const lede = d.n_analysed
    ? `${d.n_high_risk} of ${d.n_analysed} analysed students have four or more topics flagged as weak.`
    : "No analysis yet. Upload marks, then run the AI analysis to see who needs help first.";
  v.innerHTML = `<header class="page"><h1>Hello, ${esc(S.user.name.split(" ").slice(0, 2).join(" "))}</h1><p class="lede">${esc(lede)}</p></header>
  <div class="split"><section><h2>Topics where most students are weak</h2>${d.n_analysed
    ? sorted.map(([c, p]) => `<div class="bar"><span>${esc(S.topicName[c])}</span><div class="track"><i style="width:${p}%"></i></div><b>${p}%</b></div>`).join("") +
      `<p class="muted" style="font-size:13px">Share of analysed students flagged weak in each topic.</p>`
    : emptyBox("Results appear here after your first analysis.")}</section>
  <section><h2>Students needing attention</h2>${d.at_risk.length ? `<div class="tablewrap"><table><thead><tr><th>Student</th><th>Class</th><th class="num">Weak topics</th></tr></thead><tbody>${
      d.at_risk.map((s) => `<tr><td>${esc(s.name)}</td><td>${esc(s.class)}</td><td class="num">${s.n_weak} of 8</td></tr>`).join("")}</tbody></table></div>`
      : emptyBox("No high-risk students at the moment.")}</section></div>
  <section><h2>Your classes</h2>${d.classes.length ? `<div class="tablewrap"><table><thead><tr><th>Class</th><th class="num">Students</th><th class="num">Analysed</th><th class="num">High risk</th><th>Last analysis</th><th></th></tr></thead><tbody>${
    d.classes.map((c) => `<tr><td><strong>${esc(c.name)}</strong></td><td class="num">${c.students}</td><td class="num">${c.analysed}</td><td class="num">${c.high_risk}</td><td>${esc(c.run_at || "Not yet")}</td><td class="acts"><button class="btn small" data-go="${c.id}">Open analysis</button></td></tr>`).join("")}</tbody></table></div>`
    : emptyBox(`You have no classes yet. <a href="#/classes">Add your first class</a>.`)}</section>
  <p class="note">AI model accuracy ${pct(d.model.accuracy)}, F1 ${d.model.f1.toFixed(2)} on held-out test data. This is synthetic data, so treat these numbers as a baseline. See the <a href="#/model">AI model</a> page.</p>`;
  v.querySelectorAll("[data-go]").forEach((b) => (b.onclick = () => { S.classId = Number(b.dataset.go); localStorage.setItem("diagno_class", S.classId); location.hash = "#/analysis"; }));
};

/* ---------------------------------------------------------------- classes */
ROUTES.classes = async (v) => {
  await loadClasses();
  const teachers = S.user.role === "admin" ? (await api("/users")).filter((u) => u.role === "teacher" && u.active) : [];
  const form = (c = {}) => `<label>Class name<input name="name" required maxlength="40" value="${esc(c.name || "")}" placeholder="e.g. 4A"></label>
    <div class="row2"><label>Form<input name="form" type="number" min="1" max="6" value="${c.form || 4}"></label><label>Year<input name="year" type="number" min="2000" max="2100" value="${c.year || new Date().getFullYear()}"></label></div>
    ${S.user.role === "admin" ? `<label>Teacher<select name="teacher_id">${teachers.map((t) => `<option value="${t.id}" ${t.id === c.teacher_id ? "selected" : ""}>${esc(t.name)}</option>`).join("")}</select></label>` : ""}`;
  const payload = (d) => ({ name: d.name, form: Number(d.form), year: Number(d.year), teacher_id: d.teacher_id ? Number(d.teacher_id) : null });
  v.innerHTML = head("Classes", "Create and manage your mathematics classes.", `<button class="btn primary" id="add">Add class</button>`) +
    (S.classes.length ? `<div class="tablewrap"><table><thead><tr><th>Class</th><th>Form</th><th>Year</th><th>Teacher</th><th class="num">Students</th><th></th></tr></thead><tbody>${
      S.classes.map((c) => `<tr><td><strong>${esc(c.name)}</strong></td><td>${c.form}</td><td>${c.year}</td><td>${esc(c.teacher)}</td><td class="num">${c.students}</td>
      <td class="acts"><button class="btn small" data-a="open" data-id="${c.id}">Students</button><button class="btn small" data-a="edit" data-id="${c.id}">Edit</button><button class="btn small danger" data-a="del" data-id="${c.id}">Delete</button></td></tr>`).join("")}</tbody></table></div>`
      : emptyBox("No classes yet. Add one to start."));
  $("#add").onclick = () => openModal({ title: "Add class", body: form(), onSubmit: async (d) => { await api("/classes", { method: "POST", body: payload(d) }); toast("Class added."); route(); } });
  v.onclick = async (e) => {
    const b = e.target.closest("button[data-a]"); if (!b) return;
    const c = S.classes.find((x) => x.id === Number(b.dataset.id));
    if (b.dataset.a === "open") { S.classId = c.id; localStorage.setItem("diagno_class", c.id); location.hash = "#/students"; }
    if (b.dataset.a === "edit") openModal({ title: "Edit class", body: form(c), onSubmit: async (d) => { await api(`/classes/${c.id}`, { method: "PUT", body: payload(d) }); toast("Class updated."); route(); } });
    if (b.dataset.a === "del" && await confirmBox(`Delete class ${c.name} with all its students, marks and reports? This cannot be undone.`))
      act(async () => { await api(`/classes/${c.id}`, { method: "DELETE" }); toast("Class deleted."); route(); });
  };
};

/* ---------------------------------------------------------------- students */
ROUTES.students = async (v) => {
  await loadClasses();
  if (!S.classId) return noClass(v);
  const list = await api(`/classes/${S.classId}/students`);
  const stForm = (s = {}) => `<label>Full name<input name="name" required minlength="2" value="${esc(s.name || "")}"></label>
    <div class="row2"><label>Matric number<input name="matric" value="${esc(s.matric || "")}"></label>
    <label>Gender<select name="gender"><option value="">-</option><option ${s.gender === "Male" ? "selected" : ""}>Male</option><option ${s.gender === "Female" ? "selected" : ""}>Female</option></select></label></div>`;
  v.innerHTML = head("Students", "Latest score per topic. Scores below 50 are shown in red.", picker() + `<button class="btn primary" id="add">Add student</button>`) +
    (list.length ? `<div class="tablewrap"><table><thead><tr><th>Name</th><th>Matric</th>${S.codes.map((c) => `<th class="num" title="${esc(S.topicName[c])}">${SHORT[c]}</th>`).join("")}<th></th></tr></thead><tbody>${
      list.map((s) => `<tr><td>${esc(s.name)}</td><td>${esc(s.matric || "-")}</td>${S.codes.map((c) => {
        const x = s.scores[c]; return `<td class="num ${x < 50 ? "low" : ""}">${x ?? "-"}</td>`; }).join("")}
      <td class="acts"><button class="btn small" data-a="marks" data-id="${s.id}">Scores</button><button class="btn small" data-a="edit" data-id="${s.id}">Edit</button><button class="btn small danger" data-a="del" data-id="${s.id}">Delete</button></td></tr>`).join("")}</tbody></table></div>`
      : emptyBox(`No students in this class yet. Add one, or <a href="#/upload">upload a CSV</a>.`));
  $("#add").onclick = () => openModal({ title: "Add student", body: stForm(), onSubmit: async (d) => { await api(`/classes/${S.classId}/students`, { method: "POST", body: d }); toast("Student added."); route(); } });
  v.onclick = async (e) => {
    const b = e.target.closest("button[data-a]"); if (!b) return;
    const s = list.find((x) => x.id === Number(b.dataset.id));
    if (b.dataset.a === "edit") openModal({ title: "Edit student", body: stForm(s), onSubmit: async (d) => { await api(`/students/${s.id}`, { method: "PUT", body: d }); toast("Student updated."); route(); } });
    if (b.dataset.a === "del" && await confirmBox(`Delete ${s.name} and all their marks and reports?`))
      act(async () => { await api(`/students/${s.id}`, { method: "DELETE" }); toast("Student deleted."); route(); });
    if (b.dataset.a === "marks") {
      const body = `<div class="row2"><label>Assessment<input name="assessment" required value="Quiz 1" maxlength="40"></label><label>Date<input name="taken_on" type="date" value="${new Date().toISOString().slice(0, 10)}"></label></div>
        <div class="row4">${S.codes.map((c) => `<label>${SHORT[c]}<input name="${c}" type="number" min="0" max="100" step="1" value="${s.scores[c] ?? ""}"></label>`).join("")}</div>
        <p class="muted" style="font-size:13px">Saving with an existing assessment name updates those scores. Scores are 0 to 100.</p>`;
      openModal({ title: `Scores for ${s.name}`, body, onSubmit: async (d) => {
        const scores = {}; S.codes.forEach((c) => { if (d[c] !== "") scores[c] = Number(d[c]); });
        await api(`/students/${s.id}/marks`, { method: "POST", body: { assessment: d.assessment, taken_on: d.taken_on || null, scores } });
        toast("Scores saved."); route(); } });
    }
  };
};

/* ---------------------------------------------------------------- upload */
ROUTES.upload = async (v) => {
  await loadClasses();
  if (!S.classId) return noClass(v);
  v.innerHTML = head("Upload marks", "Add a whole class of topic scores from one CSV file.", picker()) +
    `<div class="split"><section><h2>1. Choose the file</h2><form id="upForm">
      <label>Assessment name<input name="assessment" value="Quiz 2" maxlength="40" required></label>
      <label>CSV file<input name="file" type="file" accept=".csv" required></label>
      <button class="btn primary">Upload and save</button></form><p id="upMsg"></p></section>
    <section><h2>Required format</h2><p>One row per student. Columns:</p>
      <p><code>student_name, matric, ${S.codes.join(", ")}</code></p>
      <p>Scores are numbers from 0 to 100. Students are matched by matric number or name; new names are added to the class. Existing scores for the same assessment name are updated.</p>
      <p><a href="/api/template.csv" download>Download the CSV template</a></p></section></div>`;
  $("#upForm").onsubmit = async (e) => {
    e.preventDefault();
    const f = e.target, btn = $("button", f), out = $("#upMsg");
    const fd = new FormData(); fd.append("file", f.elements.file.files[0]); fd.append("assessment", f.elements.assessment.value);
    btn.disabled = true; out.innerHTML = "";
    try {
      const r = await api(`/classes/${S.classId}/upload-csv`, { method: "POST", form: fd });
      out.innerHTML = `<div class="detail"><strong>${r.imported} students saved</strong> as "${esc(r.assessment)}"${r.created_students ? `, ${r.created_students} new` : ""}.
        ${r.errors.length ? `<p class="err">${r.errors.length} row(s) skipped:</p><ul>${r.errors.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
        <p><a class="btn primary" href="#/analysis">Run the AI analysis</a></p></div>`;
      toast("Upload complete.");
    } catch (ex) { out.innerHTML = `<p class="form-error">${esc(ex.message)}</p>`; }
    btn.disabled = false;
  };
};

/* ---------------------------------------------------------------- analysis */
ROUTES.analysis = async (v) => {
  await loadClasses();
  if (!S.classId) return noClass(v);
  let d = await api(`/classes/${S.classId}/analysis`);
  let picked = null;
  const draw = () => {
    const tools = picker() + `<button class="btn primary" id="run">Run AI analysis</button>` + (d ? `<button class="btn" id="cls">Class report (PDF)</button>` : "");
    let body;
    if (!d) body = emptyBox("No analysis has been run for this class yet. Select Run AI analysis.");
    else {
      body = `<p class="lede">${d.n_with_weak} of ${d.n_analysed} students have at least one topic flagged. ${d.n_high_risk} are high risk (four or more topics). Analysed ${esc(d.run_at)}.</p>
      ${d.incomplete.length ? `<p class="err">Not analysed (missing scores): ${esc(d.incomplete.join(", "))}</p>` : ""}
      <section><div class="tablewrap" style="padding:10px 14px"><table class="heat"><thead><tr><th>Student</th>${S.codes.map((c) => `<th title="${esc(S.topicName[c])}">${SHORT[c]}</th>`).join("")}<th>Risk</th></tr></thead><tbody>${
        d.students.map((s) => `<tr class="${picked === s.student_id ? "sel" : ""}"><td class="name"><button data-sid="${s.student_id}">${esc(s.name)}</button></td>${S.codes.map((c) => {
          const t = s.topics[c]; return `<td class="hm ${t.weak ? "weak" : ""}" style="background:${heat(t.score)}" title="${esc(S.topicName[c])}: weak-risk ${pct(t.prob)}">${t.score}</td>`; }).join("")}<td><span class="chip ${s.risk}">${s.risk}</span></td></tr>`).join("")}</tbody></table></div>
        <p class="legend"><span><i class="sw" style="background:${heat(20)}"></i>low score</span><span><i class="sw" style="background:${heat(55)}"></i>middle</span><span><i class="sw" style="background:${heat(90)}"></i>high score</span><span><i class="sw" style="box-shadow:inset 0 0 0 2.5px var(--ink)"></i>outlined = AI flags as weak</span><span>Select a student name for the reasons.</span></p></section>
      <div id="detail"></div>
      <section><h2>Student groups</h2>${d.clusters.map((c) => `<div class="cluster"><b>${esc(c.name)} (${c.students.length})</b><span class="muted">${esc(c.students.slice(0, 10).join(", "))}${c.students.length > 10 ? ` and ${c.students.length - 10} more` : ""}</span></div>`).join("")}</section>
      <p class="note">Weak-risk is the model's estimate that the student will score below 50 in that topic in the next assessment, using all eight current topic scores. Explanations use ${esc(d.explain_method)}.</p>`;
    }
    v.innerHTML = head("AI analysis", "Which topics each student is likely to struggle with.", tools) + body;
    bindPicker();
    $("#run").onclick = () => act(async () => {
      const b = $("#run"); b.disabled = true; b.textContent = "Analysing...";
      try { d = await api(`/classes/${S.classId}/analyze`, { method: "POST" }); picked = null; toast("Analysis complete."); }
      finally { draw(); }
    });
    if (d) {
      $("#cls").onclick = () => act(async () => { const r = await api(`/classes/${S.classId}/reports/class`, { method: "POST" }); await downloadReport(r.id, r.file_name); toast("Class report downloaded."); });
      v.querySelectorAll("[data-sid]").forEach((b) => (b.onclick = () => { picked = Number(b.dataset.sid); showDetail(); v.querySelectorAll(".heat tr").forEach((r) => r.classList.remove("sel")); b.closest("tr").classList.add("sel"); }));
      if (picked) showDetail();
    }
  };
  const showDetail = () => {
    const s = d.students.find((x) => x.student_id === picked); if (!s) return;
    $("#detail").innerHTML = `<div class="detail"><h2>${esc(s.name)}</h2><p class="muted">${esc(s.cluster_name)}. Risk <span class="chip ${s.risk}">${s.risk}</span> with ${s.n_weak} of 8 topics flagged.</p>
      <div class="tablewrap"><table><thead><tr><th>Topic</th><th class="num">Score</th><th class="num">Weak-risk</th><th>Status</th><th>Main reasons</th></tr></thead><tbody>${S.codes.map((c) => {
        const t = s.topics[c]; return `<tr><td>${esc(S.topicName[c])}</td><td class="num ${t.score < 50 ? "low" : ""}">${t.score}</td><td class="num">${pct(t.prob)}</td><td><span class="chip ${t.weak ? "bad" : "ok"}">${t.weak ? "Weak" : "OK"}</span></td>
        <td class="factors">${t.weak ? (t.factors.length ? t.factors.map((f) => `${esc(f.name)} (${f.score})`).join(", ") : "overall score pattern") : ""}</td></tr>`; }).join("")}</tbody></table></div>
      <p><button class="btn primary" id="pdfStu">Download student report (PDF)</button></p></div>`;
    $("#pdfStu").onclick = () => act(async () => { const r = await api(`/students/${s.student_id}/reports`, { method: "POST" }); await downloadReport(r.id, r.file_name); toast("Student report downloaded."); });
    $("#detail").scrollIntoView({ behavior: "smooth", block: "nearest" });
  };
  draw();
};

/* ---------------------------------------------------------------- reports */
ROUTES.reports = async (v) => {
  const list = await api("/reports");
  v.innerHTML = head("Reports", "PDF reports you have generated. Create new ones from the AI analysis page.") +
    (list.length ? `<div class="tablewrap"><table><thead><tr><th>Type</th><th>For</th><th>Created</th><th>By</th><th></th></tr></thead><tbody>${
      list.map((r) => `<tr><td>${r.kind === "class" ? "Class" : "Student"}</td><td>${esc(r.student || "Class " + r.class)}${r.student ? ` <span class="muted">(${esc(r.class)})</span>` : ""}</td><td>${esc(r.created_at)}</td><td>${esc(r.created_by)}</td>
      <td class="acts"><button class="btn small" data-a="dl" data-id="${r.id}">Download</button><button class="btn small danger" data-a="del" data-id="${r.id}">Delete</button></td></tr>`).join("")}</tbody></table></div>`
      : emptyBox(`No reports yet. Go to <a href="#/analysis">AI analysis</a> and download a student or class report.`));
  v.onclick = async (e) => {
    const b = e.target.closest("button[data-a]"); if (!b) return;
    const r = list.find((x) => x.id === Number(b.dataset.id));
    if (b.dataset.a === "dl") act(() => downloadReport(r.id, r.file_name));
    if (b.dataset.a === "del" && await confirmBox("Delete this report file?")) act(async () => { await api(`/reports/${r.id}`, { method: "DELETE" }); toast("Report deleted."); route(); });
  };
};

/* ---------------------------------------------------------------- model */
ROUTES.model = async (v) => {
  const m = await api("/model-info");
  const row = (n, s) => `<tr><td>${esc(n)}</td><td class="num">${pct(s.accuracy)}</td><td class="num">${pct(s.precision)}</td><td class="num">${pct(s.recall)}</td><td class="num">${s.f1.toFixed(2)}</td></tr>`;
  v.innerHTML = head("AI model", "How the analysis works and how well it performs.") +
    `<p class="lede">The Random Forest looks at a student's eight current topic scores and estimates the chance of scoring below 50 in each topic next time. K-Means groups students with similar profiles. ${esc(m.explain_method)} explains each flag.</p>
    <section><h2>Model comparison on the held-out test set</h2><div class="tablewrap"><table><thead><tr><th>Model</th><th class="num">Accuracy</th><th class="num">Precision</th><th class="num">Recall</th><th class="num">F1</th></tr></thead><tbody>${
      Object.entries(m.comparison).map(([n, s]) => row(n, s)).join("")}</tbody></table></div>
      <p class="note">Averages over the eight topic labels. ${m.dataset.train} training and ${m.dataset.test} test students. Trained ${esc(m.trained_at)}. Data type: ${esc(m.dataset.type)}.
      On this simulated data the Random Forest is close to the simple baselines rather than clearly better, so report the comparison honestly and re-test on real class data.</p></section>
    <section><h2>Random Forest per topic</h2><div class="tablewrap"><table><thead><tr><th>Topic</th><th class="num">Accuracy</th><th class="num">Precision</th><th class="num">Recall</th><th class="num">F1</th></tr></thead><tbody>${
      Object.entries(m.per_topic).map(([c, s]) => row(m.topic_names[c], s)).join("")}</tbody></table></div></section>
    <section><h2>Student groups (K-Means, k = ${m.kmeans.k})</h2>${Object.values(m.clusters).map((c) => `<div class="cluster"><b>${esc(c.name)}</b><span class="muted">${c.size} students in the training data</span></div>`).join("")}</section>`;
};

/* ---------------------------------------------------------------- expert review */
async function downloadFile(path, name) {
  const blob = await api(path, { blob: true });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}
const fmt = (x) => (x === null || x === undefined ? "n/a" : x);
const pc = (x) => (x === null || x === undefined ? "n/a" : Math.round(x * 100) + "%");

async function renderReviewResults(el) {
  const r = await api("/review/results");
  const hdr = `<thead><tr><th>Comparison</th><th class="num">Checks</th><th class="num">Agreement</th><th class="num">Precision</th><th class="num">Recall</th><th class="num">F1</th><th class="num">Kappa</th></tr></thead>`;
  const row = (label, s) => s ? `<tr><td>${esc(label)}</td><td class="num">${s.n}</td><td class="num">${pc(s.agreement)}</td><td class="num">${pc(s.precision)}</td><td class="num">${pc(s.recall)}</td><td class="num">${fmt(s.f1)}</td><td class="num">${fmt(s.kappa)}</td></tr>` : "";
  const tbl = (rows) => `<div class="tablewrap"><table>${hdr}<tbody>${rows}</tbody></table></div>`;
  let h = `<section><h2>Study results (admin only)</h2><p class="muted" style="max-width:80ch">${r.total_profiles} made-up profiles, 8 topics each. Precision and recall treat the teacher's answers as the reference. Kappa corrects agreement for chance (1 is perfect, 0 is no better than chance).</p>`;
  h += `<h3>Each reviewer</h3>` + (r.reviewers.length ? `<div class="tablewrap"><table><thead><tr><th>Reviewer</th><th class="num">Profiles done</th><th class="num">AI agreement</th><th class="num">AI kappa</th><th class="num">Rule agreement</th><th class="num">Rule kappa</th></tr></thead><tbody>${
    r.reviewers.map((e) => `<tr><td>${esc(e.name)}</td><td class="num">${e.done} of ${r.total_profiles}</td><td class="num">${e.ai ? pc(e.ai.agreement) : "n/a"}</td><td class="num">${e.ai ? fmt(e.ai.kappa) : "n/a"}</td><td class="num">${e.rule ? pc(e.rule.agreement) : "n/a"}</td><td class="num">${e.rule ? fmt(e.rule.kappa) : "n/a"}</td></tr>`).join("")}</tbody></table></div>`
    : emptyBox("No answers yet. Ask a teacher to complete the profiles, or complete them yourself to test."));
  if (r.pooled) {
    h += `<h3>Teachers compared with the AI (${r.pooled.n_reviewers} reviewer(s) who finished all profiles)</h3>` + tbl(row("AI vs teachers", r.pooled.ai) + row("Rule (score below 50) vs teachers", r.pooled.rule) + row("Teacher 1 vs Teacher 2", r.inter_rater));
    h += `<h3>AI agreement with teachers, per topic</h3><div class="tablewrap"><table><thead><tr><th>Topic</th><th class="num">Agreement</th><th class="num">Kappa</th></tr></thead><tbody>${
      S.codes.map((c) => `<tr><td>${esc(S.topicName[c])}</td><td class="num">${pc(r.pooled.per_topic[c].agreement)}</td><td class="num">${fmt(r.pooled.per_topic[c].kappa)}</td></tr>`).join("")}</tbody></table></div>`;
  }
  h += `<h3>Check against the simulated outcome (no teacher needed)</h3>` + tbl(row("AI vs simulated outcome", r.ai_vs_simulated) + row("Rule vs simulated outcome", r.rule_vs_simulated));
  h += `<p class="note">The simulated outcome comes from the same simulation that created the training data, so this check shows how well the model learned the simulation. It does not show accuracy in a real school. The teacher comparison is the independent evidence.</p>
    <p><button class="btn" id="rvExport">Export all answers (CSV)</button></p></section>`;
  el.innerHTML = h;
  $("#rvExport").onclick = () => act(() => downloadFile("/review/export.csv", "expert_review_results.csv"));
}

ROUTES.review = async (v) => {
  const d = await api("/review/profiles");
  const full = (p) => p.mine && Object.keys(p.mine).length === S.codes.length;
  let cur = Math.max(0, d.profiles.findIndex((p) => !full(p)));
  v.innerHTML = `<div id="rvMain"></div>${S.user.role === "admin" ? `<div id="rvAdmin"></div>` : ""}`;
  const m = $("#rvMain", v);
  const draw = () => {
    const done = d.profiles.filter(full).length, p = d.profiles[cur];
    const share = d.total ? Math.round((100 * done) / d.total) : 0;
    m.innerHTML = head("Expert review", "Help check the AI. This takes about 30 minutes.",
      `<button class="btn" id="rvDl">Download my answers (CSV)</button><button class="btn danger" id="rvReset">Start over</button>`) +
      `<p class="lede" style="font-size:17px">These are made-up score profiles, not real students. For each profile, tick the topics where you think the student will probably score below 50 in the next assessment. You will not see the AI's answer.</p>
      <div class="rvbar" role="progressbar" aria-label="Progress" aria-valuenow="${share}" aria-valuemin="0" aria-valuemax="100"><i style="width:${share}%"></i></div>
      <p class="muted">${done} of ${d.total} profiles done${d.total && done === d.total ? ". All done, thank you!" : ""}</p>` +
      (p ? `<div class="detail"><h2>${esc(p.label)} <span class="muted" style="font-size:15px">(${cur + 1} of ${d.total})</span></h2><div>${
        S.codes.map((c) => `<label class="rvrow"><span class="rvname">${esc(S.topicName[c])}</span><span class="rvscore" style="background:${heat(p.scores[c])}">${p.scores[c]}</span><span class="rvtick"><input type="checkbox" name="${c}" ${p.mine && p.mine[c] ? "checked" : ""}> Needs attention</span></label>`).join("")}</div>
        <p style="margin-top:14px"><button class="btn" id="rvPrev" ${cur === 0 ? "disabled" : ""}>Back</button> <button class="btn primary" id="rvSave">${cur === d.total - 1 ? "Save" : "Save and next"}</button></p></div>
        <div class="rvjump">${d.profiles.map((q, i) => `<button class="${full(q) ? "done" : ""} ${i === cur ? "now" : ""}" data-i="${i}" aria-label="Profile ${i + 1}">${i + 1}</button>`).join("")}</div>`
        : emptyBox("No review profiles found."));
    $("#rvDl").onclick = () => act(() => downloadFile("/review/mine.csv", "my_review_answers.csv"));
    $("#rvReset").onclick = async () => {
      if (await confirmBox("Delete all your answers and start again?", "Start over"))
        act(async () => { await api("/review/mine", { method: "DELETE" }); d.profiles.forEach((q) => (q.mine = null)); cur = 0; toast("Your answers were cleared."); draw(); if (S.user.role === "admin") renderReviewResults($("#rvAdmin", v)); });
    };
    if (!p) return;
    $("#rvPrev").onclick = () => { cur = Math.max(0, cur - 1); draw(); };
    $("#rvSave").onclick = () => act(async () => {
      const attention = S.codes.filter((c) => $(`input[name="${c}"]`, m).checked);
      await api(`/review/profiles/${p.id}`, { method: "POST", body: { attention } });
      p.mine = Object.fromEntries(S.codes.map((c) => [c, attention.includes(c)]));
      if (cur < d.total - 1) cur += 1; else toast("Saved. All profiles are done, thank you!");
      draw(); window.scrollTo(0, 0);
      if (S.user.role === "admin") renderReviewResults($("#rvAdmin", v));
    });
    m.querySelectorAll(".rvjump button").forEach((b) => (b.onclick = () => { cur = Number(b.dataset.i); draw(); }));
  };
  draw();
  if (S.user.role === "admin") await renderReviewResults($("#rvAdmin", v));
};

/* ---------------------------------------------------------------- admin */
ROUTES.admin = async (v) => {
  const [users, logs] = await Promise.all([api("/users"), api("/logs")]);
  const form = (u = {}) => `<label>Full name<input name="name" required minlength="2" value="${esc(u.name || "")}"></label>
    <label>Email<input name="email" type="email" required value="${esc(u.email || "")}"></label>
    <label>${u.id ? "New password (leave empty to keep)" : "Password (min 6 characters)"}<input name="password" type="password" minlength="6" ${u.id ? "" : "required"}></label>
    <div class="row2"><label>Role<select name="role"><option value="teacher" ${u.role === "teacher" ? "selected" : ""}>Teacher</option><option value="admin" ${u.role === "admin" ? "selected" : ""}>Administrator</option></select></label>
    <label>Status<select name="active"><option value="true" ${u.active !== false ? "selected" : ""}>Active</option><option value="false" ${u.active === false ? "selected" : ""}>Deactivated</option></select></label></div>`;
  const payload = (d) => ({ name: d.name, email: d.email, password: d.password || null, role: d.role, active: d.active === "true" });
  v.innerHTML = head("Admin", "Manage accounts and review activity.", `<button class="btn primary" id="add">Add user</button>`) +
    `<section><h2>Accounts</h2><div class="tablewrap"><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th class="num">Classes</th><th>Status</th><th></th></tr></thead><tbody>${
      users.map((u) => `<tr><td>${esc(u.name)}</td><td>${esc(u.email)}</td><td>${u.role === "admin" ? "Administrator" : "Teacher"}</td><td class="num">${u.classes}</td><td><span class="chip ${u.active ? "ok" : "bad"}">${u.active ? "Active" : "Deactivated"}</span></td>
      <td class="acts"><button class="btn small" data-a="edit" data-id="${u.id}">Edit</button><button class="btn small danger" data-a="del" data-id="${u.id}">Delete</button></td></tr>`).join("")}</tbody></table></div></section>
    <section><h2>Recent activity</h2><div class="tablewrap"><table><thead><tr><th>When</th><th>User</th><th>Action</th><th>Detail</th></tr></thead><tbody>${
      logs.map((l) => `<tr><td>${esc(l.at)}</td><td>${esc(l.user)}</td><td>${esc(l.action)}</td><td>${esc(l.detail)}</td></tr>`).join("")}</tbody></table></div></section>`;
  $("#add").onclick = () => openModal({ title: "Add user", body: form(), onSubmit: async (d) => { await api("/users", { method: "POST", body: payload(d) }); toast("User added."); route(); } });
  v.onclick = async (e) => {
    const b = e.target.closest("button[data-a]"); if (!b) return;
    const u = users.find((x) => x.id === Number(b.dataset.id));
    if (b.dataset.a === "edit") openModal({ title: "Edit user", body: form(u), onSubmit: async (d) => { await api(`/users/${u.id}`, { method: "PUT", body: payload(d) }); toast("User updated."); route(); } });
    if (b.dataset.a === "del" && await confirmBox(`Delete the account of ${u.name}?`)) act(async () => { await api(`/users/${u.id}`, { method: "DELETE" }); toast("User deleted."); route(); });
  };
};

/* ---------------------------------------------------------------- start */
async function boot() {
  try { S.config = await (await fetch("/api/public-config")).json(); } catch (e) { /* keep defaults */ }
  if (!S.token) return renderLogin();
  try {
    const me = await api("/me"); S.user = me; S.school = me.school;
    const topics = await api("/topics");
    S.codes = topics.map((t) => t.code); S.topicName = Object.fromEntries(topics.map((t) => [t.code, t.name]));
  } catch (e) { if (S.token) logout(true); return; }
  renderShell();
  if (!location.hash) location.hash = "#/dashboard";
  route();
}
boot();
