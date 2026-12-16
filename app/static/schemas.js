"use strict";
/* Dessins : feuille de route, carte d'un sujet, graphiques, jauge d'originalité, réseau des personnes, frise.
   Tout est construit en nœuds DOM et SVG, sans bibliothèque ni ressource externe. Les aides $, el, post, api, show, ask viennent de app.js. */
const NS = "http://www.w3.org/2000/svg";
const svg = (tag, attrs = {}, ...kids) => { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); n.append(...kids); return n; };
const calm = () => matchMedia("(prefers-reduced-motion:reduce)").matches;
const nombre = v => v.toLocaleString("fr-FR");
function renvoi(bot, n, text = n, className = "cite") {
  const b = el("button", { type: "button", className, textContent: text, title: `Voir la source ${n}` });
  if (text === n) b.setAttribute("aria-label", `Voir la source ${n}`);
  b.onclick = () => reveal(bot, n);
  return b;
}

const DESSINS = {
  /* route sinueuse : une étape par virage */
  route(s, bot) {
    const road = side => svg("svg", { viewBox: "0 0 100 100", preserveAspectRatio: "none", class: "voie", "aria-hidden": "true" },
      ...["bord", "milieu"].map(c => svg("path", { class: c, d: side ? "M50 0C50 30 92 22 92 50S50 70 50 100" : "M50 0C50 30 8 22 8 50S50 70 50 100", "vector-effect": "non-scaling-stroke" })));
    return el("ol", { className: "route" }, ...s.etapes.map((e, k) => {
      const li = el("li", { className: k % 2 ? "b" : "a" }, road(k % 2), renvoi(bot, e.n, e.n, "borne"),
        el("div", { className: "etape" }, el("h4", { textContent: e.titre, dir: "auto" }), e.details.length ? el("ul", {}, ...e.details.map(d => el("li", { textContent: d, dir: "auto" }))) : null,
          renvoi(bot, e.n, `Page ${e.page}`, "link")));
      li.style.setProperty("--k", k);
      return li;
    }));
  },
  /* carte : le sujet au centre, ses thèmes voisins de chaque côté */
  carte(s, bot) {
    const branch = b => el("section", { className: "branche" }, el("h4", { dir: "auto" }, b.nom, el("small", { textContent: ` ${b.total}` })),
      el("ul", {}, ...b.feuilles.map(f => el("li", { dir: "auto" }, renvoi(bot, f.n), ` ${f.titre}${f.annee ? `, ${f.annee}` : ""}`))));
    const left = el("div", { className: "cote g" }, ...s.branches.filter((_, k) => k % 2).map(branch)), right = el("div", { className: "cote d" }, ...s.branches.filter((_, k) => !(k % 2)).map(branch));
    const heart = el("div", { className: "coeur" }, el("strong", { textContent: s.titre, dir: "auto" }), el("span", { textContent: `${nombre(s.total)} rapports` }));
    const lines = svg("svg", { class: "traits", "aria-hidden": "true" }), box = el("div", { className: "carte" }, lines, left, heart, right);
    const link = () => {
      const o = box.getBoundingClientRect(), c = heart.getBoundingClientRect();
      if (!o.width || getComputedStyle(lines).display === "none") return;
      lines.setAttribute("viewBox", `0 0 ${o.width} ${o.height}`);
      lines.replaceChildren(...[...box.querySelectorAll(".branche")].map(b => {
        const r = b.getBoundingClientRect(), west = r.left < c.left, x1 = (west ? c.left : c.right) - o.left, y1 = c.top + c.height / 2 - o.top, x2 = (west ? r.right : r.left) - o.left, y2 = r.top + 22 - o.top, m = (x1 + x2) / 2;
        return svg("path", { d: `M${x1} ${y1}C${m} ${y1} ${m} ${y2} ${x2} ${y2}` });
      }));
    };
    new ResizeObserver(link).observe(box);
    return box;
  },
  barres(s) {
    const max = Math.max(...s.valeurs.map(v => v.n));
    return el("div", { className: "barres" }, ...s.valeurs.flatMap(v => {
      const i = el("i"); i.style.width = `${100 * v.n / max}%`;
      return [el("span", { textContent: v.nom, dir: "auto" }), el("div", { title: `${v.nom} : ${nombre(v.n)} ${s.unite}` }, i, el("b", { textContent: nombre(v.n) }))];
    }));
  },
  colonnes(s) {
    const max = Math.max(...s.valeurs.map(v => v.n));
    return el("div", { className: "colonnes" }, ...s.valeurs.map(v => {
      const i = el("i"), part = v.sur ? ` sur ${nombre(v.sur)} (${nombre(Math.round(1000 * v.n / v.sur) / 10)} %)` : "";
      i.style.height = `${Math.max(1, 100 * v.n / max)}%`;
      return el("div", { title: `${v.nom} : ${nombre(v.n)} ${s.unite}${v.n === v.sur ? "" : part}` }, el("div", {}, el("b", { textContent: nombre(v.n) }), i), el("span", { textContent: v.nom.replace(/^20(\d\d)-20(\d\d)$/, "$1-$2") }));
    }));
  },
  /* jauge d'originalité : 0 = déjà fait, 100 = rien de proche */
  /* podcast : deux voix locales, sous-titres et renvoi à la page */
  podcast(s, bot) {
    const synth = window.speechSynthesis, stage = side => el("div", { className: `voix ${side}` }, el("i", { textContent: side === "a" ? "P" : "J" }), el("span", { textContent: side === "a" ? "Paul" : "Julie" }), el("b", {}, ...[1, 2, 3, 4, 5].map(() => el("u"))));
    const who = { a: stage("a"), b: stage("b") }, sub = el("p", { className: "soustitre", dir: "auto", textContent: s.titre }), page = el("span", { className: "renvoi" });
    const play = el("button", { type: "button", className: "primary", textContent: "Écouter" }), prev = el("button", { type: "button", textContent: "Précédent" }), next = el("button", { type: "button", textContent: "Suivant" });
    const bar = el("progress", { max: s.repliques.length, value: 0 }); bar.setAttribute("aria-label", "Avancement du podcast");
    let at = 0, turn = 0, on = false;
    const box = el("div", { className: "podcast" }, el("div", { className: "scene" }, who.a, who.b), sub, page, bar, el("div", { className: "regie" }, prev, play, next));
    const voice = side => {
      const all = synth.getVoices().filter(v => v.localService && v.lang.toLowerCase().startsWith(s.langue));
      const man = /paul|david|mark|henri|claude|thomas|guy/i, good = all.filter(v => man.test(v.name) === (side === "a"));
      return { voice: good.find(v => /paul|julie|david|zira/i.test(v.name)) || good[0] || all[0], alone: !good.length };
    };
    const look = () => { for (const k of ["a", "b"]) who[k].classList.toggle("parle", on && s.repliques[at]?.voix === k); play.textContent = on ? "Pause" : at ? "Reprendre" : "Écouter"; };
    const draw = () => { const r = s.repliques[at]; sub.textContent = r.texte; page.replaceChildren(...(r.n ? [renvoi(bot, r.n, `Source ${r.n}`, "link")] : [])); bar.value = at + 1; look(); };
    const stop = () => { turn++; on = false; synth.cancel(); look(); };
    const speak = () => {
      if (!box.isConnected) return stop();
      const me = ++turn, r = s.repliques[at], v = voice(r.voix), u = new SpeechSynthesisUtterance(r.texte);
      synth.cancel(); on = true; draw();
      u.voice = v.voice; u.lang = v.voice.lang; u.rate = 1.04; u.pitch = v.alone ? (r.voix === "a" ? 0.75 : 1.2) : 1;
      u.onend = () => { if (me !== turn) return; if (at < s.repliques.length - 1) { at++; setTimeout(() => me === turn && speak(), 260); } else { at = 0; stop(); } };
      u.onerror = () => { if (me === turn) stop(); };
      synth.speak(u);
    };
    const go = d => { at = Math.min(s.repliques.length - 1, Math.max(0, at + d)); if (on) speak(); else draw(); };
    play.onclick = () => on ? stop() : synth?.getVoices().length && voice("a").voice ? speak() : (sub.textContent = "Aucune voix locale n'est installée sur cet appareil. Le dialogue reste lisible ci-dessous.");
    prev.onclick = () => go(-1); next.onclick = () => go(1);
    return box;
  },
  jauge(s, bot) {
    const arc = "M12 60A48 48 0 0 1 108 60", full = Math.PI * 48, val = svg("path", { class: "val", d: arc, "stroke-dasharray": `${full * s.score / 100} ${full}` });
    return el("div", { className: `jauge ${s.niveau}` },
      el("div", { className: "cadran", role: "img", ariaLabel: `Originalité ${s.score} sur 100` }, svg("svg", { viewBox: "0 0 120 66" }, svg("path", { class: "fond", d: arc }), val), el("strong", { textContent: s.score }), el("span", { textContent: s.legende })),
      el("div", { className: "proches" }, el("h4", { textContent: s.titre }), ...s.proches.map(p => { const i = el("i"); i.style.width = `${p.p}%`; return el("div", {}, renvoi(bot, p.n), el("span", { textContent: p.titre, dir: "auto" }), el("div", { title: `Proximité ${p.p} %` }, i), el("b", { textContent: `${p.p} %` })); })));
  },
};
function dessiner(s, bot) {
  const make = DESSINS[s?.genre];
  if (!make) return "";
  return el("figure", { className: `schema s-${s.genre}` }, make(s, bot));
}

