"use strict";
const $ = (s, r = document) => r.querySelector(s);
const el = (tag, props = {}, ...kids) => {
  const n = Object.assign(document.createElement(tag), props);
  n.append(...kids.filter(k => k !== null && k !== undefined));
  return n;
};
/* la jauge est la réponse elle-même : elle passe devant le texte ; les autres dessins le suivent */
const placer = (schema, bot) => bot[["jauge", "podcast"].includes(schema.genre) ? "prepend" : "append"](dessiner(schema, bot));
const TYPES = { idee: "Idées de sujet testées", comparaison: "Comparaisons", personnes: "Personnes", question: "Questions ouvertes", liste: "Listes et décomptes", fiche: "Fiches", resume: "Résumés", proches: "Documents proches", schema: "Schémas et graphiques", jury: "Questions de jury", podcast: "Podcasts", classement: "Classements", inject: "Détournements refusés", fulltext: "Textes intégraux refusés", hello: "Accueil", thanks: "Remerciements" };
const TRUST = { elevee: "élevée", moyenne: "moyenne", faible: "faible" };
const LANGS = { fr: "Français", en: "Anglais", ar: "Arabe" };
const EXAMPLES = [
  ["Tester une idée", "Mon idée : un drone qui détecte les feux de forêt par caméra thermique", "M9 21h6M10 18h4M12 3a6 6 0 0 0-3.5 10.9c.9.7 1.5 1.6 1.5 2.6h4c0-1 .6-1.9 1.5-2.6A6 6 0 0 0 12 3Z"],
  ["Dessiner une carte", "Fais une carte mentale sur la cybersécurité", "M12 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM5 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM19 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM10.500 7.600L6.500 15.300M13.500 7.600l4 7.700"],
  ["Résumer un rapport", "Résume le projet sur les gants intelligents", "M6 3h8l4 4v14H6ZM14 3v4h4M9 12h6M9 16h6"],
  ["Es2el bel derja", "9adech famma men projet 3la les drones ?", "M4 5h16v11H11l-4 4v-4H4ZM8 10.5h.01M12 10.5h.01M16 10.5h.01"],
  ["Ask in English", "Which projects deal with intrusion detection?", "M4 5h16v11H11l-4 4v-4H4ZM8 9h8M8 12h5"],
  ["اسأل بالعربية", "ما هي المشاريع المتعلقة بالزراعة الذكية؟", "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM16 16l5 5"],
];
const WAIT = { attente: "Une autre question est en cours, la vôtre suit…", recherche: "Recherche dans le corpus…", jury: "Lecture du rapport, préparation des questions…", podcast: "Lecture du rapport, écriture du dialogue…", redaction: "Passages trouvés, lecture et rédaction…", lecture: "Lecture du document…" };

function icon(path) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"), p = document.createElementNS(svg.namespaceURI, "path");
  svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true"); svg.setAttribute("class", "icon"); p.setAttribute("d", path); svg.append(p);
  return svg;
}
const ICONS = { chat: "M4 5h16v11H11l-4 4v-4H4Z", explorer: "M12 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM5 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM19 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM10.5 7.600L6.500 15.300M13.500 7.600l4 7.700M8 18h8", catalogue: "M5 4h4v16H5ZM9 4h4v16H9ZM14 5l4-1 3 15-4 1Z", stats: "M5 20v-7M12 20V5M19 20v-11", send: "M4 12h15M13 6l6 6-6 6" };
for (const e of document.querySelectorAll("[data-icon]")) e.append(icon(ICONS[e.dataset.icon]));

const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(12)), b => b.toString(16).padStart(2, "0")).join("");
let session = newId(), busy = false, target = null, catalogue = [];

/* --- historique : conservé dans ce navigateur, jamais sur le serveur --- */
const STORE = "pfe.conversations", KEEP = 40;
let past = [], memoire = null, fil = [];
try { past = JSON.parse(localStorage.getItem(STORE) || "[]").filter(c => c && c.id && Array.isArray(c.tours)); } catch { past = []; }
function savePast() {
  past = past.slice(0, KEEP);
  for (;;) {
    try { localStorage.setItem(STORE, JSON.stringify(past)); return; }
    catch { if (past.length < 2) return; past.pop(); }          // place épuisée : la plus ancienne s'efface
  }
}
function remember(turn) {
  fil.push(turn);
  const old = past.find(c => c.id === session);
  past = [{ id: session, titre: old?.titre || turn.question.slice(0, 90), date: Date.now(), tours: fil, memoire, cible: target }, ...past.filter(c => c.id !== session)];
  savePast(); mark(session); drawPast();
}
/* conversation ouverte dans cet onglet : retrouvée après un rechargement */
function mark(id) { try { id ? sessionStorage.setItem(STORE, id) : sessionStorage.removeItem(STORE); } catch { /* navigation privée */ } }
function when(ms) {
  const d = new Date(ms), today = new Date().toDateString() === d.toDateString();
  return today ? d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }) : d.toLocaleDateString("fr-FR", { day: "numeric", month: "short" });
}
function drawPast() {
  $("#history").hidden = !past.length;
  $("#convs").replaceChildren(...past.map(c => {
    const open = el("button", { type: "button", className: "conv", title: c.titre, onclick: () => reopen(c.id) }, el("span", { textContent: c.titre, dir: "auto" }), el("small", { textContent: when(c.date) }));
    if (c.id === session) open.setAttribute("aria-current", "true");
    const del = el("button", { type: "button", className: "del", textContent: "×", title: "Supprimer cette conversation", onclick: () => forget(c.id) });
    del.setAttribute("aria-label", `Supprimer la conversation « ${c.titre} »`);
    return el("li", {}, open, del);
  }));
}
function forget(id) {
  if (busy && id === session) return;
  past = past.filter(c => c.id !== id); savePast();
  if (id === session) fresh(); else drawPast();
}
function reopen(id) {
  const c = past.find(x => x.id === id);
  if (busy || !c) return;
  session = c.id; mark(id); memoire = c.memoire || null; fil = c.tours;
  $("#log").replaceChildren();
  for (const x of fil) {
    const { bot, text } = bubble(x.question);
    render(x.texte, text);
    if (x.schema) placer(x.schema, bot);
    if (x.sources.length) bot.append(sourceBlock(x.sources));
    footer(bot, x.texte, x);
  }
  setTarget(c.cible?.id, c.cible?.titre); drawPast(); drawer(false); show("chat");
  $("#log").scrollTop = $("#log").scrollHeight;
}

