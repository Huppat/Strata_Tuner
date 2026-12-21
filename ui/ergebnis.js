"use strict";
// Die Ergebnis-Seite für sich: sie fragt denselben Lauf ab wie die Options-Seite (/api/sweep) und
// zeichnet ihn hier breit. Ein Neuladen dieser Seite unterbricht den Messlauf nicht — der läuft im
// Helfer, nicht im Bildschirm.

// Wie oft die Seite sich aktualisiert, während ein Messlauf läuft.
const AKTUAL_INTERVALL_S = 10;

const text = (wert) => (wert === null || wert === undefined || wert === "" ? "—" : String(wert));
const anzeige = (wert) => (wert === true ? "an" : wert === false ? "aus" :
                           wert === null || wert === undefined ? "—" : String(wert));

// Die Schwelle, gegen die der Lauf wirklich verglichen hat: der größere Wert aus eingetragenem
// Ausschlag und gemessenem Rauschen der Basis. Ältere Läufe kennen das Feld noch nicht.
const schwelle_von = (stand) => (stand.bewertung || {}).schwelle ?? stand.schwelle_wirksam
                                ?? stand.rauschen_prozent ?? "—";

async function frage(pfad) {
  const antwort = await fetch(pfad);
  if (!antwort.ok) throw new Error(pfad + ": " + antwort.status);
  return antwort.json();
}

async function frageOptional(pfad) {
  try {
    const antwort = await fetch(pfad);
    return antwort.ok ? antwort.json() : [];
  } catch (fehler) {
    return [];
  }
}

function stufenTabelle(mess) {
  const stufen = mess.stufen || {};
  // Zwei Zahlen pro Stufe: der Median der Runden und die beste Runde. Die Spanne der Runden wird
  // nur berichtet; gesperrt wird wegen ihr nichts mehr.
  const zahl = (median, best) => `${text(median)}` +
    (best === null || best === undefined ? "" : ` <span class="best">· beste ${best}</span>`);
  const reihen = ["kurz", "mittel", "lang"].filter((name) => stufen[name]).map((name) => {
    const s = stufen[name];
    return `<tr><td>${s.anzeige || name}</td><td>${text(s.prompt_woerter)}</td><td>${text(s.generiert_woerter)}</td>` +
      `<td>${text(s.antwort_woerter)}</td><td>${text(s.denken_woerter)}</td>` +
      `<td>${zahl(s.ttft_ms, s.bestwert)}</td>` +
      `<td>${zahl(s.decode_tok_s, s.hauptfeld === "decode_tok_s" ? s.bestwert : null)}</td>` +
      `<td>${zahl(s.prompt_tok_s, s.hauptfeld === "prompt_tok_s" ? s.bestwert : null)}</td>` +
      `<td>${text(s.streuung_prozent !== undefined ? s.streuung_prozent + " %" : s.streuung)}</td>` +
      `<td>${s.grund ? `<span class="grund">${s.grund}</span>` : ""}</td></tr>`;
  }).join("");
  return `<table class="tabelle"><thead><tr><th>Stufe</th><th>Prompt-Wörter</th><th>erzeugt</th>` +
    `<th>Antwort-Wörter</th><th>Denk-Wörter</th><th>Reaktion ms</th><th>Wörter/s Antworten</th>` +
    `<th>Wörter/s Lesen</th><th>Spanne</th><th>Hinweis</th></tr></thead><tbody>${reihen}</tbody></table>`;
}

function qualitaetsListe(mess) {
  const tests = (mess && mess.qualitaet) || [];
  if (!tests.length) return '<p class="leer">Keine Testanfragen gemessen.</p>';
  return `<ul class="tests">${tests.map((t) => {
    const kle = t.bestanden === true ? "bestanden" : t.bestanden === false ? "falsch" : "ungetestet";
    const sprache = t.bestanden === true ? "bestanden" : t.bestanden === false ? "nicht bestanden" :
      "nicht gemessen";
    return `
    <li class="test ${kle}">
      <b>${t.name}</b> — ${sprache} ·
      ${text(t.antwort_woerter)} Antwort-Wörter, ${text(t.denken_woerter)} Denk-Wörter
      ${t.decode_tok_s ? `, ${text(t.decode_tok_s)} Wörter/s bei der Länge` : ""}
      ${t.grund ? ` · <span class="grund">${t.grund}</span>` : ""}
      <pre class="antworttext">${t.antwort || "(keine sichtbare Antwort)"}</pre>
      ${t.antwort ? "" : `<pre class="antworttext gedacht">nur gedacht: ${t.gedacht || "(nichts)"}</pre>`}
    </li>`;
  }).join("")}</ul>`;
}

