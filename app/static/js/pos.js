(() => {
"use strict";

const $ = (id) => document.getElementById(id);
const dlg = $("dlg");
const STORE_KEY = "touchone-till-" + TILL.userId;
const ALL = "Item List";

let MENU = null;
let store = null;      // { tickets, active }
let category = "Hot Drinks";
let search = "";
let entry = "";        // number typed on the keypad
let selected = null;   // key of the highlighted order line
let unread = 0;
let payWith = null;    // payment waiting for a table, allergy answer or customer
let placing = false;   // an order is being saved; blocks a second payment
let D = null;          // open dialog: { view, ...its own state }


const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const pence = (n) => Math.round(Number(n) * 100);
const money = (p) => (p < 0 ? "−" : "") + "£" + (Math.abs(p) / 100).toFixed(2);
const time = (t) => new Date(t).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
const dateTime = (t) => new Date(t).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const newKey = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
const btn = (act, label, { v = "", cls = "", on = null, off = false } = {}) =>
  `<button type="button" data-act="${act}" data-v="${esc(v)}" class="${cls}"${on === null ? "" : ` aria-pressed="${!!on}"`}${off ? " disabled" : ""}>${label}</button>`;

async function api(path, body) {
  let r;
  try {
    r = await fetch(TILL.api + path, body === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  } catch { return { error: "No connection to TouchOne.", offline: true }; }
  if (r.redirected) return { error: "You have been logged out. Log in again; this order is saved." };
  try { return await r.json(); } catch { return { error: "Something went wrong. Please try again.", offline: r.status >= 500 }; }
}

let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").classList.add("on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("on"), 3200);
}

// Redraw part of the page without losing keyboard focus
function keepFocus(root, redraw) {
  const f = document.activeElement, inside = root.contains(f) && f.dataset.act;
  const act = inside && f.dataset.act, v = inside && f.dataset.v;
  redraw();
  if (act) [...root.querySelectorAll("[data-act]")].find((b) => b.dataset.act === act && b.dataset.v === v)?.focus({ preventScroll: true });
}


function newTicket(no) {
  return { key: newKey(), no, opened: Date.now(), location: null, table: null, asked: false, allergens: [], member: null, discount: null, lines: [] };
}
function load() {
  try {
    const s = JSON.parse(localStorage.getItem(STORE_KEY));
    if (s && s.tickets.length) return s;
  } catch { /* nothing saved, or storage is off */ }
  const t = newTicket(1);
  return { tickets: [t], active: t.key };
}
function save() {
  try { localStorage.setItem(STORE_KEY, JSON.stringify(store)); } catch { /* still works until reload */ }
}
const T = () => store.tickets.find((t) => t.key === store.active) || store.tickets[0];
function switchTo(key) { store.active = key; selected = null; entry = ""; }
function openTicket() {
  const used = store.tickets.map((t) => t.no);
  let no = 1;
  while (used.includes(no)) no++;
  const t = newTicket(no);
  store.tickets.push(t);
  switchTo(t.key);
}
function removeTicket(t) {
  const wasActive = T() === t;
  store.tickets = store.tickets.filter((x) => x !== t);
  if (!store.tickets.length) openTicket();
  else if (wasActive) switchTo(store.tickets[0].key);
}


const findItem = (id) => MENU.categories.flatMap((c) => c.items).find((i) => i.id === id);
const byId = (list, ids) => ids.map((id) => list.find((x) => x.id === id)).filter(Boolean);
const visibleGroups = (item, sel) => item.modifiers.filter((g) => !g.only_if || (sel[g.only_if.group] || []).includes(g.only_if.option));
const foodExtras = () => MENU.categories.find((c) => c.name === "Extras").items;
const isFoodExtra = (i) => foodExtras().includes(i);
const leavesOut = (i) => /^no /i.test(i.name);
const takesExtras = (l) => l && l.kind !== "drink" && !isFoodExtra(findItem(l.id));
// Some ingredients speak for themselves, even when nobody has recorded the allergens
const obvious = (name) => /^no /i.test(name) ? [] : [[/egg/i, "Eggs"], [/salmon|tuna/i, "Fish"], [/prawn/i, "Crustaceans"], [/toast|sourdough/i, "Gluten"]].filter(([r]) => r.test(name)).map(([, a]) => a);
const hasOptions = (i) => i.kind !== "item" || i.modifiers.length > 0;

function newLine(item) {
  const line = { key: newKey(), kind: item.kind, id: item.id, qty: 1, options: [], bread: null, extras: [], sel: {}, mods: [] };
  item.modifiers.forEach((g) => { if (g.default) line.sel[g.id] = [g.default]; });
  return line;
}

// Everything needed to show a line: name, chosen options, price, allergens, what's missing
function describe(line) {
  const item = findItem(line.id), opts = [], sources = [item.allergens];
  let name = item.name, unit = pence(item.price), missing = "";
  const add = (label, price) => { opts.push(label + (price ? ` (+${money(price)})` : "")); unit += price; };
  if (line.kind === "drink") {
    byId(MENU.drink_options, line.options).forEach((o) => add(o.name, pence(o.price)));
  } else if (line.kind === "sandwich") {
    name += " Sandwich";
    const bread = MENU.bread.find((b) => b.id === line.bread);
    if (!bread) missing = "Choose the bread";
    [bread, ...byId(MENU.extras, line.extras)].filter(Boolean).forEach((p) => { add(p.name, pence(p.price)); sources.push(p.allergens); });
  } else {
    visibleGroups(item, line.sel).forEach((g) => {
      const picked = line.sel[g.id] || [];
      if (g.id === "eggs") sources.push(["Eggs"]); // an egg style means it has eggs, even if not recorded
      if (picked.length < g.min && !missing) missing = g.min > 1 ? `Choose ${g.min - picked.length} more` : `Choose ${g.name.toLowerCase()}`;
      picked.forEach((p, n) => n < g.included ? add(g.label ? `${g.label}: ${p}` : p, 0) : add("Extra: " + p, pence(item.extra_price)));
      sources.push(picked.flatMap(obvious));
    });
  }
  sources.push(obvious(item.name));
  byId(foodExtras(), line.mods).forEach((m) => {
    add(m.name, pence(m.price));
    if (!leavesOut(m)) sources.push(m.allergens, obvious(m.name));
  });
  return {
    item, name, opts, missing, total: unit * line.qty,
    allergens: [...new Set(sources.flatMap((s) => s || []))], unknown: sources.some((s) => !s),
  };
}
const subtotal = () => T().lines.reduce((sum, l) => sum + describe(l).total, 0);
function discountOff() {
  const d = T().discount, sum = subtotal();
  return !d ? 0 : d.type === "percent" ? Math.round(sum * d.value / 100) : Math.min(d.value, sum);
}
const total = () => subtotal() - discountOff();

// Shellfish covers crustaceans and molluscs; wheat is a gluten cereal
const RELATED = { Shellfish: ["Crustaceans", "Molluscs"], Crustaceans: ["Shellfish"], Molluscs: ["Shellfish"], Wheat: ["Gluten"], Gluten: ["Wheat"] };
const clashes = (contains) => contains.filter((c) => T().allergens.some((a) => a === c || (RELATED[a] || []).includes(c)));
function allergyTag(contains, unknown) {
  if (!T().allergens.length) return "";
  const hit = clashes(contains);
  if (hit.length) return `<span class="tag bad">Contains ${esc(hit.join(", "))}</span>`;
  return unknown ? `<span class="tag warn">Allergens not recorded</span>` : "";
}

async function loadMenu() {
  const data = await api("/menu");
  if (data.error) return data.error;
  MENU = data;
  const extras = MENU.categories.find((c) => c.name === "Extras");
  extras.items.forEach((i) => { i.section = leavesOut(i) ? "Leave out" : "Add"; });
  extras.items.sort((a, b) => leavesOut(a) - leavesOut(b));
  // Drop anything a manager has since taken off the menu
  let dropped = 0;
  store.tickets.forEach((t) => {
    const before = t.lines.length;
    t.lines.forEach((l) => { l.mods = (l.mods || []).filter((id) => extras.items.some((i) => i.id === id)); });
    t.lines = t.lines.filter((l) => {
      const i = findItem(l.id);
      return i && i.kind === l.kind && !i.price_pending && !describe(l).missing;
    });
    dropped += before - t.lines.length;
    if (t.location && !MENU.locations.some((l) => l.id === t.location)) t.location = t.table = null;
  });
  if (dropped) toast(`${dropped} item${dropped > 1 ? "s" : ""} removed: no longer on the menu`);
  return null;
}


function render() { save(); keepFocus(document.querySelector(".till"), paint); }

function paint() {
  const t = T(), sum = total(), count = t.lines.reduce((n, l) => n + l.qty, 0);
  const loc = MENU.locations.find((l) => l.id === t.location);

  $("tabs").innerHTML = store.tickets.map((x) => btn("tab", `<b>${x.no}</b>${time(x.opened)}`, { v: x.key, on: x === t })).join("")
    + btn("hold", "+ New");
  $("order-info").innerHTML =
    btn("tables", loc && t.table ? `${esc(loc.name)}, <b>table ${t.table}</b>` : "Choose table", { cls: t.table ? "" : "todo" })
    + btn("customer", t.member ? `<b>${esc(t.member.name)}</b>` : "No customer", { cls: t.member ? "" : "todo" })
    + btn("allergies", t.allergens.length ? "Allergies: " + esc(t.allergens.join(", ")) : t.asked ? "No allergies" : "Allergies: not asked yet",
      { cls: "wide " + (t.allergens.length ? "alert" : t.asked ? "" : "todo") });
  $("lines").innerHTML = t.lines.map((l) => {
    const d = describe(l), sel = l.key === selected;
    return `<div class="line ${sel ? "sel" : ""}">` + btn("line", `<span>${l.qty}</span><span><span class="name">${esc(d.name)}</span>`
      + (d.opts.length ? `<small>${esc(d.opts.join(", "))}</small>` : "") + allergyTag(d.allergens, d.unknown)
      + `</span><span>${money(d.total)}</span>`, { v: l.key })
      + `<button type="button" class="remove" data-act="remove" data-v="${l.key}" aria-label="Remove ${esc(d.name)}">✕</button>`
      + (sel ? `<div class="tools">${btn("less", "−")}${btn("more", "+")}${hasOptions(d.item) || takesExtras(l) ? btn("change", "Change") : ""}</div>` : "") + "</div>";
  }).join("") || `<p class="empty">Tap an item to start the order.</p>`;
  $("totals").innerHTML = `<div><span>${entry ? "Number typed: " + entry : count + (count === 1 ? " item" : " items")}</span>${t.discount && count ? `<span class="off"> ${t.discount.type === "percent" ? t.discount.value + "% off" : "Discount"} −${money(discountOff())}</span>` : ""}<strong>${money(sum)}</strong></div>`
    + btn("pay", "Pay", { cls: "pay", off: !count });
  $("mobile-pay").innerHTML = btn("show-order", `View order (${count})`) + btn("pay", "Pay " + money(sum), { cls: "pay", off: !count });

  $("locations").innerHTML = MENU.locations.map((l) => btn("location", esc(l.name), { v: l.id, on: l.id === t.location })).join("");
  $("categories").innerHTML = MENU.categories.map((c) => btn("category", esc(c.name), { v: c.name, on: !search && c.name === category })).join("");
  $("functions").innerHTML = [
    btn("void", "Void Item"), btn("quantity", "Quantity"), btn("allergies", "Allergies", { cls: "list" }),
    btn("customer", "Identify Customer", { cls: "cust" }), btn("hold", "Hold Order"), btn("receipt", "Receipt"),
    btn("category", "Item List", { v: ALL, on: !search && category === ALL }), btn("tables", "Tables"), btn("credit-balance", "Credit Balance"),
    btn("messages", "Messages" + (unread ? `<span class="badge">${unread}</span>` : ""), { cls: "list" }),
    btn("credit-account", "Credit Account", { cls: "cust" }), btn("cancel", "Cancel Order"),
    btn("discount", "Discount %", { v: "percent" }), btn("discount", "Discount Amount", { v: "amount" }),
    btn("pay", "Cash", { v: "Cash", cls: "cust" }), btn("pay", "Card", { v: "Card", cls: "cust" }),
    btn("pay", "Member Points", { v: "Member Points", cls: "cust" }), btn("pay", "Credit Payment", { v: "Credit Account", cls: "cust" }),
  ].join("");

  const q = search.toLowerCase();
  const target = selectedLine();
  $("items-title").textContent = search ? "Search results" : category !== "Extras" ? category
    : takesExtras(target) ? `Extras for ${describe(target).name}` : "Extras: tap the food in the order first";
  $("items").innerHTML = search || category === ALL
    ? MENU.categories.map((c) => ({ name: c.name, items: c.items.filter((i) => (i.name + " " + i.description).toLowerCase().includes(q)) }))
      .filter((c) => c.items.length).map((c) => `<h2>${esc(c.name)}</h2>${grid(c.items)}`).join("") || `<p class="empty">Nothing on the menu matches that.</p>`
    : grid(MENU.categories.find((c) => c.name === category).items)
      || `<p class="empty">No items in ${esc(category)} yet. A manager can add them under Manager, Menu.</p>`;
}

function tile(i) {
  if (isFoodExtra(i)) {
    const l = selectedLine(), contains = [...(i.allergens || []), ...obvious(i.name)];
    return btn("food-extra", `<span class="top"><span>${esc(i.name)}</span>${leavesOut(i) ? "" : `<span class="price">${money(pence(i.price))}</span>`}</span>`
      + (leavesOut(i) ? "" : allergyTag(contains, !i.allergens)), { v: i.id, cls: "item compact", on: takesExtras(l) && l.mods.includes(i.id) });
  }
  return btn("item", `<span class="top"><span>${esc(i.name)}</span><span class="price">${i.price_pending ? "No price yet" : money(pence(i.price))}</span></span>`
    + (i.description ? `<small>${esc(i.description)}</small>` : "") + (i.dietary ? `<small>${esc(i.dietary)}</small>` : "")
    + (i.allergens ? `<small class="allergens"><b>Allergens:</b> ${esc(i.allergens.join(", ") || "none")}</small>`
      : i.description ? `<small class="allergens"><b>Allergens:</b> not recorded</small>` : "")
    + allergyTag(i.allergens || [], !i.allergens), { v: i.id, cls: "item" + (clashes(i.allergens || []).length ? " clash" : "") });
}
function grid(items) {
  const sections = [];
  items.forEach((i) => {
    const name = i.kind === "sandwich" ? "Sandwiches: pick a filling" : i.section;
    if (!sections.length || sections.at(-1).name !== name) sections.push({ name, items: [] });
    sections.at(-1).items.push(i);
  });
  return sections.map((s) => (s.name ? `<h2>${esc(s.name)}</h2>` : "")
    + `<div class="grid ${s.items.some((i) => i.description) ? "detailed" : ""}">${s.items.map(tile).join("")}</div>`).join("");
}


function open(view, extra = {}) { D = { view, error: "", ...extra }; draw(true); }
function close() { if (dlg.open && !placing) dlg.close(); }
dlg.addEventListener("cancel", (e) => { if (placing) e.preventDefault(); });
dlg.addEventListener("close", () => { D = null; payWith = null; dlg.innerHTML = ""; render(); });

function draw(fresh) {
  const scroll = fresh ? 0 : dlg.querySelector(".db")?.scrollTop || 0;
  const { title, body, foot = "" } = VIEWS[D.view]();
  const paintDialog = () => {
    dlg.innerHTML = `<div class="dh"><h2>${title}</h2>${btn("close", "Close", { cls: "btn", off: placing })}</div>
      <div class="db">${body}<p class="err" role="alert">${esc(D.error)}</p></div>${foot ? `<div class="df">${foot}</div>` : ""}`;
  };
  if (fresh) paintDialog(); else keepFocus(dlg, paintDialog);
  if (!dlg.open) dlg.showModal();
  dlg.querySelector(".db").scrollTop = scroll;
}
// Server call for the open dialog. The answer is ignored if the dialog has moved on.
async function ask(path, body) {
  const mine = D;
  mine.busy = true; mine.error = "";
  const data = await api(path, body);
  if (D !== mine) return null;
  mine.busy = false;
  if (data.error) { mine.error = data.error; mine.failed = data; draw(); return null; }
  return data;
}
const value = (id) => ($(id)?.value || "").trim();
const choice = (act, label, v, on, off) => btn(act, label, { v, on, off });
const totalRow = () => `<div class="big"><span>To pay</span><strong>${money(total())}</strong></div>`;
const receiptLink = (id, label, cls = "") => `<a class="${cls}" target="_blank" href="${TILL.receipt.replace("/0/", `/${id}/`)}">${label}</a>`;
const accountRows = (list) => `<div class="rows">${list.map((a) => btn("open-account",
  `<span>${esc(a.name)}<small>${esc(a.member_number)}${a.credit_enabled ? `, limit ${money(pence(a.credit_limit))}` : ", closed"}</small></span><b>${money(pence(a.credit_balance))}</b>`, { v: a.id })).join("")}</div>`;
function payWarning() {
  if (!T().allergens.length) return "";
  const all = T().lines.map(describe), bad = all.filter((d) => clashes(d.allergens).length), unsure = all.filter((d) => d.unknown && !bad.includes(d));
  return (bad.length ? `<p class="note bad">Allergy warning: ${bad.map((d) => `${esc(d.name)} contains ${esc(clashes(d.allergens).join(", "))}`).join("; ")}.</p>` : "")
    + (unsure.length ? `<p class="note warn">Check with the kitchen: allergens not recorded for ${unsure.map((d) => esc(d.name)).join(", ")}.</p>` : "");
}

const VIEWS = {
  item() {
    const l = D.line, d = describe(l), i = d.item, hit = clashes(d.allergens);
    let html = i.description ? `<p>${esc(i.description)}</p>` : "";
    if (T().allergens.length) {
      html += hit.length ? `<p class="note bad">Customer allergy: this contains ${esc(hit.join(", "))}.</p>`
        : d.unknown ? `<p class="note warn">Allergens are not recorded for everything in this item. Check with the kitchen.</p>` : "";
      if (hasOptions(i)) html += `<p class="note">Warnings cover the item as listed. Check any added options with the kitchen.</p>`;
    }
    if (l.kind === "drink") {
      html += `<div class="gh">Options</div><div class="choices">` + MENU.drink_options.map((o) =>
        choice("opt", esc(o.name) + (o.price ? `<small>${o.price > 0 ? "+" : ""}${money(pence(o.price))}</small>` : ""), o.id, l.options.includes(o.id))).join("") + "</div>";
    } else if (l.kind === "sandwich") {
      const part = (act, list, on) => `<div class="choices">` + list.map((p) =>
        choice(act, esc(p.name) + (p.price ? `<small>+${money(pence(p.price))}</small>` : ""), p.id, on(p.id))).join("") + "</div>";
      html += `<div class="gh">Bread</div>` + part("bread", MENU.bread, (id) => l.bread === id)
        + `<div class="gh">Extras</div>` + part("extra", MENU.extras, (id) => l.extras.includes(id));
    } else {
      visibleGroups(i, l.sel).forEach((g) => {
        const picked = l.sel[g.id] || [], noPrice = g.paid_extras && i.extra_price === null;
        const blocked = noPrice && picked.length >= g.included;
        html += `<div class="gh">${esc(g.name)}${g.paid_extras ? `<span>${Math.min(picked.length, g.included)} of ${g.included} included`
          + (noPrice ? "" : `, extras ${money(pence(i.extra_price))} each`) + "</span>" : ""}</div><div class="choices">`
          + g.options.map((o) => {
            const n = picked.indexOf(o);
            return choice("pick", esc(o) + (n >= g.included ? `<small>+${money(pence(i.extra_price))}</small>` : ""), g.id + "|" + o, n >= 0, blocked && n < 0);
          }).join("") + "</div>";
        if (blocked) html += `<p class="note warn">To sell more than ${g.included}, a manager needs to set the extra price under Menu.</p>`;
      });
    }
    if (takesExtras(l)) {
      const list = (title, items) => `<div class="gh">${title}</div><div class="choices">` + items.map((m) =>
        choice("mod", esc(m.name) + (m.price ? `<small>+${money(pence(m.price))}</small>` : ""), m.id, l.mods.includes(m.id))).join("") + "</div>";
      html += D.showMods || l.mods.length
        ? list("Leave out", foodExtras().filter(leavesOut)) + list("Add extra", foodExtras().filter((m) => !leavesOut(m)))
        : btn("show-mods", "Add an extra or leave something out", { cls: "btn" });
    }
    return {
      title: esc(d.name), body: html,
      foot: btn("qty-", "−", { cls: "btn", off: l.qty < 2 }) + `<b class="qty" aria-live="polite">${l.qty}</b>` + btn("qty+", "+", { cls: "btn", off: l.qty > 98 })
        + btn("add-line", d.missing || `${D.editing ? "Save" : hit.length ? "Add anyway" : "Add"} ${money(d.total)}`, { cls: "btn main " + (hit.length ? "stop" : "go"), off: !!d.missing }),
    };
  },

  tables() {
    const t = T();
    return {
      title: "Tables",
      body: `<div class="choices">${MENU.locations.map((l) => choice("dlg-location", esc(l.name), l.id, l.id === t.location)).join("")}</div>`
        + (t.location ? `<div class="choices tables">${Array.from({ length: 50 }, (_, n) => choice("table", n + 1, n + 1, t.table === n + 1)).join("")}</div>`
          : "<p>Choose the location first.</p>"),
    };
  },

  allergies: () => ({
    title: "Any allergies?",
    body: btn("no-allergies", "No allergies", { cls: "btn" })
      + `<div class="choices allergy">${MENU.allergens.map((a) => choice("allergen", esc(a), a, D.picked.includes(a))).join("")}</div>`,
    foot: btn("save-allergies", D.picked.length ? `Save ${D.picked.length} selected` : "Select the allergies", { cls: "btn go", off: !D.picked.length }),
  }),

  customer() {
    const m = T().member, f = D.form || {};
    if (D.adding) return {
      title: "New customer",
      body: `<div class="two"><label>Name<input id="nm-first" autocomplete="off" value="${esc(f.first_name)}"></label><label>Surname<input id="nm-last" autocomplete="off" value="${esc(f.surname)}"></label></div>
        <label>Phone number<input id="nm-phone" type="tel" autocomplete="off" value="${esc(f.phone)}"></label>`
        + (D.failed?.existing ? btn("use-existing", "Use the existing customer", { cls: "btn" }) : ""),
      foot: btn("customer", "Back", { cls: "btn" }) + btn("create-member", "Create customer", { cls: "btn go" }),
    };
    return {
      title: "Identify customer",
      body: (m ? `<div class="note"><b>${esc(m.member_number)} ${esc(m.name)}</b><br>${m.points} points${m.credit_enabled ? `, owes ${money(pence(m.credit_balance))} on credit` : ""}</div>` : "")
        + `<label>Member number, name or phone<input data-search="pick-member" type="search" autocomplete="off"></label><div id="results" class="rows"></div>`,
      foot: (m ? btn("no-member", "Remove customer", { cls: "btn" }) : "") + btn("new-member", "New customer", { cls: "btn" }),
    };
  },

  created: () => ({
    title: "Customer created",
    body: `<div class="big"><span>${esc(T().member.name)}’s member number</span><strong>${esc(T().member.member_number)}</strong></div><p>Give this number to the customer. They earn points on every order.</p>`,
    foot: btn("continue", "Continue", { cls: "btn go" }),
  }),

  discount() {
    const percent = D.type === "percent", now = T().discount;
    return {
      title: percent ? "Discount %" : "Discount amount",
      body: `<p>This comes off the whole order.</p><div class="choices">` + (percent ? [5, 10, 15, 20, 25, 50] : [50, 100, 200, 300, 500, 1000]).map((n) =>
        choice("set-discount", percent ? n + "%" : money(n), n, now?.type === D.type && now.value === n)).join("") + "</div>"
        + `<p class="note">Any other number: type it on the number pad first, then press ${percent ? "%. For example 1 2 % takes off 12%" : "Discount Amount. For example 2 5 0 takes off £2.50"}.</p>`,
      foot: now ? btn("no-discount", "Remove discount", { cls: "btn" }) : "",
    };
  },

  pay() {
    const opt = (m, label) => btn("pay", label, { v: m, cls: "btn" });
    return { title: "Payment", body: totalRow() + `<div class="two">${opt("Cash", "Cash")}${opt("Card", "Card")}${opt("Member Points", "Member Points")}${opt("Credit Account", "Credit Payment")}</div>` };
  },

  take() {
    const sum = total(), m = T().member;
    let html = totalRow() + payWarning(), ok = true, label;
    if (D.method === "Cash") {
      const got = Number(D.cash || 0);
      ok = got >= sum;
      html += `<div class="big"><span>Received</span><strong>${money(got)}</strong></div>
        <div class="big"><span>${ok ? "Change" : "Still to pay"}</span><strong>${money(Math.abs(got - sum))}</strong></div>
        <div class="choices">${choice("cash-set", "Exact", sum, got === sum)}${[500, 1000, 2000, 5000].filter((n) => n > sum).map((n) => choice("cash-set", "£" + n / 100, n, got === n)).join("")}</div>
        <div class="keypad">${["7", "8", "9", "4", "5", "6", "1", "2", "3", "0", "00", "C"].map((k) => btn("cash-key", k, { v: k, cls: k === "C" ? "clear" : "" })).join("")}</div>`;
      label = "Take cash";
    } else if (D.method === "Card") {
      html += `<p class="note">TouchOne is not connected to a card machine. Take ${money(sum)} on your card machine first, then confirm here. The order is recorded as “Paid (Simulated)”.</p>`;
      label = "Card payment taken";
    } else if (D.method === "Member Points") {
      const need = Math.ceil(sum / pence(TILL.pointValue));
      ok = m.points >= need;
      html += `<div class="rows"><div><span>${esc(m.name)} has</span><b>${m.points} points</b></div><div><span>This order needs</span><b>${need} points</b></div></div>`
        + (ok ? "" : `<p class="note warn">Not enough points for this order.</p>`);
      label = `Use ${need} points`;
    } else {
      const owes = pence(m.credit_balance), limit = pence(m.credit_limit);
      ok = m.credit_enabled && limit - owes >= sum;
      html += m.credit_enabled
        ? `<div class="rows"><div><span>${esc(m.name)} owes now</span><b>${money(owes)}</b></div><div><span>Credit limit</span><b>${money(limit)}</b></div>
           <div><span>Will owe after this order</span><b>${money(owes + sum)}</b></div></div>` + (ok ? "" : `<p class="note warn">This order goes over the credit limit.</p>`)
        : `<p class="note warn">${esc(m.name)} does not have a credit account. A manager can open one under Credit Account.</p>`;
      label = "Charge to account";
    }
    return {
      title: D.method === "Credit Account" ? "Credit payment" : esc(D.method), body: html,
      foot: btn("pay-menu", "Other payment", { cls: "btn", off: placing }) + btn("place", placing ? "Saving…" : label, { cls: "btn go", off: !ok || placing }),
    };
  },

  done() {
    const o = D.order;
    return {
      title: `Order ${esc(o.order_number)} placed`,
      body: (D.method === "Cash" ? `<div class="big"><span>Change</span><strong>${money(pence(o.change_due))}</strong></div>`
        : `<div class="big"><span>${D.method === "Credit Account" ? "Charged to account" : "Paid"}</span><strong>${money(pence(o.total))}</strong></div>`)
        + (D.member ? `<p>${esc(D.member.name)} ${o.points_redeemed ? `used ${o.points_redeemed}` : `earned ${o.points_earned}`} points and now has ${o.member_points}.</p>` : ""),
      foot: receiptLink(o.order_id, "Print receipt", "btn") + btn("close", "Next order", { cls: "btn go" }),
    };
  },

  cancel: () => ({
    title: "Cancel this order?", body: `<p>Everything on order ${T().no} will be removed.</p>`,
    foot: btn("close", "Keep order", { cls: "btn" }) + btn("cancel-yes", "Cancel order", { cls: "btn stop" }),
  }),

  receipt: () => ({
    title: "Print a receipt",
    body: !D.orders ? "<p>Loading…</p>" : D.orders.length ? `<div class="rows">${D.orders.map((o) => receiptLink(o.id,
      `<span><b>${esc(o.order_number)}</b><small>${dateTime(o.time)}, ${esc(o.location)}, table ${o.table}${o.status === "Cancelled" ? ", cancelled" : ""}</small></span><b>${money(pence(o.total))}</b>`)).join("")}</div>`
      : "<p>You have not taken any orders yet.</p>",
  }),

  balances() {
    const owing = (D.accounts || []).filter((a) => a.credit_balance > 0);
    return {
      title: "Credit balance",
      body: !D.accounts ? "<p>Loading…</p>" : `<div class="big"><span>Total owed</span><strong>${money(pence(D.total_owed))}</strong></div>`
        + (owing.length ? accountRows(owing) : "<p>Nobody owes anything.</p>"),
    };
  },

  accounts: () => ({
    title: "Credit accounts",
    body: `<label>Find any customer<input data-search="open-account" type="search" autocomplete="off" placeholder="Member number, name or phone"></label><div id="results" class="rows"></div>`
      + (!D.accounts ? "<p>Loading…</p>" : D.accounts.length ? accountRows(D.accounts)
        : `<p>No credit accounts yet. ${TILL.isManager ? "Find a customer to open one." : "A manager can open one."}</p>`),
  }),

  account() {
    if (!D.member) return { title: "Credit account", body: "<p>Loading…</p>" };
    const m = D.member, owes = pence(m.credit_balance);
    return {
      title: esc(m.name),
      body: `<div class="big"><span>Owes</span><strong>${money(owes)}</strong></div>
        <p>${m.credit_enabled ? `Account open, limit ${money(pence(m.credit_limit))}` : "No open credit account"}</p>`
        + (owes > 0 ? `<label>Take a payment (£)<input id="repay" type="number" inputmode="decimal" min="0.01" step="0.01" value="${esc(D.amount ?? (owes / 100).toFixed(2))}"></label>
          <div class="two">${btn("repay", "Paid by cash", { v: "Cash", cls: "btn" })}${btn("repay", "Paid by card", { v: "Card", cls: "btn" })}</div>` : "")
        + (TILL.isManager ? `<label>Credit limit (£)<input id="limit" type="number" inputmode="decimal" min="0" step="1" value="${esc(D.limit ?? (m.credit_limit || ""))}"></label>
          <div class="two">${btn("credit-save", m.credit_enabled ? "Save limit" : "Open account", { v: "1", cls: "btn go" })}${m.credit_enabled ? btn("credit-save", "Close account", { cls: "btn" }) : ""}</div>` : "")
        + `<div class="rows">${D.transactions.map((x) => `<div><span>${esc(x.note)}<small>${dateTime(x.time)}, ${esc(x.staff)}</small></span><b>${money(pence(x.amount))}</b></div>`).join("")}</div>`,
      foot: btn("credit-account", "All accounts", { cls: "btn" }),
    };
  },

  messages: () => ({
    title: "Team messages",
    body: !D.messages ? "<p>Loading…</p>" : D.messages.map((m) => `<div class="msg ${m.mine ? "mine" : ""}"><small>${m.mine ? "You" : esc(m.sender)}, ${dateTime(m.time)}</small>${esc(m.body)}</div>`).join("")
      || "<p>No messages yet. Everyone who logs in to TouchOne can read what you post here.</p>",
    foot: `<textarea id="msg" rows="1" maxlength="500" aria-label="Message" placeholder="Message to the team" style="flex:3">${esc(D.draft)}</textarea>` + btn("send", "Send", { cls: "btn go" }),
  }),
};


// Before paying we need items, a table and an answer about allergies. Each
// missing step opens in turn, then carries on here.
async function startPayment(method) {
  const t = T();
  if (placing) return;
  if (!t.lines.length) return toast("Add an item first");
  payWith = method || "choose";
  if (!t.location || !t.table) return open("tables");
  if (!t.asked) return open("allergies", { picked: [...t.allergens] });
  if (!method) return open("pay");
  if ((method === "Member Points" || method === "Credit Account") && !t.member) return open("customer");
  open("take", { method, cash: method === "Cash" ? entry : "" });
  entry = "";
  if (t.member) { // points and credit may have moved since the customer was chosen
    const mine = D, data = await api("/members/" + t.member.id);
    if (data.member) t.member = data.member;
    if (D === mine) draw();
  }
}
const proceed = () => { if (payWith) startPayment(payWith === "choose" ? null : payWith); else close(); };

async function placeOrder() {
  if (placing) return;
  const t = T(), { method, cash } = D, member = t.member;
  const body = {
    location_id: t.location, table_number: t.table, allergy_status: t.allergens.length > 0, allergens: t.allergens,
    member_id: member?.id ?? null, payment_method: method, payment_confirmed: true, expected_total: (total() / 100).toFixed(2),
    discount: t.discount && { type: t.discount.type, value: t.discount.type === "percent" ? t.discount.value : (t.discount.value / 100).toFixed(2) },
    amount_received: method === "Cash" ? (Number(cash || 0) / 100).toFixed(2) : undefined,
    items: t.lines.map((l) => ({
      type: l.kind, quantity: l.qty, menu_item_id: l.id, option_ids: l.options,
      filling_id: l.id, bread_id: l.bread, extra_ids: l.extras, selections: l.sel, mod_ids: l.mods,
    })),
  };
  placing = true; D.error = ""; draw();
  const data = await api("/orders", body);
  if (data.menu_changed) await loadMenu();
  placing = false;
  if (data.ok) {
    removeTicket(t);
    render();
    return open("done", { order: data, method, member });
  }
  const error = data.offline ? "TouchOne didn't reply. Check My Orders before trying again, in case the order went through." : data.error;
  render();
  if (D) { D.error = error; draw(); } else toast(error);
}


const typeKey = (current, k) => k === "C" ? "" : (current + k).replace(/^0+/, "").slice(0, 6);
function takeQuantity() {
  const n = Number(entry || 1);
  entry = "";
  if (n > 99) { toast("Quantity can be up to 99"); return null; }
  return n;
}
const selectedLine = () => T().lines.find((l) => l.key === selected);
const showSelected = () => document.querySelector(".line.sel")?.scrollIntoView({ block: "nearest" });
function toggle(list, v) { const n = list.indexOf(v); if (n < 0) list.push(v); else list.splice(n, 1); }
function setLocation(v) { const t = T(), id = Number(v); if (t.location !== id) t.table = null; t.location = id; render(); }
function toggleMod(line, id) {
  const base = (i) => i.name.toLowerCase().replace(/^(extra|no) /, "").replace("½ ", "");
  const item = foodExtras().find((i) => i.id === id);
  toggle(line.mods, id);
  // "Extra tomato" and "No tomato" can't both be on
  line.mods = line.mods.filter((m) => m === id || base(foodExtras().find((i) => i.id === m)) !== base(item));
}
function setMember(m) { T().member = m; render(); proceed(); }
async function openWith(view, path) { open(view); const d = await ask(path); if (d) { Object.assign(D, d); draw(); } }
async function showMessages(body) {
  const d = await ask("/messages", body);
  if (!d) return;
  D.draft = body ? "" : value("msg");
  D.messages = d.messages;
  unread = 0;
  draw();
  const list = dlg.querySelector(".db");
  list.scrollTop = list.scrollHeight;
}

const ACTIONS = {
  close,
  continue: proceed,
  key(v) {
    if (v === "%") return ACTIONS.discount("percent");
    entry = typeKey(entry, v);
    render();
  },
  discount(type) {
    if (!T().lines.length) return toast("Add an item first");
    if (!entry) return open("discount", { type });
    const value = Number(entry);
    entry = "";
    if (type === "percent" && value > 100) toast("A discount can be up to 100%");
    else T().discount = { type, value };
    render();
  },
  "set-discount"(v) { T().discount = { type: D.type, value: Number(v) }; close(); },
  "no-discount"() { T().discount = null; close(); },
  tab(v) { switchTo(v); render(); },
  hold() {
    const blank = store.tickets.find((t) => !t.lines.length && !t.member && !t.table);
    if (blank === T() && blank) toast("This order is already empty");
    else { if (blank) switchTo(blank.key); else openTicket(); toast("Order held. Tap its number to go back to it."); }
    render();
  },
  "show-order"() { document.querySelector(".order").scrollIntoView({ behavior: "smooth" }); },
  category(v) { category = v; search = $("search").value = ""; render(); $("items").scrollTop = 0; },
  location(v) { setLocation(v); open("tables"); },
  "dlg-location"(v) { setLocation(v); draw(); },
  table(v) { T().table = Number(v); render(); proceed(); },
  tables() { open("tables"); },

  item(v) {
    const item = findItem(Number(v));
    if (item.price_pending) return toast(`${item.name} has no price yet. A manager can set it under Menu.`);
    const qty = takeQuantity();
    render();
    if (!qty) return;
    const line = { ...newLine(item), qty };
    if (hasOptions(item) || (T().allergens.length && (!item.allergens || clashes(item.allergens).length))) return open("item", { line });
    const same = T().lines.find((l) => l.id === item.id && !l.mods.length && l.qty + qty <= 99);
    if (same) same.qty += qty; else T().lines.push(line);
    selected = (same || line).key;
    render();
    showSelected();
  },
  // Extras button: goes on the highlighted food, or is sold on its own if nothing is highlighted
  "food-extra"(v) {
    const item = findItem(Number(v)), l = selectedLine();
    if (!takesExtras(l)) return leavesOut(item) ? toast("Tap the food in the order first") : ACTIONS.item(v);
    const changed = structuredClone(l);
    toggleMod(changed, item.id);
    const contains = [...(item.allergens || []), ...obvious(item.name)];
    if (changed.mods.includes(item.id) && !leavesOut(item) && clashes(contains).length) return open("item", { line: changed, editing: true });
    l.mods = changed.mods;
    render();
    showSelected();
  },
  mod(v) { D.showMods = true; toggleMod(D.line, Number(v)); draw(); },
  "show-mods"() { D.showMods = true; draw(); dlg.querySelector(".db").scrollTop += 220; },
  opt(v) { toggle(D.line.options, Number(v)); draw(); },
  bread(v) { D.line.bread = Number(v); draw(); },
  extra(v) { toggle(D.line.extras, Number(v)); draw(); },
  pick(v) {
    const [gid, option] = v.split("|"), sel = D.line.sel, g = findItem(D.line.id).modifiers.find((x) => x.id === gid);
    if (g.paid_extras) toggle((sel[gid] ||= []), option); else sel[gid] = [option];
    draw();
  },
  "qty-"() { D.line.qty--; draw(); },
  "qty+"() { D.line.qty++; draw(); },
  "add-line"() {
    const line = D.line, lines = T().lines, at = lines.findIndex((l) => l.key === line.key);
    if (at >= 0) lines[at] = line; else lines.push(line);
    selected = line.key;
    render();
    showSelected();
    close();
  },
  line(v) { selected = selected === v ? null : v; render(); },
  less() { const l = selectedLine(); if (l.qty < 2) return ACTIONS.void(); l.qty--; render(); },
  more() { const l = selectedLine(); if (l.qty < 99) l.qty++; render(); },
  change() { open("item", { line: structuredClone(selectedLine()), editing: true }); },
  remove(v) { selected = v; ACTIONS.void(); },
  void() {
    const l = selectedLine();
    if (!l) return toast("Tap the item in the order first");
    T().lines = T().lines.filter((x) => x !== l);
    selected = null;
    toast(`${describe(l).name} removed`);
    render();
  },
  quantity() {
    const l = selectedLine();
    if (!l) return toast("Tap the item in the order first");
    if (!entry) return toast("Type the number, then press Quantity");
    const n = takeQuantity();
    if (n) l.qty = n;
    render();
  },
  cancel() { if (T().lines.length) open("cancel"); else { removeTicket(T()); render(); } },
  "cancel-yes"() { removeTicket(T()); close(); },

  allergies() { open("allergies", { picked: [...T().allergens] }); },
  allergen(v) { toggle(D.picked, v); draw(); },
  "no-allergies"() { Object.assign(T(), { asked: true, allergens: [] }); render(); proceed(); },
  "save-allergies"() { Object.assign(T(), { asked: true, allergens: D.picked }); render(); proceed(); },

  customer() { open("customer"); },
  "new-member"() { open("customer", { adding: true }); $("nm-first").focus(); },
  "no-member"() { T().member = null; render(); draw(); },
  async "create-member"() {
    if (D.busy) return;
    D.form = { first_name: value("nm-first"), surname: value("nm-last"), phone: value("nm-phone") };
    const data = await ask("/members", D.form);
    if (data) { T().member = data.member; render(); open("created"); }
  },
  "use-existing"() { setMember(D.failed.existing); },
  "pick-member"(v) { setMember(D.results.find((m) => m.id === Number(v))); },

  pay(v) { startPayment(v); },
  "pay-menu"() { open("pay"); },
  "cash-key"(v) { D.cash = typeKey(D.cash, v); draw(); },
  "cash-set"(v) { D.cash = v; draw(); },
  place: placeOrder,

  async receipt() { openWith("receipt", "/orders/recent"); },
  async "credit-balance"() { openWith("balances", "/credit"); },
  async "credit-account"() { openWith("accounts", "/credit"); },
  async "open-account"(v) { openWith("account", "/credit/" + v); },
  async repay(v) {
    if (D.busy) return;
    D.amount = value("repay");
    const d = await ask(`/credit/${D.member.id}/payment`, { amount: D.amount, method: v });
    if (d) { Object.assign(D, d, { amount: null }); draw(); }
  },
  async "credit-save"(v) {
    if (D.busy) return;
    D.limit = value("limit");
    const d = await ask(`/credit/${D.member.id}/settings`, { enabled: !!v, limit: D.limit || "0" });
    if (d) { Object.assign(D, d, { limit: null }); draw(); }
  },
  async messages() { open("messages"); showMessages(); },
  async send() {
    if (D.busy || !value("msg")) return;
    D.draft = value("msg");
    showMessages({ body: D.draft });
  },
};

document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-act]");
  if (!b || !MENU || b.disabled) return;
  if (!dlg.contains(b)) payWith = null; // a main key starts fresh, not mid-payment
  ACTIONS[b.dataset.act](b.dataset.v);
});

