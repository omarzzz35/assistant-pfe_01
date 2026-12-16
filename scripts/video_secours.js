// Vidéo de secours (O1) : rejoue la démonstration dans Chrome et l'enregistre dans data/video (exclu du dépôt : elle montre le corpus).
// Usage : node scripts/video_secours.js [scènes séparées par des virgules]   (PLAYWRIGHT = dossier du module playwright, URL = adresse du chatbot)
const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
const path = require("path"), fs = require("fs");
const URL = process.env.URL || "http://localhost:8001", OUT = path.join(__dirname, "..", "data", "video");
const only = (process.argv[2] || "").split(",").filter(Boolean), sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROME || "C:/Program Files/Google/Chrome/Application/chrome.exe" });
  const ctx = await b.newContext({ viewport: { width: 1280, height: 720 }, colorScheme: "light", locale: "fr-FR", recordVideo: { dir: OUT, size: { width: 1280, height: 720 } } });
  const p = await ctx.newPage(), t0 = Date.now(), log = [];
  await p.goto(URL); await p.waitForSelector("#examples button");
  const say = text => p.evaluate(t => {
    let d = document.getElementById("legende");
    if (!d) { d = document.createElement("div"); d.id = "legende"; document.body.append(d); Object.assign(d.style, { position: "fixed", bottom: "16px", left: "12px", zIndex: 9, width: "246px", boxSizing: "border-box", background: "#9c1b2c", color: "#fff", font: "600 19px/1.35 Segoe UI, sans-serif", padding: "12px 18px", borderRadius: "10px", boxShadow: "0 4px 18px #0005" }); }
    d.textContent = t;
  }, text);
  const ask = async (q, hold = 4500) => {
    await p.click("#q"); await p.locator("#q").pressSequentially(q, { delay: 28 }); await sleep(250); await p.keyboard.press("Enter");
    const t = Date.now(), n = await p.locator(".bot").count();
    await p.waitForFunction(() => document.querySelector("#log").getAttribute("aria-busy") === "true", null, { timeout: 5000 }).catch(() => {});
    await p.waitForFunction(() => document.querySelector("#log").getAttribute("aria-busy") === "false", null, { timeout: 120000 });
    log.push([q, ((Date.now() - t) / 1000).toFixed(1) + " s"]);
    await p.evaluate(() => { const l = document.querySelector("#log"), m = [...l.querySelectorAll(".me")].pop(); l.scrollTo({ top: m.offsetTop - l.offsetTop - 12, behavior: "smooth" }); });
    await sleep(hold);
  };
  const fresh = () => p.click("#new");
  const scenes = {
    accueil: async () => { await say("Assistant PFE/PFA : 1 082 rapports, en français, arabe et anglais, sans connexion"); await sleep(3500); },
    preuve: async () => {
      await say("Une question, une réponse, sa source"); await ask("Quels capteurs sont utilisés dans les gants intelligents ?", 3000);
      await say("La preuve : le passage cité, surligné dans la page du rapport");
      const s = p.locator(".bot").last().locator(".src summary").first();
      await s.click(); await p.locator(".proof img").first().waitFor({ timeout: 8000 }).catch(() => log.push(["preuve", "ABSENTE"]));
      await p.locator(".src[open]").last().evaluate(e => e.scrollIntoView({ block: "start", behavior: "smooth" })); await sleep(5500);
    },
    suite: async () => { await fresh(); await say("Il garde le fil de la conversation"); await ask("Quels projets portent sur les drones ?", 3500); await ask("Et leurs encadrants ?", 4000); },
    anglais: async () => { await fresh(); await say("Question en anglais, réponse en anglais"); await ask("Which sensors are used in the smart gloves project?", 4000); },
    refus: async () => { await fresh(); await say("Hors du corpus, il refuse au lieu d'inventer"); await ask("Quelle est la capitale de l'Australie ?", 3500); },
    idee: async () => { await fresh(); await say("Tester une idée de sujet : est-elle originale ?"); await ask("Mon idée : un drone qui détecte les feux de forêt par caméra thermique", 5000); },
    dessin: async () => { await fresh(); await say("Il dessine aussi la réponse"); await ask("carte mentale de l'intelligence artificielle", 5000); },
    explorer: async () => {
      await say("Carte des connaissances : domaines, encadrants et rapports reliés"); await p.click('[data-view="explorer"]'); await sleep(5000);
      await p.locator(".point.theme", { hasText: "Drones" }).locator("circle").click(); await sleep(5500);
      await say("Les thèmes, promotion par promotion"); await p.click("#t-frise"); await sleep(9000);
    },
  };
  for (const [k, f] of Object.entries(scenes)) if (!only.length || only.includes(k)) await f();
  const v = p.video(); await ctx.close(); await b.close();
  const f = path.join(OUT, "demo.webm"); fs.rmSync(f, { force: true }); fs.renameSync(await v.path(), f);
  console.log(log, "durée", ((Date.now() - t0) / 1000).toFixed(0), "s", f);
})().catch(e => { console.error(e); process.exit(1); });