function bewertungsBlock(stand) {
  const bw = stand.bewertung || {};
  if (!bw.punkte) return "";
  const zahlen = ["Antworten", "Prompt lesen", "Reaktion"].map((name) => {
    const wert = (bw.felder || {})[name];
    const best = (bw.felder || {})[name + " best"];
    const ohne = (wert === null || wert === undefined);
    const anzeige = ohne ? "—" : (wert > 0 ? "+" : "") + wert + " %";
    const zweite = (best === null || best === undefined) ? "" : (best > 0 ? "+" : "") + best + " % beste Runde";
    const kelas = ohne ? "" : (wert > 0 ? "zu" : wert < 0 ? "ab" : "");
    return `<div class="zahl ${kelas}"><b>${anzeige}</b>` +
      `${zweite ? `<i>${zweite}</i>` : ""}<span>${name}</span></div>`;
  }).join("");
  const schnellster = schnellsterKandidat(stand);
  const knopf = schnellster === null ? "" :
    `<p class="uebernehmen"><button class="primary" data-speichern="${schnellster}"
        title="die Änderungen dieses Kandidaten in die Config schreiben${
          brauchtNeustart(stand.ergebnisse[schnellster]) ? " und die Engine neu starten" : ""}">
        Gruppe speichern: ${text((stand.ergebnisse[schnellster] || {}).knopf)}</button>
       <span class="klein" data-meldung></span></p>`;
  return `<section class="bewertung">
    <h2>Gesamtbewertung${bw.bester ? " — bester Kandidat: " + bw.bester : ""}</h2>
    <div class="zahlen">${zahlen}</div>
    <ul class="punkte">${bw.punkte.map((s) => "<li>" + s + "</li>").join("")}</ul>${knopf}
  </section>`;
}

// Der schnellste Kandidat, der genommen werden will: die Reihenfolge folgt dem Tempo, denn das
// ist der Zweck des Tuners. Ein Kandidat ohne „nehmen"-Urteil kommt nicht in die engste Wahl.
function schnellsterKandidat(stand) {
  let besteStelle = null, besterGewinn = null;
  (stand.ergebnisse || []).forEach((e, stelle) => {
    if (!(e.urteil && e.urteil.nimmt)) return;
    if (besterGewinn === null || (e.urteil.gewinn || 0) > besterGewinn) {
      besterGewinn = e.urteil.gewinn || 0;
      besteStelle = stelle;
    }
  });
  return besteStelle;
}

function brauchtNeustart(e) {
  return ((e || {}).anderungen || (e || {}).aenderungen || [])
    .some((a) => a.klasse === "engine" || a.klasse === "server");
}

async function gruppeSpeichern(stelle, meldung) {
  const kandidat = (letzter_stand.ergebnisse || [])[stelle];
  if (!kandidat || !letzter_stand.pfad) { meldung.textContent = "kein Lauf ohne Config-Pfad"; return; }
  const aenderungen = (kandidat.anderungen || kandidat.aenderungen || [])
    .map((a) => ({ name: a.name, wert: a.wert, klasse: a.klasse }));
  if (!aenderungen.length) { meldung.textContent = "dieser Kandidat ändert nichts"; return; }
  meldung.textContent = "wird geschrieben …";
  try {
    const antwort = await fetch("/api/anwenden", {
      method: "POST", headers: { "content-type": "application/json" },
      body: JSON.stringify({ pfad: letzter_stand.pfad, aenderungen,
                             neu_starten: brauchtNeustart(kandidat) }),
    });
    const ergebnis = await antwort.json();
    if (ergebnis.fehler) { meldung.textContent = "fehlgeschlagen: " + ergebnis.fehler; return; }
    const protokoll = (ergebnis.protokoll || []).map((p) => `${p.name}: ${p.erg}`).join(", ");
    meldung.textContent = `geschrieben in ${ergebnis.pfad} — ${protokoll}` +
      (ergebnis.neustart ? (ergebnis.neustart.ok ? " · neu gestartet" : " · Neustart fehlgeschlagen") : "");
  } catch (fehler) {
    meldung.textContent = "fehlgeschlagen: " + fehler;
  }
}