let searchTimer;
document.addEventListener("input", (e) => {
  const box = e.target;
  if (box.id === "search") { search = box.value.trim(); if (MENU) render(); return; }
  if (!box.dataset.search) return;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(async () => {
    const mine = D, q = box.value.trim();
    const data = q ? await api("/members/search?q=" + encodeURIComponent(q)) : { results: [] };
    if (!D || D !== mine || box.value.trim() !== q || !$("results")) return;
    D.results = data.results || [];
    $("results").innerHTML = D.results.map((m) => btn(box.dataset.search,
      `<span>${esc(m.name)}<small>${esc(m.member_number)}${m.phone ? ", " + esc(m.phone) : ""}</small></span><span>${m.points} points</span>`, { v: m.id })).join("")
      || (q ? `<p>${esc(data.error || "No customers found.")}</p>` : "");
  }, 250);
});


const tick = () => { $("clock").textContent = new Date().toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); };
async function checkMessages() {
  const d = await api("/messages/unread");
  if (d.unread !== undefined && d.unread !== unread) { unread = d.unread; if (!D) render(); }
}
async function start() {
  const error = await loadMenu();
  if (error) {
    $("items").innerHTML = `<p class="empty">${esc(error)} Trying again…</p>`;
    return setTimeout(start, 4000);
  }
  render();
  checkMessages();
  setInterval(checkMessages, 30000);
}
store = load();
tick();
setInterval(tick, 10000);
if (TILL.flashes.length) toast(TILL.flashes.join(" "));
start();
})();