/* --- navigation --- */
function show(view) {
  document.querySelectorAll(".view").forEach(v => v.hidden = v.id !== view);
  document.querySelectorAll("nav button").forEach(b => b.dataset.view === view ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"));
  if (view === "explorer") volet($("#explorer [aria-selected=true]").dataset.volet); else if (lecture) pause();
  if (view === "catalogue") loadDocs();
  if (view === "stats") loadStats();
  if (view === "chat") $("#q").focus({ preventScroll: true });
}
document.querySelectorAll("nav button").forEach(b => b.onclick = () => show(b.dataset.view));
const drawer = open => { $("#side").classList.toggle("open", open); $("#veil").hidden = !open; $("#menu").setAttribute("aria-expanded", open); };
$("#menu").onclick = () => drawer(!$("#side").classList.contains("open"));
$("#veil").onclick = () => drawer(false);
addEventListener("keydown", e => { if (e.key === "Escape") drawer(false); });

async function api(path, options) {
  let r;
  try { r = await fetch(path, options); }
  catch { throw new Error("Le serveur du chatbot ne répond pas. Vérifiez qu'il est démarré et que vous êtes sur le même réseau."); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "La demande n'a pas pu être traitée.");
  return data;
}
const post = (path, body, method = "POST") => api(path, { method, headers: { "Content-Type": "application/json", "X-PFE": "1" }, body: JSON.stringify(body) });

/* --- texte : gras, listes, citations. Construit en nœuds DOM, jamais en HTML. --- */
function inline(text, box) {
  for (const part of text.split(/(\*\*[^*]+\*\*|\[\d+\])/)) {
    if (/^\*\*.+\*\*$/.test(part)) parent(box, el("strong", { textContent: part.slice(2, -2) }));
    else if (/^\[\d+\]$/.test(part)) {
      const n = part.slice(1, -1);
      const b = el("button", { className: "cite", type: "button", textContent: n, title: `Voir la source ${n}` });
      b.setAttribute("aria-label", `Voir la source ${n}`);
      b.onclick = () => reveal(b.closest(".bot"), n);
      parent(box, b);
    } else if (part) parent(box, document.createTextNode(part));
  }
}
const parent = (box, node) => box.append(node);
function render(text, box) {
  const before = +box.dataset.n || 0;
  box.replaceChildren();
  let list = null;
  for (const line of text.split("\n")) {
    const l = line.trim();
    if (!l) { list = null; continue; }
    const item = l.match(/^(?:[-•*]|\d+[.)])\s+(.*)$/);
    if (item) {
      if (!list) box.append(list = el("ul"));
      const li = el("li"); inline(item[1], li); list.append(li);
    } else { list = null; const p = el("p"); inline(l, p); box.append(p); }
  }
  [...box.children].slice(before).forEach(x => x.classList.add("in")); box.dataset.n = box.children.length;      // seul le nouveau bloc apparaît en fondu
}
function reveal(bot, n) {
  const d = bot.querySelector(`.src[data-n="${n}"]`);
  if (!d) return;
  d.open = true; d.classList.add("hit");
  d.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth" });
  setTimeout(() => d.classList.remove("hit"), 1600);
}
/* lien vers un fichier d'origine, sur le poste serveur seulement : PDF dans un onglet, à la page citée ; Word dans son logiciel */
const LOCAL = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
function fileLink(path, text = path, className = "link", page = 0) {
  if (!LOCAL) return className === "link" ? text : null;
  if (/\.pdf$/i.test(path)) return el("a", { className, textContent: text, dir: "auto", title: "Ouvrir dans un nouvel onglet", target: "_blank", rel: "noopener", href: `/api/fichiers/voir?fichier=${encodeURIComponent(path)}${page ? `#page=${page}` : ""}` });
  const b = el("button", { type: "button", className, textContent: text, dir: "auto", title: "Ouvrir dans Word" });
  b.onclick = async () => {
    b.disabled = true;
    try { await post("/api/fichiers/ouvrir", { fichier: path }); } catch (e) { b.textContent = e.message; }
    setTimeout(() => { b.disabled = false; b.textContent = text; }, 4000);
  };
  return b;
}
function sourceBlock(list) {
  const box = el("div", { className: "sources" }, el("h3", { textContent: list.length > 1 ? "Sources" : "Source" }));
  for (const s of list) {
    const d = el("details", { className: "src" }); d.dataset.n = s.n;
    d.append(el("summary", {}, el("b", { textContent: s.n }), el("span", { dir: "auto" }, s.titre,
      el("small", { textContent: s.auteurs.join(", ") || "Auteur à vérifier" }),
      el("span", { className: "chips" }, ...[`Page ${s.approx ? "≈ " : ""}${s.page}`, s.annee || "année inconnue", s.type, s.cote].map(t => el("i", { textContent: t })))), icon("M6 9l6 6 6-6")));
    if (s.extrait) d.append(el("blockquote", { textContent: `« ${s.extrait} »`, dir: "auto" }));
    if (s.preuve) d.addEventListener("toggle", () => { if (d.open && !d.dataset.vu) { d.dataset.vu = 1; proof(s, d); } });
    const dl = el("dl");
    for (const [k, v] of [["Encadrement", s.encadrants.join(", ")], ["Spécialité", s.specialite], ["Section", s.section]])
      if (v) dl.append(el("dt", { textContent: k }), el("dd", { textContent: v, dir: "auto" }));
    const where = s.emplacement.endsWith(s.fichier) ? s.emplacement.slice(0, -s.fichier.length) : `${s.emplacement} · `;
    dl.append(el("dt", { textContent: "Localisation" }), el("dd", { dir: "auto" }, `${s.cote}, ${where}`, fileLink(s.fichier, s.fichier, "link", s.page)));
    const pdf = /\.pdf$/i.test(s.fichier);
    d.append(dl, docActions(s.doc_id, s.titre, s.ref || s.cote, fileLink(s.fichier, pdf ? `Ouvrir le PDF, page ${s.page}` : "Ouvrir dans Word", "button", s.page)));
    box.append(d);
  }
  return box;
}
/* preuve : le passage cité, surligné dans la page d'origine */
async function proof(s, d) {
  const fig = el("figure", { className: "proof" }, el("p", { className: "note", textContent: "Recherche du passage dans le PDF…" }));
  d.querySelector("blockquote").after(fig);
  try {
    const r = await fetch("/api/preuve", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ fichier: s.fichier, page: s.page, extrait: s.extrait, preuve: s.preuve }) });
    if (!r.ok) throw new Error();
    const page = r.headers.get("X-Page"), img = el("img", { alt: `Passage surligné dans le document, page ${page}`, src: URL.createObjectURL(await r.blob()) });
    img.onload = () => URL.revokeObjectURL(img.src);
    fig.replaceChildren(img, el("figcaption", { textContent: `Page ${page} du document d'origine, passage surligné.` }));
  } catch { fig.remove(); }          // l'extrait écrit et le lien vers la page restent affichés
}
/* comparaison : un premier rapport, puis un second */
let versus = null;
function pick(id, titre, cote) {
  if (versus && versus.id !== id) { const q = `Compare ${versus.cote} et ${cote}`; versus = null; drawVersus(); show("chat"); ask(q); return; }
  versus = versus ? null : { id, titre, cote }; drawVersus();
}
function drawVersus() {
  $("#versus").hidden = !versus;
  $("#versus span").textContent = versus ? `À comparer avec « ${versus.titre} » : choisissez « Comparer » sur un autre rapport.` : "";
}
$("#versus button").onclick = () => { versus = null; drawVersus(); };
function docActions(id, titre, cote, ...more) {
  const b = (t, f) => el("button", { type: "button", textContent: t, onclick: f });
  return el("div", { className: "acts" },
    b("Résumer", () => { show("chat"); ask(`Résume « ${titre} »`, id); }),
    b("Documents proches", () => { show("chat"); ask(`Documents similaires à « ${titre} »`, id); }),
    b("Feuille de route", () => { show("chat"); ask(`Feuille de route de « ${titre} »`, id); }),
    b("Questions de jury", () => { show("chat"); ask(`Questions de jury sur « ${titre} »`, id); }),
    b("Podcast", () => { show("chat"); ask(`Podcast du rapport « ${titre} »`, id); }),
    b("Interroger ce document", () => { show("chat"); setTarget(id, titre); }), b("Comparer", () => pick(id, titre, cote)), ...more);
}
function setTarget(id, titre) {
  target = id ? { id, titre } : null;
  $("#context").hidden = !id;
  $("#context span").textContent = id ? `Questions sur : ${titre}` : "";
  $("#q").focus();
}
$("#context button").onclick = () => setTarget(null);