/* --- Explorer : carte des connaissances --- */
const GENRES = { theme: "Domaine", encadrant: "Encadrant", etudiant: "Étudiant", rapport: "Rapport" };
const DEMANDE = { theme: n => `Quels projets portent sur ${n.replace(/ \(.*/, "").toLowerCase()} ?`, encadrant: n => `Quels projets a encadrés ${n} ?`, etudiant: n => `Quel est le projet de ${n} ?` };
let reseau = null, chemin = [], places = new Map(), boucle = 0;
/* étiquette coupée en deux lignes au plus */
function lignes(t, n) {
  const out = [""];
  for (const w of t.split(" ")) {
    if (out.at(-1) && (out.at(-1) + " " + w).length > n) { if (out.length === 2) { out[1] = court(out[1] + " " + w, n); break; } out.push(w); } else out[out.length - 1] = (out.at(-1) + " " + w).trim();
  }
  return out.map(l => court(l, n + 4));
}
const court = (t, n = 24) => t.length > n ? t.slice(0, n - 1).trimEnd() + "…" : t;

async function ouvrir(genre = "", nom = "", back = false) {
  let d;
  try { d = await post("/api/reseau", { genre, nom }); } catch (e) { $("#fiche-noeud").replaceChildren(el("p", { className: "warn", textContent: e.message })); return; }
  if (!back) chemin.push([genre, nom]);
  $("#reseau-retour").disabled = chemin.length < 2;
  reseau = d; tracer(d); detail(d);
}
function detail(d) {
  const box = $("#fiche-noeud");
  if (!d.centre) {
    box.replaceChildren(el("h2", { textContent: "Vue d'ensemble" }), el("p", { textContent: `Les 12 domaines les plus traités et les 16 encadrants les plus présents, sur ${nombre(d.total)} rapports. Un trait relie un encadrant aux domaines de ses projets.` }), el("p", { className: "note", textContent: "Cliquez sur un point pour voir ses voisins, ou cherchez un nom." }));
    return;
  }
  const rapport = d.genre === "rapport", id = rapport ? +d.centre.slice(8) : null;
  box.replaceChildren(el("small", { className: `puce ${d.genre}`, textContent: GENRES[d.genre] }), el("h2", { textContent: d.nom, dir: "auto" }),
    rapport ? el("p", { className: "note", textContent: [d.rapports[0].auteurs.join(", "), d.rapports[0].annee, d.rapports[0].type, d.rapports[0].cote].filter(Boolean).join(" · "), dir: "auto" }) : el("p", { className: "note", textContent: `${nombre(d.total)} rapport${d.total > 1 ? "s" : ""}` }),
    rapport ? docActions(id, d.nom, d.rapports[0].cote) : el("button", { type: "button", className: "primary", textContent: "Interroger le chatbot", onclick: () => { show("chat"); ask(DEMANDE[d.genre](d.nom)); } }),
    rapport ? "" : el("ul", {}, ...d.rapports.map(r => el("li", {}, el("button", { type: "button", className: "link", textContent: r.titre, dir: "auto", onclick: () => ouvrir("rapport", String(r.id)) }), el("small", { textContent: [r.auteurs.join(", "), r.annee].filter(Boolean).join(", "), dir: "auto" })))),
    !rapport && d.total > d.rapports.length ? el("p", { className: "note", textContent: `Les ${d.rapports.length} plus récents sont montrés.` }) : "");
  box.scrollTop = 0;
}
function tracer(d) {
  cancelAnimationFrame(boucle);
  const board = $("#reseau"), small = board.clientWidth < 620, W = small ? 460 : Math.max(760, board.clientWidth), H = small ? 620 : Math.max(520, board.clientHeight);
  board.setAttribute("viewBox", `0 0 ${W} ${H}`);
  const top = Math.max(...d.noeuds.map(n => n.poids)), nodes = d.noeuds.map((n, k) => {
    const old = places.get(n.id), a = 2.4 * k, r = 40 + 12 * Math.sqrt(k) * 4;
    const R = n.id === d.centre ? 26 : n.genre === "rapport" ? 9 : 8 + 15 * Math.sqrt(n.poids / top);
    return { ...n, r: R, x: n.id === d.centre && !old ? W / 2 : old?.x ?? W / 2 + r * Math.cos(a), y: old?.y ?? H / 2 + r * Math.sin(a), vx: 0, vy: 0, fixe: n.id === d.centre };
  });
  const by = new Map(nodes.map(n => [n.id, n])), links = d.liens.map(([a, b, w]) => ({ a: by.get(a), b: by.get(b), w })).filter(l => l.a && l.b), most = Math.max(1, ...links.map(l => l.w));
  for (const l of links) { l.line = svg("line", { "stroke-width": 1 + 3.5 * l.w / most }); l.centre = l.a.fixe || l.b.fixe; if (!l.centre && d.centre) l.line.setAttribute("class", "second"); }
  for (const n of nodes) {
    const tip = `${GENRES[n.genre]} : ${n.nom}${n.genre === "rapport" ? "" : `, ${nombre(n.poids)} rapport${n.poids > 1 ? "s" : ""}`}`;
    const mots = lignes(n.nom, n.fixe ? 26 : 19);
    n.w = Math.max(2 * n.r, Math.max(...mots.map(l => l.length)) * (n.fixe ? 7.8 : 6.7)) + 10; n.bas = n.r + 6 + 14 * mots.length;
    n.g = svg("g", { class: `point ${n.genre}${n.fixe ? " centre" : ""}`, tabindex: "0", role: "button", "aria-label": tip }, svg("title", {}, tip),
      n.genre === "rapport" ? svg("rect", { x: -n.r, y: -n.r, width: 2 * n.r, height: 2 * n.r, rx: 4 }) : svg("circle", { r: n.r }), svg("text", { "text-anchor": "middle" }, ...mots.map((l, i) => svg("tspan", { x: 0, y: n.r + 14 + 14 * i }, l))));
    let from = null, moved = false;
    n.g.onpointerdown = e => { from = [e.clientX, e.clientY]; moved = false; n.g.setPointerCapture(e.pointerId); };
    n.g.onpointermove = e => {
      if (!from) return;
      if (Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 5) moved = true;
      if (moved) { const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(board.getScreenCTM().inverse()); n.x = p.x; n.y = p.y; n.tenu = true; if (heat < .12) { heat = .12; boucle = requestAnimationFrame(frame); } }
    };
    n.g.onpointerup = () => { from = null; n.tenu = false; if (!moved && !n.fixe) ouvrir(n.genre, n.cle); };
    n.g.onkeydown = e => { if ((e.key === "Enter" || e.key === " ") && !n.fixe) { e.preventDefault(); ouvrir(n.genre, n.cle); } };
    n.g.onpointerenter = n.g.onfocus = () => { for (const l of links) l.line.classList.toggle("vif", l.a === n || l.b === n); };
    n.g.onpointerleave = n.g.onblur = () => links.forEach(l => l.line.classList.remove("vif"));
  }
  board.replaceChildren(...links.map(l => l.line), ...nodes.map(n => n.g));
  let heat = 1;
  const space = Math.min(165, Math.sqrt(W * H / nodes.length));
  const step = () => {
    for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
      const a = nodes[i], b = nodes[j];
      let dx = b.x - a.x || .1, dy = (b.y - a.y || .1) * 1.35;      // les étiquettes sont larges : plus d'air de gauche à droite
      const r = Math.hypot(dx, dy), f = Math.min(12, (space * space * 1.1) / (r * r));
      dx /= r; dy /= r; a.vx -= dx * f; a.vy -= dy * f; b.vx += dx * f; b.vy += dy * f;
    }
    for (const l of links) {
      const dx = l.b.x - l.a.x, dy = l.b.y - l.a.y, r = Math.hypot(dx, dy) || 1, f = (r - space * (l.centre ? 1.25 : 1)) * (l.centre ? .035 : .012);
      l.a.vx += dx / r * f; l.a.vy += dy / r * f; l.b.vx -= dx / r * f; l.b.vy -= dy / r * f;
    }
    for (const n of nodes) {
      n.vx += (W / 2 - n.x) * .005; n.vy += (H / 2 - n.y) * .008;
      if (n.fixe && !n.tenu) { n.x += (W / 2 - n.x) * .08; n.y += (H / 2 - n.y) * .08; }
      else if (!n.tenu) { n.x = Math.min(W - 70, Math.max(70, n.x + n.vx * heat)); n.y = Math.min(H - n.r - 20, Math.max(n.r + 6, n.y + n.vy * heat)); }
      n.vx *= .55; n.vy *= .55;
    }
    for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {      // deux étiquettes ne se recouvrent pas
      const a = nodes[i], b = nodes[j], ox = (a.w + b.w) / 2 - Math.abs(b.x - a.x), up = a.y < b.y ? a : b, low = up === a ? b : a, oy = up.y + up.bas + 4 - (low.y - low.r);
      if (ox <= 0 || oy <= 0) continue;
      const [ka, kb] = a.fixe ? [0, 1] : b.fixe ? [1, 0] : [.5, .5];
      if (ox < oy) { const s = (a.x < b.x ? 1 : -1) * ox * .4; a.x -= s * ka; b.x += s * kb; } else { up.y -= oy * .4 * (up === a ? ka : kb); low.y += oy * .4 * (low === a ? ka : kb); }
    }
    for (const n of nodes) if (!n.tenu) { n.x = Math.min(W - n.w / 2, Math.max(n.w / 2, n.x)); n.y = Math.min(H - n.bas - 4, Math.max(n.r + 6, n.y)); }
    heat *= .985;
  };
  const paint = () => {
    for (const l of links) { l.line.setAttribute("x1", l.a.x); l.line.setAttribute("y1", l.a.y); l.line.setAttribute("x2", l.b.x); l.line.setAttribute("y2", l.b.y); }
    for (const n of nodes) { n.g.setAttribute("transform", `translate(${n.x.toFixed(1)} ${n.y.toFixed(1)})`); places.set(n.id, { x: n.x, y: n.y }); }
  };
  const frame = () => { step(); step(); step(); paint(); if (heat > .03) boucle = requestAnimationFrame(frame); };
  if (calm()) { for (let k = 0; k < 260; k++) step(); paint(); } else frame();
}

