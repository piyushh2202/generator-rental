/* Generator Rental Manager: front-end logic. Talks to the Flask API. */
"use strict";

const $ = id => document.getElementById(id);
const isAdmin = window.APP.role === "admin";
const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const inr = n => "₹" + (Math.round(n) || 0).toLocaleString("en-IN");
const dayOf = d => d ? new Date(d + "T00:00:00").toLocaleDateString("en-IN", {weekday: "long"}) : "";
const fd = d => new Date(d + "T00:00:00").toLocaleDateString("en-IN", {day: "2-digit", month: "short", year: "numeric"});

let bookings = [], gens = [], pending = {clients: [], total: 0};
let editId = null, armed = null, lastSnapshot = "";

/* ------------------------------------------------------------------ API */
async function api(method, url, body) {
  const res = await fetch(url, {
    method,
    headers: {"Content-Type": "application/json", "X-Requested-With": "fetch"},
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = {};
  try { data = await res.json(); } catch (e) {}
  if (res.status === 401) { location.href = "/login"; throw new Error("Please sign in again."); }
  if (!res.ok) throw new Error(data.error || "Something went wrong.");
  return data;
}

function setStatus(ok) {
  $("st").textContent = ok ? "✓ Saved on server" : "Connection problem: retrying…";
  $("st").style.color = ok ? "var(--ok)" : "var(--bad)";
}

/* Load everything. Re-draw only if something changed (so typing isn't interrupted). */
async function loadAll(force) {
  try {
    const [b, g, p] = await Promise.all([api("GET", "/api/bookings"), api("GET", "/api/generators"), api("GET", "/api/pending")]);
    setStatus(true);
    const snap = JSON.stringify([b, g, p]);
    if (!force && snap === lastSnapshot) return;
    lastSnapshot = snap;
    bookings = b; gens = g; pending = p;
    fillGens(); render();
  } catch (e) { setStatus(false); }
}
setInterval(() => { if (!document.hidden) loadAll(false); }, 15000);   // see other people's changes
document.addEventListener("visibilitychange", () => { if (!document.hidden) loadAll(false); });

/* ------------------------------------------------------------------ form */
function fillGens() {
  const opts = gens.map(g => `<option value="${g.id}">${esc(g.name)}</option>`).join("");
  const cur = $("gen").value, cf = $("fg").value;
  $("gen").innerHTML = opts;
  $("fg").innerHTML = '<option value="">All generators</option>' + opts;
  if (gens.some(g => String(g.id) === cur)) $("gen").value = cur;
  if (gens.some(g => String(g.id) === cf)) $("fg").value = cf;
}

function showMsg(kind, text) { $("avail").innerHTML = `<div class="msg ${kind}">${esc(text)}</div>`; }

async function checkSlot() {
  $("day").value = dayOf($("date").value);
  const g = $("gen").value, d = $("date").value, s = $("shift").value;
  if (!g || !d) { $("avail").innerHTML = ""; return true; }
  try {
    const q = new URLSearchParams({generator_id: g, date: d, shift: s, exclude_id: editId || 0});
    const r = await api("GET", "/api/check?" + q);
    if (!r.free) { showMsg("bad", "⚠ " + r.message); return false; }
    const name = $("gen").selectedOptions[0].textContent;
    showMsg("ok", `✓ ${name} is free on ${fd(d)} for ${s}.`);
    return true;
  } catch (e) { return true; }   // the server makes the final decision when saving
}
["date", "shift", "gen"].forEach(i => $(i).addEventListener("input", checkSlot));

function resetForm() {
  editId = null;
  ["name", "phone", "date", "rent"].forEach(i => $(i).value = "");
  $("paid").value = 0; $("day").value = "";
  $("ftitle").textContent = "New booking"; $("save").textContent = "Save booking";
  $("cancel").style.display = "none"; $("avail").innerHTML = "";
}
$("cancel").onclick = resetForm;

$("save").onclick = async () => {
  if (!gens.length) return showMsg("bad", "Add a generator first (Generators tab).");
  const body = {
    client_name: $("name").value, phone: $("phone").value, date: $("date").value, shift: $("shift").value,
    generator_id: $("gen").value, rent: $("rent").value, paid: $("paid").value || 0,
  };
  $("save").disabled = true;
  try {
    await api(editId ? "PUT" : "POST", editId ? "/api/bookings/" + editId : "/api/bookings", body);
    resetForm(); showMsg("ok", "Saved.");
    await loadAll(true);
  } catch (e) { showMsg("bad", e.message); }
  $("save").disabled = false;
};

function startEdit(id) {
  const b = bookings.find(x => x.id === id); if (!b) return;
  editId = id;
  $("name").value = b.client_name; $("phone").value = b.phone; $("date").value = b.date;
  $("shift").value = b.shift; $("gen").value = b.generator_id; $("rent").value = b.rent; $("paid").value = b.paid;
  $("ftitle").textContent = "Edit booking"; $("save").textContent = "Update booking"; $("cancel").style.display = "";
  checkSlot(); scrollTo({top: 0, behavior: "smooth"});
}

async function removeBooking(id) {
  if (armed !== id) { armed = id; render(); return; }       // first click asks "Sure?"
  armed = null;
  try { await api("DELETE", "/api/bookings/" + id); await loadAll(true); }
  catch (e) { showMsg("bad", e.message); render(); }
}

async function receive(id) {
  const v = Number($("rc" + id).value);
  if (!(v > 0)) return;
  try { await api("POST", `/api/bookings/${id}/payment`, {amount: v}); await loadAll(true); }
  catch (e) { alert(e.message); }
}

async function removeGen(id) {
  try { await api("DELETE", "/api/generators/" + id); $("bmsg").innerHTML = ""; await loadAll(true); }
  catch (e) { $("bmsg").innerHTML = `<div class="msg bad">${esc(e.message)}</div>`; }
}

$("addg").onclick = async () => {
  const v = $("newg").value.trim(); if (!v) return;
  try { await api("POST", "/api/generators", {name: v}); $("newg").value = ""; $("bmsg").innerHTML = ""; await loadAll(true); }
  catch (e) { $("bmsg").innerHTML = `<div class="msg bad">${esc(e.message)}</div>`; }
};

/* ------------------------------------------------------------------ drawing the screen */
function render() {
  const q = $("q").value.trim().toLowerCase(), fg = $("fg").value, fm = $("fm").value;
  const list = bookings.filter(b =>
    (!q || b.client_name.toLowerCase().includes(q)) &&
    (!fg || String(b.generator_id) === fg) &&
    (!fm || b.date.startsWith(fm)));

  $("rows").innerHTML = list.length ? list.map(b => `<tr>
      <td>${fd(b.date)}</td><td>${esc(b.day)}</td><td><span class="pill">${esc(b.shift)}</span></td>
      <td>${esc(b.client_name)}${b.phone ? `<br><small style="color:var(--mut)">${esc(b.phone)}</small>` : ""}</td>
      <td>${esc(b.generator)}</td><td>${inr(b.rent)}</td><td>${inr(b.paid)}</td>
      <td class="${b.left > 0 ? "due" : "paid"}">${b.left > 0 ? inr(b.left) : "Paid"}</td>
      <td style="white-space:nowrap"><button class="g" data-a="edit" data-id="${b.id}">Edit</button>
        ${isAdmin ? `<button class="g d" data-a="del" data-id="${b.id}">${armed === b.id ? "Sure? Delete forever" : "Delete"}</button>` : ""}</td>
    </tr>`).join("") : '<tr><td colspan="9" class="empty">No bookings yet.</td></tr>';

  const rent = bookings.reduce((a, b) => a + b.rent, 0), paid = bookings.reduce((a, b) => a + b.paid, 0);
  $("s1").textContent = bookings.length; $("s2").textContent = inr(rent);
  $("s3").textContent = inr(paid); $("s4").textContent = inr(rent - paid);

  $("gp").textContent = inr(pending.total);
  $("byc").innerHTML = pending.clients.length
    ? pending.clients.map(c => `<tr><td>${esc(c.client)}</td><td>${c.bookings}</td><td class="due">${inr(c.due)}</td></tr>`).join("") +
      `<tr><td><b>Total</b></td><td></td><td class="due"><b>${inr(pending.total)}</b></td></tr>`
    : '<tr><td colspan="3" class="empty">No pending money 🎉</td></tr>';

  const owing = bookings.filter(b => b.left > 0).sort((a, b) => a.date.localeCompare(b.date));
  $("pl").innerHTML = owing.length ? owing.map(b => `<tr>
      <td>${esc(b.client_name)}</td><td>${fd(b.date)} (${esc(b.shift)})</td><td>${esc(b.generator)}</td>
      <td>${inr(b.rent)}</td><td class="due">${inr(b.left)}</td>
      <td><div class="mini"><input id="rc${b.id}" type="number" min="1" max="${b.left}" placeholder="₹">
        <button class="g" data-a="recv" data-id="${b.id}">Add</button></div></td></tr>`).join("")
    : '<tr><td colspan="6" class="empty">Nothing pending.</td></tr>';

  $("glist").innerHTML = gens.length ? gens.map(g =>
    `<span class="pill" style="display:inline-block;margin:0 6px 6px 0;padding:6px 10px">${esc(g.name)}
      ${isAdmin ? `<a href="#" data-a="rmgen" data-id="${g.id}" style="color:var(--bad);text-decoration:none">✕</a>` : ""}</span>`).join("")
    : '<div class="empty">No generators yet. Add your first one below.</div>';
}

document.addEventListener("click", e => {
  const t = e.target.closest("[data-a]"); if (!t) return;
  e.preventDefault();
  const id = Number(t.dataset.id);
  ({edit: startEdit, del: removeBooking, recv: receive, rmgen: removeGen})[t.dataset.a](id);
});

document.querySelectorAll(".tab").forEach(t => t.onclick = () => {
  document.querySelectorAll(".tab").forEach(x => x.classList.toggle("on", x === t));
  ["book", "pend", "gen"].forEach(k => $("t-" + k).hidden = k !== t.dataset.t);
});
["q", "fg", "fm"].forEach(i => $(i).addEventListener("input", render));

loadAll(true);