/* --- question à la voix : enregistrée ici, transcrite par le serveur local --- */
const VOICE_MAX = 45;
let recorder = null;
function micState(state) {
  const b = $("#mic"), on = state === "ecoute";
  b.dataset.state = state; b.setAttribute("aria-pressed", on); b.disabled = state === "lecture";
  b.setAttribute("aria-label", on ? "Arrêter l'enregistrement" : "Poser la question à la voix");
  $("#q").placeholder = on ? "Parlez, puis appuyez de nouveau sur le micro…" : state === "lecture" ? "Transcription sur ce poste…" : "Posez votre question";
}
/* niveau réel du micro pendant l'écoute */
function waves(mic, rec) {
  const w = $("#wave"), ctx = new AudioContext(), an = ctx.createAnalyser(), data = new Uint8Array(32);
  an.fftSize = 64; ctx.createMediaStreamSource(mic).connect(an);
  if (!w.children.length) w.append(...Array.from({ length: 28 }, () => el("i")));
  w.hidden = false;
  const draw = () => {
    if (rec.state !== "recording") { w.hidden = true; ctx.close(); return; }
    an.getByteFrequencyData(data);
    [...w.children].forEach((b, i) => b.style.transform = `scaleY(${Math.max(.1, data[Math.abs(i - 14)] / 255)})`);
    setTimeout(() => requestAnimationFrame(draw), 40);
  };
  draw();
}
async function dictate() {
  if (recorder) { recorder.stop(); return; }
  let mic;
  try { mic = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, noiseSuppression: true, echoCancellation: true } }); }
  catch { $("#q").placeholder = "Micro refusé ou absent : autorisez-le dans le navigateur, ou écrivez votre question."; return; }
  window.speechSynthesis?.cancel();
  const bits = [], rec = recorder = new MediaRecorder(mic), timer = setTimeout(() => rec.state === "recording" && rec.stop(), VOICE_MAX * 1000);
  rec.ondataavailable = e => bits.push(e.data);
  rec.onstop = async () => {
    clearTimeout(timer); recorder = null; mic.getTracks().forEach(t => t.stop()); micState("lecture");
    const body = new FormData(); body.append("son", new Blob(bits, { type: rec.mimeType }), "question");
    let msg = "Je n'ai rien entendu. Réessayez plus près du micro.";
    try {
      const r = await api("/api/voix", { method: "POST", headers: { "X-PFE": "1" }, body }), q = $("#q");
      micState("repos");
      if (r.texte) { q.value = `${q.value.trim()} ${r.texte}`.trim(); q.dispatchEvent(new Event("input")); q.focus(); return; }
    } catch (e) { msg = e.message; micState("repos"); }
    $("#q").placeholder = msg;
  };
  rec.start(); micState("ecoute"); waves(mic, rec);
}
$("#mic").onclick = dictate;