/* --- Explorer : frise des tendances --- */
let frise = null, annee = 0, lecture = 0, suivi = "";
const part = (t, k) => 100 * t.n[k] / frise.rapports[k];
async function ouvrirFrise() {
  if (!frise) {
    try { frise = await api("/api/frise"); } catch (e) { $("#frise-barres").textContent = e.message; return; }
    for (const t of frise.themes) {
      t.ligne = el("button", { type: "button", className: "course", onclick: () => { suivi = suivi === t.nom ? "" : t.nom; poser(annee); } }, el("span", { textContent: t.nom }), el("div", {}, t.barre = el("i"), t.texte = el("b")));
      t.ligne.setAttribute("aria-label", `${t.nom} : voir son évolution`);
    }
    $("#frise-barres").replaceChildren(...frise.themes.map(t => t.ligne));
    $("#frise-annee").max = frise.promotions.length - 1;
    poser(0); jouer();
  }
}
function poser(k) {
  annee = k; $("#frise-annee").value = k; $("#frise-titre").textContent = frise.promotions[k]; $("#frise-note").textContent = `${nombre(frise.rapports[k])} rapports dans cette promotion`;
  $("#frise-annee").setAttribute("aria-valuetext", frise.promotions[k]);
  const order = [...frise.themes].sort((a, b) => part(b, k) - part(a, k)), max = Math.max(...frise.themes.flatMap(t => frise.promotions.map((_, j) => part(t, j))));
  order.forEach((t, rank) => {
    t.ligne.style.transform = `translateY(${rank * 44}px)`; t.ligne.classList.toggle("hors", rank > 9); t.ligne.tabIndex = rank > 9 ? -1 : 0;
    t.ligne.setAttribute("aria-pressed", t.nom === suivi);
    t.barre.style.width = `${78 * part(t, k) / max}%`; t.texte.textContent = `${nombre(Math.round(10 * part(t, k)) / 10)} %`; t.ligne.title = `${t.nom}, ${frise.promotions[k]} : ${t.n[k]} rapports sur ${frise.rapports[k]}`;
  });
  const t = frise.themes.find(x => x.nom === suivi);
  $("#frise-detail").replaceChildren(...t ? [el("h3", { textContent: `${t.nom}, promotion par promotion` }), DESSINS.colonnes({ unite: "rapports", valeurs: frise.promotions.map((p, j) => ({ nom: p, n: t.n[j], sur: frise.rapports[j] })) }), el("button", { type: "button", textContent: "Voir ces rapports", onclick: () => { show("chat"); ask(DEMANDE.theme(t.nom)); } })] : [el("p", { className: "note", textContent: "Cliquez sur un thème pour suivre son évolution." })]);
}
function jouer() {
  clearInterval(lecture);
  if (annee === frise.promotions.length - 1) poser(0);
  $("#frise-jouer").textContent = "Pause";
  lecture = setInterval(() => { if (annee < frise.promotions.length - 1) poser(annee + 1); if (annee === frise.promotions.length - 1) pause(); }, 1900);
}
function pause() { clearInterval(lecture); lecture = 0; $("#frise-jouer").textContent = "Lancer l'animation"; }