function urteilsZeile(e) {
  const urteil = e.urteil || {};
  const felder = Object.entries(urteil.felder || {}).map(([name, w]) => {
    if (w.gewinn_prozent === null || w.gewinn_prozent === undefined) {
      return `${name}: kein Wert` + (w.grund ? ` (${w.grund})` : "");
    }
    const zweite = (w.gewinn_best === null || w.gewinn_best === undefined) ? "" : `, beste Runde ${w.gewinn_best} %`;
    return `${name}: Median ${w.gewinn_prozent} %${zweite}`;
  }).join(" · ");
  return `<p class="urteilzeile">Gewinn ${text(urteil.gewinn)} %` +
    `${urteil.gewinn_best === null || urteil.gewinn_best === undefined ? "" : " (beste Runde " + urteil.gewinn_best + " %)"}${felder ? " — " + felder : ""}` +
    `${(urteil.gruende || []).length ? " — " + urteil.gruende.join("; ") : ""}</p>`;
}

function zeiger(stand) {
  const basis = stand.basis || {};
  const kandidaten = (stand.ergebnisse || []).map((e) => `
    <article class="karte kandidat">
      <h3>${e.knopf}</h3>
      ${e.messung && e.messung.fehler ? `<p class="grund">Fehler: ${e.messung.fehler}</p>` : ""}
      ${stufenTabelle(e.messung || {})}
      ${qualitaetsListe(e.messung)}
      ${urteilsZeile(e)}
    </article>`).join("");
  return `${bewertungsBlock(stand)}
    <article class="karte kandidat">
      <h3>Basis (unveränderte Konfiguration)</h3>
      ${stufenTabelle(basis)}
      ${qualitaetsListe(basis)}
      <p class="urteilzeile">Verglichen wird gegen ${text(schwelle_von(stand))} %: Messrauschen der Basis ${text(stand.rauschen_prozent)} %, dazu der eingetragene Ausschlag — was unter dem Rauschen liegt, ist kein Gewinn.</p>
      ${stand.rauschen_warnt ? `<p class="warnung">Warnung: ${text(stand.rauschen_prozent)} % Rauschen der
        Basis — ein kleinerer Gewinn ist in diesem Lauf nicht nachweisbar. Mehr Runden oder ein
        ruhigerer Rechner senken das Rauschen.</p>` : ""}
    </article>
    ${kandidaten || '<p class="leer">Kein Kandidat gemessen.</p>'}
    <div class="ereignisse">${(stand.ereignisse || []).join("\n")}</div>`;
}

function laufZeile(lauf, inhalt) {
  const gewinn = (lauf.gewinn === null || lauf.gewinn === undefined) ? "" : ` · bester Gewinn ${lauf.gewinn} %`;
  return `<summary class="laufkopf">${text(lauf.zeitpunkt)} · ${text(lauf.name)} · ${text(lauf.status)}
      · ${text(lauf.ergebnisse)} Kandidaten${gewinn}
      · ${(lauf.gruppe || []).join(", ") || "ohne feste Änderung"}
      ${lauf.bewertung ? ` · <span class="bewertungskurz">${lauf.bewertung}</span>` : ""}
      <button class="loeschen" data-loeschen="${lauf.lauf_id}"
        title="diesen Lauf von der Ergebnisseite nehmen">X</button></summary>
    <div class="laufkorper" data-korper="${lauf.lauf_id}"${inhalt ? ' data-geladen="1"' : ""}>` +
    `${inhalt || "wird geladen …"}</div>`;
}

function verlaufsListe(laeufe) {
  if (!laeufe.length) return "";
  return `<h2 class="verlauf">Frühere Messläufe</h2>` +
    laeufe.map((lauf) => {
      // Einmal geöffnete Läufe bleiben offen und behalten ihren Inhalt: die Seite zeichnet sich beim
      // Mitlaufen alle 10 Sekunden neu, und ohne dieses Merken fielen sie dabei wieder zu.
      const offen = geoeffnete.has(lauf.lauf_id) ? " open" : "";
      const geladen = korper_inhalt.get(lauf.lauf_id);
      return `<details class="lauf" data-lauf="${lauf.lauf_id}"${offen}>${laufZeile(lauf, geladen)}</details>`;
    }).join("");
}

async function korperNachlesen(knoten) {
  try {
    const voll = await frage("/api/lauf/" + knoten.dataset.korper);
    knoten.innerHTML = (voll && voll.status) ? zeiger(voll) : '<p class="leer">Kein Inhalt.</p>';
    korper_inhalt.set(knoten.dataset.korper, knoten.innerHTML);
  } catch (fehler) {
    knoten.textContent = "konnte den Lauf nicht laden: " + fehler;
  }
}