/* --- restitution vocale : voix installées sur l'appareil uniquement --- */
function localVoice(lang) { return window.speechSynthesis?.getVoices().find(v => v.localService && v.lang.toLowerCase().startsWith(lang)); }
function speakButton(getText, lang) {
  const b = el("button", { type: "button", textContent: "Écouter" });
  b.onclick = () => {
    if (speechSynthesis.speaking) { speechSynthesis.cancel(); b.textContent = "Écouter"; return; }
    const u = new SpeechSynthesisUtterance(getText().replace(/\[\d+\]|\*/g, ""));
    u.voice = localVoice(lang); u.lang = u.voice.lang; u.onend = u.onerror = () => b.textContent = "Écouter";
    speechSynthesis.speak(u); b.textContent = "Arrêter";
  };
  return b;
}

/* --- conversation --- */
function bubble(question) {
  const text = el("div", { className: "text", dir: "auto" }), bot = el("article", { className: "bot" }, text);
  $("#log").append(el("div", { className: "me" }, el("p", { textContent: question, dir: "auto" })), bot);
  return { bot, text };
}
function footer(bot, full, ev) {
  const foot = el("div", { className: "foot" }, el("span", { textContent: ev.deja ? "Réponse déjà calculée" : `${ev.duree.toLocaleString("fr-FR")} s` }));
  const c = ev.confiance;
  if (c) foot.prepend(el("span", { className: `trust ${c.niveau}`, textContent: `Confiance ${TRUST[c.niveau]}`, title: `Pertinence du meilleur passage trouvé : ${Math.round(100 * c.score)} sur 100. Vérifiez toujours la source.` }));
  if (localVoice(ev.langue)) foot.append(speakButton(() => full, ev.langue));
  if (ev.id) for (const [t, v] of [["Utile", 1], ["Pas utile", -1]]) {
    const b = el("button", { type: "button", textContent: t });
    b.setAttribute("aria-pressed", "false");
    b.onclick = () => post("/api/avis", { id: ev.id, valeur: v }).then(() => foot.querySelectorAll("[aria-pressed]").forEach(x => x.setAttribute("aria-pressed", x === b))).catch(() => {});
    foot.append(b);
  }
  bot.append(foot);
}
/* suite proposée : un clic, sans avoir à formuler la question */
const SUITES = {
  fr: [["resume", "Résumer ce rapport", t => `Résume le rapport « ${t} »`], ["proches", "Rapports proches", t => `Quels sont les documents proches du rapport « ${t} » ?`], ["fiche", "Qui a encadré ce projet ?", t => `Qui a encadré le rapport « ${t} » ?`]],
  en: [["resume", "Summarize this report", () => "Summarize this report"], ["proches", "Similar reports", () => "Which documents are similar to this report?"], ["fiche", "Who supervised it?", () => "Who supervised this report?"]],
  ar: [["resume", "لخّص هذا التقرير", () => "لخّص هذا التقرير"], ["proches", "تقارير مشابهة", () => "ما هي التقارير المشابهة لهذا التقرير؟"], ["fiche", "من أشرف على هذا المشروع؟", () => "من أشرف على هذا المشروع؟"]],
};
function suite(bot, sources, ev) {
  if (ev.refus || new Set(sources.map(s => s.doc_id)).size !== 1) return;
  const { doc_id, titre } = sources[0];
  bot.append(el("div", { className: "suite" }, ...(SUITES[ev.langue] || SUITES.fr).filter(([r]) => r !== ev.route).map(([, label, q]) => el("button", { type: "button", dir: "auto", textContent: label, onclick: () => ask(q(titre), doc_id) }))));
}
const filters = () => Object.fromEntries([...new FormData($("#filters"))].filter(([, v]) => v));
async function ask(question, docId) {
  question = question.trim();
  if (!question || busy) return;
  busy = true; $("#send").disabled = true; $("#log").setAttribute("aria-busy", "true");
  $("#welcome")?.remove(); box.placeholder = HINT; window.speechSynthesis?.cancel();
  const log = $("#log"), { bot, text } = bubble(question), wait = el("div", { className: "wait", textContent: WAIT.recherche });
  bot.classList.add("busy"); bot.append(wait); log.scrollTop = log.scrollHeight;
  let full = "", ended = false, sources = [], schema;
  const stick = () => { if (log.scrollHeight - log.scrollTop - log.clientHeight < 160) log.scrollTop = log.scrollHeight; };
  const fail = msg => { wait.remove(); text.append(el("p", { className: "warn", textContent: msg })); bot.append(el("div", { className: "foot" }, el("button", { type: "button", textContent: "Réessayer", onclick: () => ask(question, docId) }))); };
  const handle = ev => {
    if (ev.type === "status") {
      wait.textContent = WAIT[ev.text] || "Un instant…";
      if (ev.lus?.length) wait.append(el("ul", { className: "lus" }, ...ev.lus.map(x => el("li", { dir: "auto", textContent: `${x.titre}, p. ${x.page}` }))));
    }
    else if (ev.type === "delta") { full += ev.text; render(full, text); }
    else if (ev.type === "schema") { schema = ev.schema; placer(schema, bot); }
    else if (ev.type === "sources") { wait.remove(); sources = ev.sources; if (ev.sources.length) bot.append(sourceBlock(ev.sources)); }
    else if (ev.type === "error") { ended = true; fail(ev.text); }
    else if (ev.type === "done") {
      ended = true; wait.remove();
      if (full) {
        footer(bot, full, ev); suite(bot, sources, ev);
        memoire = ev.memoire;
        remember({ question, texte: full, sources, schema, duree: ev.duree, langue: ev.langue });
      }
    }
    stick();
  };
  try {
    const r = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question, session, memoire, filtres: filters(), doc_id: docId ?? target?.id ?? null }) });
    if (!r.ok) throw new Error("status");
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = "";
    for (;;) {
      const { done, value } = await reader.read();
      buf += dec.decode(value || new Uint8Array(), { stream: !done });
      const lines = buf.split("\n"); buf = lines.pop();
      for (const l of lines) if (l) handle(JSON.parse(l));
      if (done) break;
    }
    if (!ended) fail("La réponse a été interrompue. Réessayez.");
  } catch { if (!ended) fail("Le serveur du chatbot ne répond pas. Vérifiez qu'il est démarré, puis réessayez."); }
  bot.classList.remove("busy"); busy = false; $("#send").disabled = false; log.setAttribute("aria-busy", "false");
}
const box = $("#q");
const grow = () => { box.style.height = "auto"; box.style.height = Math.min(box.scrollHeight + 2, 160) + "px"; };
box.oninput = grow;
box.onkeydown = e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#ask").requestSubmit(); } };
$("#ask").onsubmit = e => { e.preventDefault(); if (busy) return; const v = box.value; if (!v.trim()) return; box.value = ""; grow(); ask(v); };
const welcome = $("#welcome").cloneNode(true);
/* accueil : chiffres du corpus, comptés une fois, et exemples écrits dans la zone de saisie */
const STILL = matchMedia("(prefers-reduced-motion:reduce)").matches;
let counts = null, counted = false;
function drawCounts() {
  const box = $("#counts"); if (!box || !counts) return;
  box.replaceChildren(...counts.map(([n, t]) => el("div", {}, el("strong", { textContent: n.toLocaleString("fr-FR") }), t)));
  if (counted || STILL) return;
  counted = true;
  const t0 = performance.now(), nums = [...box.querySelectorAll("strong")];
  const step = now => {
    const k = Math.min(1, (now - t0) / 1400), e = 1 - (1 - k) ** 3;
    nums.forEach((s, i) => s.textContent = Math.round(counts[i][0] * e).toLocaleString("fr-FR"));
    if (k < 1 && box.isConnected) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
const HINT = "Posez votre question";
let hint = { i: 0, n: 0, rest: 20 };
if (!STILL) setInterval(() => {
  const q = $("#q");
  if (document.hidden || !$("#welcome") || q.value || ($("#mic").dataset.state || "repos") !== "repos") return;
  if (hint.rest > 0) { hint.rest--; return; }
  const text = EXAMPLES[hint.i % 4][1];
  q.placeholder = text.slice(0, ++hint.n);
  if (hint.n >= text.length) hint = { i: hint.i + 1, n: 0, rest: 45 };
}, 55);
function examples() {
  drawCounts();
  $("#examples")?.replaceChildren(...EXAMPLES.map(([label, t, path]) => {
    return el("button", { type: "button", dir: /[\u0600-\u06ff]/.test(t) ? "rtl" : "ltr", onclick: () => ask(t) }, icon(path), el("span", {}, el("b", { textContent: label }), t));
  }));
}
function fresh() {
  if (busy) return;
  session = newId(); memoire = null; fil = [];
  mark(null);
  $("#log").replaceChildren(welcome.cloneNode(true)); examples(); setTarget(null); drawPast(); drawer(false); show("chat");
}
$("#new").onclick = fresh;
$("#wipe").onclick = () => {
  if (busy || !confirm("Effacer toutes les conversations gardées dans ce navigateur ?")) return;
  past = []; savePast(); fresh();
};
drawPast();

/* --- catalogue --- */
const norm = s => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
let biblio = null, shown = 60;
async function loadDocs() {
  try {
    [catalogue, biblio] = await Promise.all([api("/api/documents"), api("/api/bibliotheque")]);
    drawBiblio(); drawDocs();
  } catch (e) { $("#docs").textContent = e.message; }
}
/* état de la bibliothèque : repris de PFE Manager */
function drawBiblio() {
  const n = k => biblio.statuts[k] || 0, pct = biblio.passages ? Math.floor(100 * biblio.vecteurs / biblio.passages) : 100;
  const cards = [["Rapports retenus", biblio.documents, ""], ["Doublons écartés", n("Doublon"), "Doublon"], ["Autres versions écartées", n("Variante"), "Variante"], ["Fiches à compléter", biblio.a_completer, "completer"], ["Erreurs de lecture", n("Erreur"), "Erreur"]];
  $("#biblio").replaceChildren(...cards.map(([t, v, k]) => {
    const b = el("button", { type: "button", onclick: () => { $("#etat").value = k; redraw(); } }, el("strong", { textContent: v.toLocaleString("fr-FR") }), t);
    b.setAttribute("aria-pressed", $("#etat").value === k); return b;
  }), ...(pct < 100 ? [el("p", { className: "note", textContent: `Recherche par le sens : ${pct} % des passages prêts. Les autres se trouvent déjà par mots-clés.` })] : []));
  const run = biblio.indexation;
  if (run.message) $("#biblio").append(el("p", { className: "note", textContent: (run.en_cours ? "Mise à jour en cours. " : "Dernière mise à jour. ") + run.message }));
  if (biblio.local && !run.en_cours) $("#biblio").append(el("p", { className: "note", textContent: `Nouvelle promotion : copiez ses rapports dans un sous-dossier daté, par exemple « PFE 2026-2027 », de ${biblio.dossier}, puis cliquez sur « Mettre à jour depuis le dossier ».` }));
  $("#update").hidden = !biblio.local; $("#update").disabled = run.en_cours;
  clearTimeout(timer); if (run.en_cours) timer = setTimeout(follow, 10000);
  $("#biblio").hidden = false;
}
const redraw = () => { shown = 60; if (biblio) drawBiblio(); drawDocs(); };
const fold = t => norm(t).split(/\s+/).filter(Boolean);
function drawEcartes(statut) {
  const words = fold($("#find").value);
  const rows = biblio.ecartes.filter(d => d.statut === statut && words.every(w => norm(`${d.fichier} ${d.titre}`).includes(w)));
  $("#docs").replaceChildren(el("p", { className: "note", textContent: rows.length ? `${rows.length} fichier${rows.length > 1 ? "s" : ""}` : "Aucun fichier dans cette catégorie." }),
    ...rows.slice(0, shown).map(d => el("article", { className: "doc" }, el("h2", { textContent: d.fichier.split("/").pop(), dir: "auto" }),
      d.titre ? el("p", { textContent: `Rapport gardé : ${d.titre}`, dir: "auto" }) : null,
      el("p", {}, "Fichier écarté : ", fileLink(d.fichier)),
      d.cible ? el("p", {}, `${d.note[0].toUpperCase()}${d.note.slice(1)} `, fileLink(d.cible)) : d.note ? el("p", { textContent: d.note, dir: "auto" }) : null,
      d.garde && d.garde !== d.cible ? el("p", {}, "Fichier gardé : ", fileLink(d.garde)) : null)), more(rows.length));
}
const more = total => total > shown ? el("button", { type: "button", textContent: `Afficher plus (${total - shown} restants)`, onclick: () => { shown += 60; drawDocs(); } }) : "";
function edit(d) {
  const f = $("#edit form"), list = v => v.split(/[,،]/).map(x => x.trim()).filter(Boolean);
  $("#edit-file").textContent = d.fichier; $("#edit-msg").textContent = "";
  f.titre.value = d.titre; f.auteurs.value = d.auteurs.join(", "); f.encadrants.value = d.encadrants.join(", "); f.annee.value = d.annee; f.type.value = d.type; f.specialite.value = d.specialite;
  f.onsubmit = async e => {
    e.preventDefault();
    const b = $("button[type=submit]", f); b.disabled = true;
    try {
      await post(`/api/documents/${d.id}`, { titre: f.titre.value.trim(), auteurs: list(f.auteurs.value), encadrants: list(f.encadrants.value), annee: f.annee.value.trim(), type: f.type.value, specialite: f.specialite.value }, "PUT");
      $("#edit").close(); $("#addmsg").textContent = "Classement corrigé. Le chatbot utilise déjà la nouvelle fiche."; await loadDocs(); boot();
    } catch (err) { $("#edit-msg").textContent = err.message; }
    b.disabled = false;
  };
  $("#edit").showModal();
}
$("#edit-no").onclick = () => $("#edit").close();
function drawDocs() {
  const f = filters(), words = fold($("#find").value), etat = $("#etat").value;
  if (etat && etat !== "completer") return drawEcartes(etat);
  const rows = catalogue.filter(d => (!etat || !d.complet) && Object.entries(f).every(([k, v]) => d[k] === v) &&
    words.every(w => norm([d.titre, d.cote, d.annee, ...d.auteurs, ...d.encadrants, ...d.mots_cles].join(" ")).includes(w)));
  $("#docs").replaceChildren(el("p", { className: "note", textContent: rows.length ? `${rows.length} document${rows.length > 1 ? "s" : ""}` : "Aucun document ne correspond. Élargissez la recherche ou retirez les filtres." }),
    ...rows.slice(0, shown).map(d => el("article", { className: "doc" },
      el("h2", { textContent: d.titre, dir: "auto" }),
      el("p", { textContent: `${d.auteurs.join(", ") || "Auteur à vérifier"} · ${d.type} · ${d.annee || "année à vérifier"} · ${d.specialite_nom} · ${LANGS[d.langue]} · ${d.pages} pages` }),
      d.encadrants.length ? el("p", { textContent: `Encadrement : ${d.encadrants.join(", ")}` }) : null,
      el("p", { textContent: `Cote ${d.cote} · ${d.emplacement}`, dir: "auto" }),
      d.a_verifier.length || d.pages_vides ? el("p", { className: "warn", textContent: [d.a_verifier.length ? `À vérifier : ${d.a_verifier.join(", ")}` : "", d.pages_vides ? `${d.pages_vides} page(s) image sans texte` : ""].filter(Boolean).join(" · ") }) : null,
      docActions(d.id, d.titre, d.ref, ...(biblio.local ? [el("button", { type: "button", textContent: "Corriger le classement", onclick: () => edit(d) }),
        fileLink(d.fichier, "Ouvrir le fichier", "button")] : []))))
    , more(rows.length));
}
$("#find").oninput = redraw;
$("#etat").onchange = redraw;
$("#filters").onchange = redraw;
$("#filters").onreset = () => setTimeout(redraw);
/* nouvelle promotion : le dossier est relu, seuls les fichiers nouveaux ou modifiés sont traités */
$("#update").onclick = async () => {
  try { await post("/api/bibliotheque/actualiser", {}); $("#addmsg").textContent = "Mise à jour lancée. Vous pouvez continuer à utiliser le chatbot."; setTimeout(follow, 4000); }
  catch (e) { $("#addmsg").textContent = e.message; }
};
let timer;
async function follow() {
  clearTimeout(timer);
  if ($("#biblio").offsetParent === null) return;      // catalogue fermé : le suivi reprend à son ouverture
  const before = biblio.documents;
  try { biblio = await api("/api/bibliotheque"); } catch { return; }
  if (biblio.documents !== before || !biblio.indexation.en_cours) { await loadDocs(); boot(); } else { drawBiblio(); }
}
$("#add").onchange = async e => {
  const files = [...e.target.files], msg = $("#addmsg"), bad = [], near = []; let last; if (!files.length) return;
  $("#add").disabled = true;
  for (const [i, f] of files.entries()) {
    msg.textContent = `Lecture de « ${f.name} » (${i + 1} sur ${files.length})…`;
    const data = new FormData(); data.append("fichier", f);
    try {
      last = await api("/api/documents", { method: "POST", headers: { "X-PFE": "1" }, body: data });
      if (last.proche_de) near.push(`« ${last.titre} » ressemble beaucoup à « ${last.proche_de} ».`);
    } catch (err) { bad.push(`${f.name} : ${err.message}`); }
  }
  const ok = files.length - bad.length;
  msg.textContent = [ok === 1 ? `« ${last.titre} » est ajouté et déjà interrogeable.` : ok ? `${ok} rapports sont ajoutés et déjà interrogeables.` : "", ok ? "La recherche par le sens se complète en arrière-plan." : "", ...near, ...bad].filter(Boolean).join(" ");
  if (ok) { await loadDocs(); boot(); }
  $("#add").disabled = false; e.target.value = "";
};

const bars = (title, rows) => {
  if (!rows.length) return [];
  const max = Math.max(...rows.map(r => r[1]));
  return [el("h2", { textContent: title }), ...rows.map(([t, n]) => { const i = el("i"); i.style.width = `${70 * n / max}%`; return el("div", { className: "row" }, el("span", { textContent: t, dir: "auto" }), el("span", {}, i, String(n))); }), el("br")];
};
/* --- statistiques --- */
async function loadStats() {
  let s;
  loadTrends();
  try { s = await api("/api/stats"); } catch (e) { $("#figures").textContent = e.message; return; }
  const sec = v => v === null ? "–" : `${v.toLocaleString("fr-FR")} s`;
  const pairs = [["Questions posées", s.questions], ["Durée médiane", sec(s.mediane)], ["Durée au 95e centile", sec(s.p95)], ["Réponses en moins de 10 s", s.sous_10s === null ? "–" : `${s.sous_10s.toLocaleString("fr-FR")} %`], ["Refus justifiés", s.refus], ["Avis utiles", s.avis.utile], ["Documents indexés", s.documents], ["Passages indexés", s.passages]];
  $("#figures").replaceChildren(...pairs.map(([t, v]) => el("div", {}, el("strong", { textContent: typeof v === "number" ? v.toLocaleString("fr-FR") : v }), t)));
  $("#top").replaceChildren(...bars("Documents les plus cités", s.top.map(d => [`${d.titre} (${d.cote})`, d.n])), ...bars("Type de demande", Object.entries(s.routes).map(([k, n]) => [TYPES[k] || k, n])), ...bars("Langue des questions", Object.entries(s.langues).map(([k, n]) => [LANGS[k] || k, n])));
}

/* tendances du corpus : part de chaque thème, promotion par promotion */
async function loadTrends() {
  let t;
  try { t = await api("/api/tendances"); } catch (e) { $("#trends").textContent = e.message; return; }
  const span = t.promotions.length > 1 ? `${t.promotions[0]} à ${t.promotions.at(-1)}` : "", pc = v => `${v.toLocaleString("fr-FR")} %`;
  const table = el("table"), head = el("tr", {}, el("th", { textContent: "Thème", scope: "col" }), ...t.promotions.map(p => el("th", { textContent: p.slice(2, 5) + p.slice(7), scope: "col" })), el("th", { textContent: "Rapports", scope: "col" }));
  const top = Math.max(1, ...t.themes.flatMap(x => x.parts));
  table.append(el("caption", { textContent: "Part des rapports de chaque promotion qui abordent le thème" }), el("thead", {}, head), el("tbody", {}, ...t.themes.map(x => el("tr", {},
    el("th", { scope: "row" }, el("button", { type: "button", className: "link", textContent: x.nom, title: "Voir ces rapports", onclick: () => { show("chat"); ask(`Quels projets portent sur ${x.nom.replace(/ \(.*/, "").toLowerCase()} ?`); } })),
    ...x.parts.map((v, i) => { const c = el("td", { textContent: pc(v), title: `${x.nom}, ${t.promotions[i]} : ${pc(v)}` }); c.dataset.n = v ? Math.ceil(5 * v / top) : 0; return c; }), el("td", { textContent: x.total })))));
  const up = [...t.themes].sort((a, b) => b.ecart - a.ecart)[0];
  $("#trends").replaceChildren(
    up && up.ecart > 1 ? el("p", {}, el("strong", { textContent: up.nom }), ` progresse le plus : ${pc(up.parts[0])} des rapports en ${t.promotions[0]}, ${pc(up.parts.at(-1))} en ${t.promotions.at(-1)}.`) : "",
    el("div", { className: "scroll", tabIndex: 0, ariaLabel: `Thèmes par promotion, ${span}` }, table),
    el("div", { className: "pair" }, el("div", {}, ...bars("Rapports par promotion", t.annees)), el("div", {}, ...bars("Rapports par spécialité", t.specialites)), el("div", {}, ...bars("Encadrants les plus présents", t.encadrants))));
}

/* --- démarrage --- */
async function boot() {
  try {
    const [f, h] = await Promise.all([api("/api/filtres"), api("/api/sante")]);
    $("#mic").hidden = !(h.voix && window.MediaRecorder && navigator.mediaDevices?.getUserMedia);      // micro permis sur localhost ou en HTTPS seulement
    for (const [k, vals] of Object.entries(f)) {
      if (k === "codes") continue;
      const s = $(`#f-${k}`), keep = s.value;
      s.replaceChildren(s.options[0], ...vals.map(o => el("option", { value: o.v, textContent: o.t })));
      s.value = keep;
    }
    $("#edit select[name=specialite]").replaceChildren(...f.codes.map(o => el("option", { value: o.v, textContent: o.t })));
    counts = [[h.documents, "rapports"], [f.specialite.length, "spécialités"], [f.annee.length, "promotions"], [f.langue.length, "langues"]];
    if ($("#counts") && !$("#counts").children.length) drawCounts();
    $("#corpus").textContent = `${h.documents.toLocaleString("fr-FR")} rapports dans la bibliothèque.`;
    $("#alert").hidden = !h.problemes.length; $("#alert").textContent = h.problemes.join(" ");
  } catch (e) { $("#alert").hidden = false; $("#alert").textContent = e.message; }
}
window.speechSynthesis?.getVoices();
preparerExplorer(); examples(); boot(); setInterval(boot, 60000);
try { reopen(sessionStorage.getItem(STORE)); } catch { /* navigation privée */ }