/* --- Explorer : organismes d'accueil --- */
let orga = null;
async function ouvrirOrga() {
  if (orga) return;
  try { orga = await api("/api/organismes"); } catch (e) { $("#orga-note").textContent = e.message; return; }
  $("#orga-note").textContent = `${nombre(orga.projets)} rapports sur ${nombre(orga.total)} nomment l'organisme qui les a accueillis dans leurs premières pages, en plus de l'Académie militaire. Le repérage est automatique : vérifiez dans le rapport.`;
  if (!orga.organismes.length) return;
  const max = orga.organismes[0].projets.length;
  for (const o of orga.organismes) {
    const bar = el("i"); bar.style.width = `${78 * o.projets.length / max}%`;
    o.ligne = el("button", { type: "button", className: "course", title: o.nom, onclick: () => choisirOrga(o) }, el("span", { textContent: o.sigle }), el("div", {}, bar, el("b", { textContent: nombre(o.projets.length) })));
    o.ligne.setAttribute("aria-label", `${o.nom} : ${o.projets.length} projets`);
  }
  $("#orga-barres").replaceChildren(...orga.organismes.map(o => o.ligne));
  choisirOrga(orga.organismes[0]);
}
function choisirOrga(o) {
  orga.organismes.forEach(x => x.ligne.setAttribute("aria-pressed", x === o));
  $("#orga-detail").replaceChildren(el("h3", { textContent: o.nom }), el("p", { className: "note", textContent: o.ville }),
    el("ul", {}, ...o.projets.map(p => el("li", {}, el("button", { type: "button", className: "link", dir: "auto", textContent: p.titre, title: "Demander un résumé", onclick: () => { show("chat"); ask(`Résume le rapport « ${p.titre} »`, p.id); } }), el("small", { textContent: [p.type, p.annee, p.auteurs.join(", ")].filter(Boolean).join(" · ") })))));
}