async function loeschen(kennung, knopf) {
  if (knopf.dataset.sicher !== "1") {              // ein X fragt nach, das zweite löscht
    knopf.dataset.sicher = "1";
    knopf.textContent = "?";
    setTimeout(() => {
      if (knopf.isConnected) { knopf.dataset.sicher = ""; knopf.textContent = "X"; }
    }, 4000);
    return;
  }
  const antwort = await fetch("/api/lauf/loeschen", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ id: kennung })
  });
  if (!antwort.ok) return;
  geoeffnete.delete(kennung);
  korper_inhalt.delete(kennung);
  await neuZeichnen();
}

function kopf(stand) {
  const status = text(stand.status);
  const feld = document.getElementById("status");
  feld.textContent = stand.schritt ? `${status} · ${stand.schritt}` : status;
  feld.classList.toggle("läuft", String(status).includes("läuft"));
  document.getElementById("standzeit").textContent =
    `${text(stand.laufzeit_s)} s · Kandidaten ${text(stand.kandidaten)} · Betriebsart ${stand.modus || "?"}`;
  return `
    <p class="hinweis">Gruppe: ${(stand.gruppe || []).join(", ") || "keine feste Änderung"} ·
      variiert: ${(stand.variiere || []).join(", ") || "kein Wertebereich"}</p>`;
}

let letzter_stand = null;   // die Ergebnisseite speichert davon den gerade gezeigten Lauf
let poller = null;
// Was der Nutzer aufgemacht hat, soll das Neuzeichnen nicht zunehmen: die offenen früheren Läufe und
// ihr schon geladener Inhalt werden über ein Neuzeichnen hinweg behalten (Vorgabe: Neuladen alle
// 10 Sekunden, nicht alle 2).
const geoeffnete = new Set();
const korper_inhalt = new Map();
async function neuZeichnen() {
  let stand;
  try {
    stand = await frage("/api/sweep");
  } catch (fehler) {
    document.getElementById("ergebnis-seite").innerHTML =
      `<p class="grund">Der Helfer antwortet nicht: ${fehler}</p>`;
    return;
  }
  if (!stand || !stand.status) {
    document.getElementById("ergebnis-seite").innerHTML = '<p class="leer">Noch kein Messlauf gelaufen.</p>';
    document.getElementById("status").textContent = "wartet";
    return;
  }
  const laeufe = await frageOptional("/api/laeufe");
  letzter_stand = stand;
  document.getElementById("ergebnis-seite").innerHTML =
    kopf(stand) + zeiger(stand) + verlaufsListe((laeufe || []).filter((lauf) => lauf.lauf_id !== stand.lauf_id));
  pollingAnpassen(stand);
}

function pollingAnpassen(stand) {
  const laufend = String(stand.status).includes("läuft");
  const wuenscht = document.getElementById("auto").checked;
  if (laufend && wuenscht && !poller) {
    poller = setInterval(neuZeichnen, AKTUAL_INTERVALL_S * 1000);
  } else if ((!laufend || !wuenscht) && poller) {
    clearInterval(poller);
    poller = null;
  }
}

document.getElementById("ergebnis-seite").addEventListener("click", (ereignis) => {
  const speicher = ereignis.target.closest ? ereignis.target.closest("[data-speichern]") : null;
  if (speicher) {
    gruppeSpeichern(Number(speicher.dataset.speichern),
                    document.querySelector("[data-meldung]") || speicher);
    return;
  }
  const knopf = ereignis.target.closest("button[data-loeschen]");
  if (knopf) loeschen(knopf.dataset.loeschen, knopf);
});
document.getElementById("ergebnis-seite").addEventListener("toggle", (ereignis) => {
  const knoten = ereignis.target;
  if (knoten.dataset && knoten.dataset.lauf) {           // geöffnet bleibt, bis der Nutzer zumacht
    if (knoten.open) geoeffnete.add(knoten.dataset.lauf);
    else geoeffnete.delete(knoten.dataset.lauf);
  }
  const korper = knoten.querySelector ? knoten.querySelector("[data-korper]") : null;
  if (korper && knoten.open && !korper.dataset.geladen) {
    korper.dataset.geladen = "1";
    korperNachlesen(korper);
  }
}, true);
document.getElementById("neu").addEventListener("click", neuZeichnen);
document.getElementById("auto").addEventListener("change", () => {
  if (poller) { clearInterval(poller); poller = null; }
  neuZeichnen();
});
window.addEventListener("pageshow", neuZeichnen);
frage("/api/anfang").then((anfang) => {
  document.getElementById("fuss-links").textContent = "Helfer: " + (anfang.terminal || "") + " · Strata-Tuner";
}).catch(() => {});
neuZeichnen();