/* --- Explorer : onglets, recherche, originalité, jury --- */
function volet(name) {
  document.querySelectorAll("#explorer [role=tab]").forEach(b => { const on = b.dataset.volet === name; b.setAttribute("aria-selected", on); b.tabIndex = on ? 0 : -1; });
  document.querySelectorAll("#explorer .volet").forEach(v => v.hidden = v.id !== `v-${name}`);
  if (name !== "frise" && lecture) pause();
  if (name === "carte" && !reseau) ouvrir();
  if (name === "frise") ouvrirFrise();
  if (name === "orga") ouvrirOrga();
}
function suggerer(input, list, genre, choose) {
  let timer, last = 0;
  input.oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const me = ++last, text = input.value.trim();
      const got = text.length < 2 ? [] : await post("/api/reseau/chercher", { texte: text, genre }).catch(() => []);
      if (me !== last) return;
      list.replaceChildren(...got.map(g => el("li", {}, el("button", { type: "button", dir: "auto", onclick: () => { input.value = ""; list.replaceChildren(); choose(g); } }, g.nom, el("small", { textContent: genre ? "" : `${GENRES[g.genre]}${g.genre === "rapport" ? "" : `, ${nombre(g.n)}`}` })))));
      if (text.length > 1 && !got.length) list.replaceChildren(el("li", { className: "note", textContent: "Aucun résultat." }));
    }, 220);
  };
}
function preparerExplorer() {
  const tabs = [...document.querySelectorAll("#explorer [role=tab]")];
  tabs.forEach((b, k) => {
    b.onclick = () => volet(b.dataset.volet);
    b.onkeydown = e => { const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key]; if (d) { const n = tabs[(k + d + tabs.length) % tabs.length]; n.focus(); n.click(); } };
  });
  $("#reseau-tout").onclick = () => ouvrir();
  $("#reseau-retour").onclick = () => { if (chemin.length > 1) { chemin.pop(); ouvrir(...chemin.at(-1), true); } };
  suggerer($("#reseau-cherche"), $("#reseau-liste"), "", g => ouvrir(g.genre, g.cle));
  suggerer($("#jury-cherche"), $("#jury-liste"), "rapport", g => { show("chat"); ask(`Questions de jury sur « ${g.nom} »`, +g.cle); });
  suggerer($("#podcast-cherche"), $("#podcast-liste"), "rapport", g => { show("chat"); ask(`Podcast du rapport « ${g.nom} »`, +g.cle); });
  $("#v-idee").onsubmit = e => { e.preventDefault(); const t = $("#idee").value.trim().replace(/\s+/g, " "); if (t) { show("chat"); ask(`Mon idée : ${t}`); } };
  $("#frise-jouer").onclick = () => lecture ? pause() : jouer();
  $("#frise-annee").oninput = e => { pause(); poser(+e.target.value); };
}
