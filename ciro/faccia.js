// Faccia parlante: ascolta dal microfono (whisper sul Mac), parla con la voce
// Kokoro e muove la bocca seguendo il suono vero. Nessun servizio esterno.
"use strict";

const scena = document.getElementById("scena");
const bocca = document.getElementById("bocca");
const sorriso = document.getElementById("sorriso");
const cranio = document.getElementById("cranio");
const testa = document.getElementById("testa");
const occhioSx = document.getElementById("occhio-sx");
const occhioDx = document.getElementById("occhio-dx");
const pupillaSx = document.getElementById("pupilla-sx");
const pupillaDx = document.getElementById("pupilla-dx");
const sopracciglia = document.getElementById("sopracciglia");
const stato = document.getElementById("stato");
const avvio = document.getElementById("avvio");
const bottoneAvvio = document.getElementById("bottone-avvio");
const chat = document.getElementById("chat");
const chatLista = document.getElementById("chat-lista");
const chatForm = document.getElementById("chat-form");
const chatTesto = document.getElementById("chat-testo");
const apriChat = document.getElementById("apri-chat");
const chiudiChat = document.getElementById("chiudi-chat");
const interruttore = document.getElementById("interruttore");
const interruttoreTesto = document.getElementById("interruttore-testo");

// ------------------------------------------------ una sola pagina di Ciro
// Due schede aperte ascoltano lo stesso microfono e parlano tutte e due: si
// sente Ciro con due voci. La prima scheda tiene la sessione, la seconda
// resta bloccata (con ?forza=1 si apre lo stesso, per provarlo apposta).
const CHIAVE_PAGINA = "ciro-pagina-attiva";
const MIO_ID = Math.random().toString(36).slice(2);
let paginaAttiva = false;
let blocco = null;
let battito = null;

function mostraBlocco() {
  if (blocco) return;
  blocco = document.createElement("div");
  blocco.style.cssText = "position:fixed;inset:0;z-index:9999;display:flex;flex-direction:column;" +
    "align-items:center;justify-content:center;gap:14px;text-align:center;padding:32px;" +
    "background:#111318;color:#f2f4f8;font:16px/1.5 -apple-system,BlinkMacSystemFont,sans-serif";
  blocco.innerHTML = "<div style=\"font-size:22px\">Ciro è già aperto in un'altra scheda</div>" +
    "<div style=\"max-width:460px;opacity:.75\">Questa scheda resta zitta e non ascolta, " +
    "così non senti due voci. Chiudi l'altra scheda e questa si accende da sola.</div>" +
    "<div style=\"max-width:460px;opacity:.45;font-size:13px\">Per avere due Ciro apposta: " +
    "aggiungi <b>?forza=1</b> all'indirizzo.</div>";
  document.body.appendChild(blocco);
}

function togliBlocco() {
  if (!blocco) return;
  blocco.remove();
  blocco = null;
}

// Web Locks: il blocco si libera da solo quando la pagina che lo tiene si chiude
function chiediBlocco() {
  if (!navigator.locks) return Promise.resolve(prendiABattito());
  return new Promise((risolvi) => {
    navigator.locks.request("ciro-pagina", { mode: "exclusive", ifAvailable: true }, (preso) => {
      risolvi(Boolean(preso));
      if (preso) return new Promise(() => {}); // tenuto finché la pagina vive
      return null;
    }).catch(() => risolvi(prendiABattito()));
  });
}

// ripiego per i browser senza Web Locks: un battito in localStorage
function prendiABattito() {
  try {
    const ora = Date.now();
    const attuale = JSON.parse(localStorage.getItem(CHIAVE_PAGINA) || "null");
    if (attuale && attuale.id !== MIO_ID && ora - attuale.quando < 6000) return false;
    localStorage.setItem(CHIAVE_PAGINA, JSON.stringify({ id: MIO_ID, quando: ora }));
    clearInterval(battito);
    battito = setInterval(() => {
      try { localStorage.setItem(CHIAVE_PAGINA, JSON.stringify({ id: MIO_ID, quando: Date.now() })); }
      catch (errore) { /* pazienza */ }
    }, 2000);
    window.addEventListener("pagehide", () => {
      try {
        const attuale2 = JSON.parse(localStorage.getItem(CHIAVE_PAGINA) || "null");
        if (attuale2 && attuale2.id === MIO_ID) localStorage.removeItem(CHIAVE_PAGINA);
      } catch (errore) { /* pazienza */ }
      clearInterval(battito);
    });
    return true;
  } catch (errore) {
    return true; // localStorage negato: meglio accesa che bloccata per sbaglio
  }
}

async function prendiSessione() {
  if (new URLSearchParams(location.search).get("forza") === "1") return true;
  return chiediBlocco();
}

prendiSessione().then((libera) => {
  paginaAttiva = libera;
  if (libera) return;
  mostraBlocco();
  evento("pagina-doppia", "bloccata");
  // quando l'altra scheda si chiude questa riparte da sola
  const attesa = setInterval(async () => {
    if (await chiediBlocco()) {
      clearInterval(attesa);
      paginaAttiva = true;
      togliBlocco();
      evento("pagina-doppia", "sbloccata");
    }
  }, 3000);
});

// ---------------------------------------------------------------- animazione
let fase = "pronto";        // pronto | ascolto | penso | parlo
let livelloVoce = 0;        // 0..1 ampiezza della voce in uscita
let livelloMicrofono = 0;   // 0..1 ampiezza di chi parla
let apertura = 0;           // apertura bocca morbida
let blink = 1;              // 1 occhi aperti, 0 chiusi
let prossimoBlink = performance.now() + 2200;
let sguardo = { x: 0, y: 0 };
let sguardoBersaglio = { x: 0, y: 0 };

// ---------------------------------------------------------- accesa / dorme
let sveglia = false;                     // false: dorme
let ultimaAttivita = performance.now();
let richiami = 0;                        // promemoria fatti da quando si e' svegliato
const ATTESA_RICHIAMO = 5 * 60 * 1000;   // cinque minuti senza essere usata
const FRASI_RICHIAMO = [
  "Sono qui, mi hai lasciato acceso.",
  "Ehi, ci sei? Sono ancora sveglio.",
  "Ti ricordo che sono acceso: se non ti servo, spegnimi.",
];
// «Ehi Ciro»: di base Ciro risponde solo se lo chiami per nome; dopo che ha
// parlato (o dopo il suo nome) la conversazione resta aperta 15 secondi.
// Il pulsante «Ascolto» passa a «sempre in ascolto», come prima.
const FINESTRA_CONVERSAZIONE = 15000;
// dopo una domanda di Ciro («Come rispondo?», «Confermi?») serve tempo per pensare
const FINESTRA_DOMANDA = 60000;
let ultimaFraseDetta = "";
let modoAscolto = "nome";   // "nome" | "sempre"
try { if (localStorage.getItem("ciro-ascolto") === "sempre") modoAscolto = "sempre"; } catch (errore) { /* resta "nome" */ }
let finestraFino = 0;
let rispostaSenzaNome = false;   // l'ultima frase al cervello e' arrivata senza «Ciro»
function serveNome() {
  return modoAscolto === "nome" && !calibrando && performance.now() > finestraFino;
}
function apriFinestra(durata = FINESTRA_CONVERSAZIONE) {
  finestraFino = Math.max(finestraFino, performance.now() + durata);
  aggiornaStatoAscolto();
}
function aggiornaStatoAscolto() {
  if (sveglia && !senzaMicrofono && fase === "ascolto") stato.textContent = T(serveNome() ? "Di' «Ciro»" : "Ti ascolto");
}
setInterval(aggiornaStatoAscolto, 1000);
let inclinazione = 0;
let inclinazioneBersaglio = 0;
let spostamentoX = 0;
let spostamentoXBersaglio = 0;
let prossimoMovimento = 0;
scena.classList.add("dorme"); // si parte spenta, sotto la scheda "Inizia"

function disegnaBocca(ap, larghezza) {
  const cx = 210, cy = 208, hw = 30 * larghezza;
  const altezza = 2 + ap * 22;
  const sotto = cy + altezza * 1.45;
  const sopra = cy - altezza * 0.5;
  bocca.setAttribute(
    "d",
    `M ${cx - hw} ${cy} Q ${cx} ${sotto} ${cx + hw} ${cy} Q ${cx} ${sopra} ${cx - hw} ${cy} Z`
  );
  // la linea del sorriso si vede solo a bocca chiusa
  sorriso.style.opacity = Math.max(0, 1 - ap * 7).toFixed(2);
}

function impostaFase(nuova) {
  if (!sveglia) {
    scena.classList.remove("ascolta", "parla");
    stato.textContent = T("Dormo…");
    return;
  }
  if (fase === nuova) return;
  fase = nuova;
  scena.classList.toggle("ascolta", nuova === "ascolto");
  scena.classList.toggle("parla", nuova === "parlo");
  sopracciglia.classList.toggle("su", nuova === "ascolto" || nuova === "penso");
  if (senzaMicrofono && (nuova === "ascolto" || nuova === "pronto")) {
    scena.classList.remove("ascolta"); // non sente: non deve sembrare in ascolto
    stato.textContent = T("Senza microfono");
    return;
  }
  stato.textContent = T(nuova === "ascolto" && serveNome() ? "Di' «Ciro»" : {
    pronto: "Pronto",
    ascolto: "Ti ascolto",
    penso: "Un attimo",
    parlo: "Parlo io",
  }[nuova]);
}

function anima(adesso) {
  // respiro: quando dorme e' piu' lento e piu' profondo
  const respiro = 1 + Math.sin(adesso / (sveglia ? 2200 : 4600)) * (sveglia ? 0.006 : 0.009);
  const oscillazione = Math.sin(adesso / (sveglia ? 3400 : 5200)) * (sveglia ? 1.6 : 2.4);

  // testa: piccoli movimenti per attirare l'attenzione, o appoggiata quando dorme
  if (!sveglia) {
    inclinazioneBersaglio = -5;
    spostamentoXBersaglio = 0;
  } else if (adesso > prossimoMovimento) {
    inclinazioneBersaglio = (Math.random() * 2 - 1) * 2.6;
    spostamentoXBersaglio = (Math.random() * 2 - 1) * 3.5;
    prossimoMovimento = adesso + 2600 + Math.random() * 4200;
  }
  const morbidezza = sveglia ? 0.035 : 0.02;
  inclinazione += (inclinazioneBersaglio - inclinazione) * morbidezza;
  spostamentoX += (spostamentoXBersaglio - spostamentoX) * morbidezza;

  // bocca: segue la voce, oppure il microfono, oppure resta chiusa
  let bersaglio = 0;
  if (!sveglia) bersaglio = 0;
  else if (fase === "parlo") bersaglio = Math.min(1, livelloVoce * 1.25);
  // mentre ascolta la bocca resta ferma: si muove solo quando parla Ciro
  else if (fase === "penso") bersaglio = 0.12 + Math.sin(adesso / 260) * 0.05;

  // attacco rapido, rilascio morbido: si vede la bocca muoversi sulle sillabe
  const velocita = bersaglio > apertura ? 0.55 : 0.28;
  apertura += (bersaglio - apertura) * velocita;

  const larghezza = fase === "pronto" || !sveglia ? 1 : 1 + apertura * 0.12;
  disegnaBocca(apertura, larghezza);

  // occhi: sguardo che insegue il mouse, ammicco ogni tanto
  sguardo.x += (sguardoBersaglio.x - sguardo.x) * 0.12;
  sguardo.y += (sguardoBersaglio.y - sguardo.y) * 0.12;
  const s = `translate(${sguardo.x}px, ${sguardo.y}px)`;
  pupillaSx.style.transform = s;
  pupillaDx.style.transform = s;

  if (sveglia && adesso > prossimoBlink && fase !== "parlo") {
    blink = 0;
    if (adesso > prossimoBlink + 110) {
      blink = 1;
      prossimoBlink = adesso + 2400 + Math.random() * 3800;
    }
  }
  const aperturaOcchi = sveglia
    ? Math.max(0.05, blink) * (fase === "ascolto" ? 1.06 : 1)
    : 0.05;
  occhioSx.style.transform = `scale(1, ${aperturaOcchi})`;
  occhioDx.style.transform = `scale(1, ${aperturaOcchi})`;

  const abbassamento = sveglia ? 0 : 5;
  testa.setAttribute(
    "transform",
    `translate(${spostamentoX.toFixed(2)} ${(oscillazione + abbassamento).toFixed(2)}) ` +
      `rotate(${inclinazione.toFixed(2)} 210 250) scale(${respiro.toFixed(4)})`
  );
  requestAnimationFrame(anima);
}

requestAnimationFrame(anima);

// ------------------------------------------------------------- audio in uscita
const ctxUscita = new (window.AudioContext || window.webkitAudioContext)();
const analizzatore = ctxUscita.createAnalyser();
analizzatore.fftSize = 1024;
analizzatore.smoothingTimeConstant = 0.55;
analizzatore.connect(ctxUscita.destination);
let campioniUscita = new Uint8Array(analizzatore.fftSize);
let sorgente = null;

function leggiUscita() {
  if (fase !== "parlo") {
    livelloVoce *= 0.9;
    return;
  }
  analizzatore.getByteTimeDomainData(campioniUscita);
  let somma = 0;
  for (let i = 0; i < campioniUscita.length; i++) {
    const v = (campioniUscita[i] - 128) / 128;
    somma += v * v;
  }
  const rms = Math.sqrt(somma / campioniUscita.length);
  livelloVoce += (Math.min(1, rms * 4.2) - livelloVoce) * 0.5;
}

const orologioUscita = setInterval(leggiUscita, 33);

// --------------------------------------------- registro degli eventi (bug)
// Tutto finisce in ~/.config/faccia/conversazioni.log insieme a quello che
// Ciro sente e dice: con l'ora del problema si ricostruisce cosa e' successo.
function evento(tipo, dettaglio) {
  try {
    fetch("/api/evento", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tipo, dettaglio: String(dettaglio || "") }),
      keepalive: true,
    }).catch(() => {});
  } catch (errore) { /* il registro non deve mai fermare Ciro */ }
}

// ------------------------------------------------------------- coda della voce
const coda = [];
let inCorso = false;

// Accanto al personaggio: gli ultimi messaggi tra te e Ciro (issue #107), il piu' nuovo in
// basso. Degli annunci resta solo l'ultimo, finche' non arriva altro: sono gia' nei box.
const riquadroDialogo = document.getElementById("sottotitoli");
const DIALOGO_MASSIMO = 30;     // il riquadro scorre (issue #109)
const RISPOSTA_BREVE = 4;       // parole, come in server.py
let dialogo = [];               // { chi: "io" | "lui", testo, provvisorio }
let dialogoRipreso = false;

function scriviDialogo(chi, testo, provvisorio) {
  const pulito = (testo || "").trim();
  // a una risposta breve («cinque, sì») serve sopra la domanda: quell'annuncio resta
  const breve = chi === "io" && pulito.split(/\s+/).length <= RISPOSTA_BREVE;
  dialogo = dialogo.filter((m) => !m.provvisorio || (breve && m.testo !== "…"))
    .map((m) => ({ ...m, provvisorio: false }));
  const ultimo = dialogo[dialogo.length - 1];
  if (pulito && !(ultimo && ultimo.chi === chi && ultimo.testo === pulito)) {
    dialogo.push({ chi, testo: pulito, provvisorio: Boolean(provvisorio) });
  }
  dialogo = dialogo.slice(-DIALOGO_MASSIMO);
  disegnaDialogo();
}

// dopo un ricaricamento i messaggi precedenti arrivano dal server, una volta sola
function riprendiDialogo(righe) {
  if (dialogoRipreso || !Array.isArray(righe)) return;
  dialogoRipreso = true;
  if (dialogo.length || !righe.length) return;
  dialogo = righe.slice(-DIALOGO_MASSIMO);
  disegnaDialogo();
}

function disegnaDialogo() {
  riquadroDialogo.innerHTML = "";
  for (const { chi, testo } of dialogo) {
    const riga = document.createElement("p");
    riga.className = chi;
    riga.title = testo;
    const nome = document.createElement("b");
    nome.textContent = chi === "io" ? T("Tu") : "Ciro";
    const frase = document.createElement("span");
    frase.textContent = testo;
    riga.append(nome, frase);
    riquadroDialogo.appendChild(riga);
  }
  // in fondo c'e' il piu' nuovo; se da solo non entra, si parte dal suo inizio
  const ultima = riquadroDialogo.lastElementChild;
  if (ultima) riquadroDialogo.scrollTop = ultima.offsetHeight > riquadroDialogo.clientHeight
    ? ultima.offsetTop - 18 : riquadroDialogo.scrollHeight;   // 18 px: la sfumatura in alto
}
window.addEventListener("resize", disegnaDialogo);

// Divide in frasi: la prima parte subito, le altre si preparano mentre parla.
// I pezzi molto corti si uniscono al seguente (la voce resta naturale).
function dividiFrasi(testo) {
  if (testo.length <= 160) return [testo]; // le risposte brevi restano intere: suonano meglio
  const pezzi = testo.split(/(?<=[.!?…])\s+/).map((p) => p.trim()).filter(Boolean);
  const frasi = [];
  for (const pezzo of pezzi) {
    if (frasi.length > 1 && frasi[frasi.length - 1].length < 25) frasi[frasi.length - 1] += " " + pezzo;
    else frasi.push(pezzo);
  }
  return frasi.length ? frasi : [testo];
}

function caricaVoce(testo) {
  const promessa = fetch("/api/parla", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ testo }),
  }).then((risposta) => {
    if (!risposta.ok) throw new Error("voce non disponibile");
    return risposta.arrayBuffer();
  }).then((byte) => ctxUscita.decodeAudioData(byte));
  promessa.catch(() => {}); // se viene scartata (interruzione) non e' un errore
  return promessa;
}

// avviso: il messaggio del server che questa frase dice ({numero, id, passa}); il server lo conta
// come detto solo quando la voce comincia davvero (#121, #132)
function di(testo, avviso) {
  if (!paginaAttiva) return; // seconda scheda: zitta, la voce la fa l'altra
  const pulito = (testo || "").trim();
  if (!pulito || !sveglia || muto) return; // spento o zitto: resta solo nella chat
  const dato = avviso && typeof avviso === "object" ? avviso : null;
  dividiFrasi(pulito).forEach((frase, i) => coda.push({ testo: frase, audio: null, avviso: dato, primo: i === 0 }));
  if (!inCorso) prossimo();
}

function segnaSentita({ numero, id }) {
  fetch("/api/sentita", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ numero, id }) }).catch(() => { /* server non raggiungibile: Ciro chiedera' quale */ });
}

// Gli avvisi non ancora cominciati tornano al server, che li ridà quando si puo' parlare (#132)
function rimettiAvvisi(voci) {
  const id = voci.filter((v) => v.primo && v.avviso && v.avviso.id).map((v) => v.avviso.id);
  if (!id.length) return;
  fetch("/api/rimetti", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id }) }).catch(() => { /* restano nel pannello */ });
}
const deveTacere = (voce) => silenzio && voce.avviso && !voce.avviso.passa;

async function prossimo() {
  if (!coda.length) {
    inCorso = false;
    // ha appena parlato: puoi rispondere senza «Ciro» (un minuto se ha fatto una domanda)
    // ma se rispondeva a una frase detta senza «Ciro», solo la finestra corta:
    // un rumore preso per risposta non deve tenere aperto l'ascolto (issue #61)
    const domanda = /\?\s*$/.test(ultimaFraseDetta) && !rispostaSenzaNome;
    if (sveglia) apriFinestra(domanda ? FINESTRA_DOMANDA : FINESTRA_CONVERSAZIONE);
    if (fase === "parlo") impostaFase(micAttivo ? "ascolto" : "pronto");
    return;
  }
  inCorso = true;
  const voce = coda.shift();
  ultimaFraseDetta = voce.testo || "";
  if (!voce.audio) voce.audio = caricaVoce(voce.testo);
  if (coda.length && !coda[0].audio) coda[0].audio = caricaVoce(coda[0].testo); // la prossima, intanto
  try {
    const audio = await voce.audio;
    if (!sveglia || deveTacere(voce)) { // spento, o «3 spiega», mentre la voce si preparava
      rimettiAvvisi([voce]);
    } else {
      if (voce.primo && voce.avviso) segnaSentita(voce.avviso);
      await riproduci(audio);
    }
  } catch (errore) {
    console.warn(errore);
    evento("errore-voce", errore && errore.message);
    stato.textContent = T("Voce non disponibile");
    if (voce.primo && voce.avviso) { // non e' cominciato: niente meta' avviso, torna al server una volta (#138)
      for (let i = coda.length - 1; i >= 0; i--) if (coda[i].avviso === voce.avviso) coda.splice(i, 1);
      setTimeout(() => rimettiAvvisi([voce]), 20000); // non subito: se la voce e' giu' non gira a vuoto
    }
  }
  prossimo();
}

function riproduci(audio) {
  return new Promise((risolvi) => {
    impostaFase("parlo");
    sospeso = true; // mentre parla il microfono ascolta solo per le interruzioni
    inizioVoceCiro = performance.now();
    eco = ecoCalibrata || 0;
    fotogrammiSopra = 0;
    misuraSospeso = { massimo: 0, soglia: 0, sopra: 0 };
    sorgente = ctxUscita.createBufferSource();
    sorgente.buffer = audio;
    sorgente.connect(analizzatore);
    sorgente.onended = () => {
      if (misuraSospeso.massimo > 0) {
        evento("mic-mentre-parla", `max ${misuraSospeso.massimo.toFixed(4)} soglia ${misuraSospeso.soglia.toFixed(4)} ` +
          `fotogrammi sopra ${misuraSospeso.sopra} eco ${eco.toFixed(3)} rumore ${rumore.toFixed(4)}`);
      }
      sorgente = null;
      sospeso = false;
      livelloVoce = 0;
      risolvi();
    };
    sorgente.start();
  });
}

// ------------------------------------------------------ fischi e richiami
let avvisiOgni = 0;   // minuti tra gli annunci delle domande non urgenti; 0 = subito
let silenzio = false; // mentre spiega una domanda: nessun altro avviso a voce (#117)
let muto = false; // voce spenta dal Mac (~/.config/faccia/muto)

function fischia() {
  if (!sveglia || muto) return;
  const adesso = ctxUscita.currentTime;
  const oscillatore = ctxUscita.createOscillator();
  const volume = ctxUscita.createGain();
  oscillatore.type = "sine";
  oscillatore.frequency.setValueAtTime(1150, adesso);
  oscillatore.frequency.exponentialRampToValueAtTime(1680, adesso + 0.14);
  oscillatore.frequency.exponentialRampToValueAtTime(1380, adesso + 0.3);
  volume.gain.setValueAtTime(0.0001, adesso);
  volume.gain.linearRampToValueAtTime(0.07, adesso + 0.05);
  volume.gain.exponentialRampToValueAtTime(0.0001, adesso + 0.36);
  oscillatore.connect(volume).connect(ctxUscita.destination);
  oscillatore.start(adesso);
  oscillatore.stop(adesso + 0.38);
  // piccolo scatto della testa, così si nota anche senza audio
  inclinazioneBersaglio = (Math.random() * 2 - 1) * 5;
  spostamentoXBersaglio = (Math.random() * 2 - 1) * 4;
}

function segnalaAttivita() {
  ultimaAttivita = performance.now();
  richiami = 0;
}

function controllaInattivita() {
  if (!sveglia || silenzio || avvisiOgni) return;   // avvisi raggruppati (#118): nessun richiamo in mezzo
  if (performance.now() - ultimaAttivita < ATTESA_RICHIAMO) return;
  ultimaAttivita = performance.now();
  if (richiami % 2 === 0) {
    fischia(); // primo richiamo: fischio breve
  } else {
    const frase = FRASI_RICHIAMO[Math.floor(richiami / 2) % FRASI_RICHIAMO.length];
    di(T(frase)); // poi anche a voce, se continua a non essere usata
  }
  richiami++;
}

setInterval(controllaInattivita, 3000);

// ------------------------------------------------------ accesa / dorme
function accendi(saluta) {
  if (sveglia) return;
  if (!paginaAttiva) return; // seconda scheda: non ascolta e non parla
  sveglia = true;
  evento("acceso", saluta === false ? "senza saluto" : "");
  interruttore.classList.add("acceso");
  interruttore.setAttribute("aria-pressed", "true");
  interruttoreTesto.textContent = T("Acceso");
  scena.classList.remove("dorme");
  segnalaAttivita();
  impostaFase("ascolto");
  ctxUscita.resume().catch(() => {});
  accendiMicrofono();
  if (saluta !== false) di(T("Eccomi, sono sveglio."));
}

function spegni() {
  if (!sveglia) return;
  sveglia = false;
  evento("spento", "");
  interruttore.classList.remove("acceso");
  interruttore.setAttribute("aria-pressed", "false");
  interruttoreTesto.textContent = T("Spento");
  scena.classList.add("dorme");
  rimettiAvvisi(coda);
  coda.length = 0; // niente frasi in sospeso mentre dorme
  if (sorgente) {
    try { sorgente.stop(); } catch (errore) { /* gia' finita */ }
  }
  spegniMicrofono();
  sospeso = false;
  attesaInvio = false;
  parlando = false;
  fase = "pronto";
  stato.textContent = T("Dormo…");
}

interruttore.addEventListener("click", () => {
  if (sveglia) spegni();
  else accendi();
});

// ----------------------------------------------------------------- microfono
const FREQUENZA = 16000;
let micAttivo = false;
let ctxRec = null;
let flusso = null;
let nodoRec = null;
let sospeso = false;      // true mentre la faccia parla
let bufferIngresso = [];  // pezzi Float32 del discorso in corso
let parlando = false;
let ultimoSuono = 0;
let inizioDiscorso = 0;
let rumore = 0.004;
let rumoreAppreso = 0;    // livello dei falsi allarmi: riscende piano (~3 minuti)
let sogliaCalibrata = null; // dalla calibrazione guidata («Ciro, calibrati»)
let calibrando = false;     // durante la calibrazione: niente ricariche e niente soglie apprese
let fineFrase = 900;        // ms di silenzio per dire che hai finito (profilo voce)
let ecoCalibrata = 0;       // eco della voce di Ciro nel microfono (profilo voce)
let pauseDiscorso = [];     // pause dentro la frase in corso, in ms (per il profilo voce)
let misurando = null;       // campioni del silenzio mentre la calibrazione lo misura
let attesaInvio = false;
let filaForte = 0;        // fotogrammi di fila sopra la soglia (128 ms l'uno)
let voceVera = false;     // nel discorso c'e' un suono continuo, non solo clic
const PRE_ROLL = [];      // 350 ms prima che si capisca che stai parlando

// Dal #111 il microfono si sceglie di nuovo ogni volta che se ne collega o scollega uno:
// via le AirPods, Ciro passa a quello che c'e'; se non ce n'e' nessuno, lo dice.
let micVoluto = false;      // acceso da te: resta vero anche se in questo momento non c'e'
let senzaMicrofono = false;
let micInUso = "";          // deviceId del microfono aperto
let giroMicrofono = Promise.resolve();
let riprovaMicrofono = null;

function accendiMicrofono() {
  micVoluto = true;
  return sistemaMicrofono();
}

// un giro alla volta: quando si collegano le cuffie gli avvisi arrivano a raffica
function sistemaMicrofono() {
  clearTimeout(riprovaMicrofono);
  giroMicrofono = giroMicrofono.then(microfonoGiusto).catch((errore) => {
    evento("errore-microfono", errore && (errore.name + " " + errore.message));
    chiudiMicrofono();
    segnalaSenzaMicrofono(true);
    if (!sveglia) return;
    stato.textContent = T("Microfono non disponibile");
    // senza il permesso e' inutile insistere; una cuffia appena collegata invece ci mette un po'
    if (errore && errore.name === "NotAllowedError") return;
    riprovaMicrofono = setTimeout(sistemaMicrofono, 3000);
  });
  return giroMicrofono;
}

async function microfonoGiusto() {
  if (!micVoluto || !paginaAttiva) return; // seconda scheda: il microfono resta spento
  let ingressi = await navigator.mediaDevices.enumerateDevices();
  if (!ingressi.some((d) => d.kind === "audioinput" && d.label)) {
    // prima del permesso i microfoni non hanno nome: lo chiedo, poi rileggo l'elenco
    if (!ingressi.some((d) => d.kind === "audioinput")) ingressi = [];
    else {
      const prova = await navigator.mediaDevices.getUserMedia({ audio: true });
      ingressi = await navigator.mediaDevices.enumerateDevices();
      prova.getTracks().forEach((traccia) => traccia.stop());
    }
  }
  const scelto = scegliMicrofono(ingressi);
  if (!micVoluto) return;
  if (!scelto) {
    chiudiMicrofono();
    segnalaSenzaMicrofono(true);
    return;
  }
  const vivo = flusso && flusso.getAudioTracks().some((traccia) => traccia.readyState === "live");
  if (micAttivo && vivo && micInUso === scelto.deviceId) return;
  chiudiMicrofono();
  await apriMicrofono(scelto);
  segnalaSenzaMicrofono(false);
}

function segnalaSenzaMicrofono(manca) {
  if (manca && !senzaMicrofono) evento("microfono", "nessuno");
  senzaMicrofono = manca;
  chatTesto.dataset.tPlaceholder = manca ? "Nessun microfono: scrivi qui a Ciro" : "Scrivi a Ciro e premi Invio";
  chatTesto.placeholder = T(chatTesto.dataset.tPlaceholder);
  if (sveglia && (fase === "ascolto" || fase === "pronto")) {
    fase = ""; // riscrive lo stato anche se la fase non cambia
    impostaFase(micAttivo ? "ascolto" : "pronto");
  }
}

if (navigator.mediaDevices) {
  let attesaCambio = null;
  navigator.mediaDevices.addEventListener("devicechange", () => {
    clearTimeout(attesaCambio);
    attesaCambio = setTimeout(sistemaMicrofono, 700);
  });
}

async function apriMicrofono(scelto) {
  const nuovo = await navigator.mediaDevices.getUserMedia({
    audio: { deviceId: { exact: scelto.deviceId },
             echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  });
  if (!micVoluto) { // spento mentre si apriva
    nuovo.getTracks().forEach((traccia) => traccia.stop());
    return;
  }
  flusso = nuovo;
  micInUso = scelto.deviceId;
  flusso.getAudioTracks().forEach((traccia) => traccia.addEventListener("ended", sistemaMicrofono));
  rumore = 0.004; // il rumore di fondo si impara da capo: e' un altro microfono
  rumoreAppreso = 0;
  evento("microfono", scelto.label);
  if (eBluetooth(scelto)) evento("microfono-bluetooth", "solo cuffia Bluetooth: audio da telefonata (#191)");
  ctxRec = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: FREQUENZA });
  await ctxRec.resume();
  const sorgenteMic = ctxRec.createMediaStreamSource(flusso);
  nodoRec = ctxRec.createScriptProcessor(2048, 1, 1);
  nodoRec.onaudioprocess = (evento) => {
    const dati = evento.inputBuffer.getChannelData(0);
    esaminaMicrofono(dati);
  };
  sorgenteMic.connect(nodoRec);
  nodoRec.connect(ctxRec.destination); // serve al browser per far girare il nodo
  micAttivo = true;
  if (fase !== "parlo" && fase !== "penso") impostaFase("ascolto");
}

// la soglia per sentirti quando Ciro tace: calibrata, alzata dal rumore di fondo
function sogliaAscolto() {
  return Math.max(sogliaCalibrata || 0.011, rumore * 3, rumoreAppreso * 3);
}

function esaminaMicrofono(dati) {
  let somma = 0;
  for (let i = 0; i < dati.length; i++) somma += dati[i] * dati[i];
  const rms = Math.sqrt(somma / dati.length);
  const adesso = performance.now();

  if (sospeso) {
    // Ciro sta parlando: il microfono resta acceso per sentire se lo interrompi.
    // La sua voce rientra un po' dagli altoparlanti (eco): la soglia sale con
    // il volume di Ciro e con l'eco misurata all'inizio di ogni sua frase.
    PRE_ROLL.push(new Float32Array(dati));
    if (PRE_ROLL.length > 12) PRE_ROLL.shift();
    livelloMicrofono *= 0.85;
    const daQuando = adesso - inizioVoceCiro;
    if (daQuando < 600) {
      if (livelloVoce > 0.05) eco = Math.max(eco, rms / livelloVoce);
      return;
    }
    const limite = sogliaInterruzione(sogliaAscolto(), eco, livelloVoce); // #161, microfono.js
    // diagnosi: quanto forte arriva il microfono mentre Ciro parla
    if (rms > misuraSospeso.massimo) {
      misuraSospeso.massimo = rms;
      misuraSospeso.soglia = limite;
    }
    misuraSospeso.sopra = Math.max(misuraSospeso.sopra, rms > limite ? fotogrammiSopra + 1 : 0);
    fotogrammiSopra = rms > limite ? fotogrammiSopra + 1 : 0;
    if (fotogrammiSopra >= 3) interrompiCiro(adesso); // circa 0,4 s di voce tua
    return;
  }
  if (attesaInvio) {
    livelloMicrofono *= 0.85;
    return;
  }

  livelloMicrofono += (Math.min(1, rms * 6) - livelloMicrofono) * 0.35;
  rumoreAppreso *= 0.9995; // circa 8 fotogrammi al secondo
  if (misurando) { // calibrazione: misuro il silenzio, non ascolto frasi
    misurando.push(rms);
    return;
  }
  const soglia = sogliaAscolto();

  if (!parlando && rms < soglia) {
    rumore = rumore * 0.98 + rms * 0.02; // impara il rumore di fondo
  }

  if (!parlando && rms > soglia) {
    parlando = true;
    inizioDiscorso = adesso;
    bufferIngresso = PRE_ROLL.slice();
    ultimoSuono = adesso;
    filaForte = 0;
    voceVera = false;
    pauseDiscorso = [];
    segnalaAttivita();
  }

  if (parlando) {
    bufferIngresso.push(new Float32Array(dati));
    // la voce dura almeno 2 fotogrammi di fila (~0,25 s); un clic della
    // tastiera no: i clic non tengono aperto l'ascolto
    filaForte = rms > soglia ? filaForte + 1 : 0;
    if (filaForte >= 2) {
      const pausa = adesso - ultimoSuono - 128; // un fotogramma e' ancora voce
      if (voceVera && pausa > 120) pauseDiscorso.push(Math.round(pausa));
      ultimoSuono = adesso;
      voceVera = true;
    }
    const troppoLungo = adesso - inizioDiscorso > 30000;
    if (adesso - ultimoSuono > fineFrase || troppoLungo) {
      parlando = false;
      const pezzi = bufferIngresso;
      bufferIngresso = [];
      PRE_ROLL.length = 0;
      if (!voceVera) {
        evento("rumore-ignorato", "solo clic o colpi brevi");
        return;
      }
      attesaInvio = true;
      inviaDiscorso(pezzi, pauseDiscorso.slice(), inizioDiscorso).finally(() => {
        attesaInvio = false;
      });
    }
  } else {
    PRE_ROLL.push(new Float32Array(dati));
    if (PRE_ROLL.length > 12) PRE_ROLL.shift();
  }
}

// Lo interrompi: smette subito di parlare, butta le frasi in coda e ascolta.
let eco = 0;
let fotogrammiSopra = 0;
let misuraSospeso = { massimo: 0, soglia: 0, sopra: 0 };
let interrottoAlle = 0;   // la prossima frase arriva subito dopo un'interruzione
let inizioVoceCiro = 0;

function interrompiCiro(adesso) {
  evento("interruzione", "eco " + eco.toFixed(3) + ", frasi scartate " + coda.length);
  interrottoAlle = adesso;
  apriFinestra();   // chi interrompe sta gia' parlando con Ciro
  fotogrammiSopra = 0;
  const avvisi = coda.splice(0);
  setTimeout(() => rimettiAvvisi(avvisi), 20000); // non si perdono, ma nemmeno ti parlano sopra (#132)
  if (sorgente) {
    try { sorgente.stop(); } catch (errore) { /* gia' finita */ }
  }
  sospeso = false;
  livelloVoce = 0;
  impostaFase("ascolto");
  parlando = true;               // il tuo discorso e' gia' cominciato
  inizioDiscorso = adesso;
  ultimoSuono = adesso;
  bufferIngresso = PRE_ROLL.slice();
  segnalaAttivita();
}

function codificaWav(pezzi, frequenza) {
  let totale = 0;
  for (const p of pezzi) totale += p.length;
  const dati = new Float32Array(totale);
  let posizione = 0;
  for (const p of pezzi) {
    dati.set(p, posizione);
    posizione += p.length;
  }
  const buffer = new ArrayBuffer(44 + totale * 2);
  const vista = new DataView(buffer);
  const scrivi = (offset, testo) => {
    for (let i = 0; i < testo.length; i++) vista.setUint8(offset + i, testo.charCodeAt(i));
  };
  scrivi(0, "RIFF");
  vista.setUint32(4, 36 + totale * 2, true);
  scrivi(8, "WAVE");
  scrivi(12, "fmt ");
  vista.setUint32(16, 16, true);
  vista.setUint16(20, 1, true);
  vista.setUint16(22, 1, true);
  vista.setUint32(24, frequenza, true);
  vista.setUint32(28, frequenza * 2, true);
  vista.setUint16(32, 2, true);
  vista.setUint16(34, 16, true);
  scrivi(36, "data");
  vista.setUint32(40, totale * 2, true);
  let offset = 44;
  for (let i = 0; i < totale; i++, offset += 2) {
    const v = Math.max(-1, Math.min(1, dati[i]));
    vista.setInt16(offset, v < 0 ? v * 0x8000 : v * 0x7fff, true);
  }
  return buffer;
}

async function inviaDiscorso(pezzi, pause, iniziato) {
  if (!pezzi.length || !ctxRec) return;
  const campioni = pezzi.reduce((totale, p) => totale + p.length, 0);
  if (campioni < ctxRec.sampleRate * 0.6) { // meno di 0,6 s: un rumore, non una frase
    evento("rumore-ignorato", (campioni / ctxRec.sampleRate).toFixed(2) + " s");
    return;
  }
  const wav = codificaWav(pezzi, ctxRec.sampleRate);
  impostaFase("penso");
  try {
    // aspetta il nome: il server usa il modello grande, che sbaglia meno «Ciro»
    const risposta = await fetch(serveNome() ? "/api/ascolta?nome=1" : "/api/ascolta", {
      method: "POST",
      headers: { "Content-Type": "audio/wav" },
      body: wav,
    });
    if (!risposta.ok) throw new Error("trascrizione fallita");
    const dato = await risposta.json();
    let testo = dato.testo;
    let somma = 0;
    for (const pezzo of pezzi) for (let i = 0; i < pezzo.length; i++) somma += pezzo[i] * pezzo[i];
    const livello = Math.sqrt(somma / campioni);
    if (!testo || !testo.trim()) { // anche una lettera sola («a») e' una risposta
      // falso allarme: era rumore. La soglia sale al livello di quel rumore
      // (e riscende da sola quando la stanza torna silenziosa)
      const prima = rumoreAppreso;
      if (!calibrando) rumoreAppreso = Math.min(0.006, Math.max(rumoreAppreso, livello * 0.6));
      else azioneGuida("ripeti"); // in calibrazione una frase vuota si ripete subito
      if (rumoreAppreso > prima) evento("soglia-alzata", prima.toFixed(4) + " -> " + rumoreAppreso.toFixed(4));
      impostaFase("ascolto");
      return;
    }
    if (dato.chiamato) {           // «Ciro, …»: il nome apre la conversazione
      apriFinestra();
      if (!dato.resto) {           // solo «Ciro»: un fischio e ti ascolta
        evento("chiamato", "");
        fischia();
        scriviDialogo("lui", T("Dimmi."), true);
        impostaFase("ascolto");
        return;
      }
      testo = dato.resto;
      rispostaSenzaNome = false;
    } else if (serveNome()) {      // non l'hai chiamato: rumore, tastiera, altre persone
      evento("ignorato-senza-nome", testo.slice(0, 60));
      impostaFase("ascolto");
      return;
    } else {                       // senza «Ciro», dentro la finestra (o ascolto sempre)
      rispostaSenzaNome = true;
    }
    aggiungiMessaggio("io", testo);
    impostaFase("ascolto");
    segnalaAttivita();
    await chiediAlCervello(testo, livello, pause, iniziato);
  } catch (errore) {
    console.warn(errore);
    evento("errore-ascolto", errore && errore.message);
    stato.textContent = T("Non ho capito");
    setTimeout(() => impostaFase(micAttivo ? "ascolto" : "pronto"), 1500);
  }
}

// Il cervello: OpenCode con il quadro delle sessioni e della posta.
// iniziato: quando hai cominciato a dire questa frase (performance.now); il server lo confronta con
// l'inizio della domanda che Ciro stava leggendo, non con l'arrivo del testo trascritto (#136)
async function chiediAlCervello(testo, livello, pause, iniziato) {
  impostaFase("penso");
  try {
    const risposta = await fetch("/api/cervello", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ testo, livello: livello || null, pause: pause || [],
                             interrotto: performance.now() - interrottoAlle < 15000,
                             parlato: iniziato ? (performance.now() - iniziato) / 1000 : null }),
    });
    if (!risposta.ok) throw new Error("cervello non disponibile");
    const dato = await risposta.json();
    if ("silenzio" in dato) disegnaSilenzio(dato.silenzio);
    if (dato.silenzio) { // «3 spiega»: gli avvisi gia' arrivati qui si diranno dopo
      rimettiAvvisi(coda);
      coda.length = 0;
    }
    const frase = (dato.risposta || "").trim();
    if (!frase) { // solo un grazie o un saluto: Ciro non risponde
      scriviDialogo("lui", "");
      impostaFase(micAttivo ? "ascolto" : "pronto");
      return;
    }
    aggiungiMessaggio("lui", frase);
    di(frase, dato.letta || null);   // «leggi»/«prossima»: letta quando la voce la comincia (#154)
    eseguiComando(dato);
    aggiornaQuadro();
  } catch (errore) {
    console.warn(errore);
    evento("errore-cervello", errore && errore.message);
    scriviDialogo("lui", rispostaProvvisoria(testo));
    di(rispostaProvvisoria(testo));
  }
}

// Risposta di riserva, se il cervello non risponde.
function rispostaProvvisoria(testo) {
  const pulito = testo.trim().replace(/\s+/g, " ");
  if (/\?\s*$/.test(pulito)) {
    return T("In questo momento non riesco a pensare. Riprova tra un attimo.");
  }
  return T("Ho sentito: ") + pulito;
}

// ------------------------------------------------------------------- la chat
function aggiungiMessaggio(chi, testo, annuncio) {
  scriviDialogo(chi, testo, annuncio);
  if (chi === "io") scriviDialogo("lui", "…", true);
  const riga = document.createElement("div");
  riga.className = "riga " + chi;
  const fumetto = document.createElement("div");
  fumetto.className = "fumetto";
  fumetto.textContent = testo;
  riga.appendChild(fumetto);
  chatLista.appendChild(riga);
  chatLista.scrollTop = chatLista.scrollHeight;
}

chatForm.addEventListener("submit", (evento) => {
  evento.preventDefault();
  const testo = chatTesto.value.trim();
  if (!testo) return;
  chatTesto.value = "";
  avvio.classList.remove("visibile"); // si puo' cominciare anche scrivendo
  if (!sveglia) accendi(false); // scriverle la sveglia
  aggiungiMessaggio("io", testo);
  segnalaAttivita();
  chiediAlCervello(testo);
});

apriChat.addEventListener("click", () => {
  chat.classList.toggle("aperta");
  if (chat.classList.contains("aperta")) chatTesto.focus();
});

chiudiChat.addEventListener("click", () => chat.classList.remove("aperta"));

document.addEventListener("keydown", (evento) => {
  if (!paginaAttiva) return; // seconda scheda: nessun tasto comanda Ciro
  if (evento.key === "Escape") {
    chat.classList.remove("aperta");
    chatTesto.blur(); // nella pagina larga il campo resta: tornano i tasti S e M
  }
  segnalaAttivita();
  // mentre si scrive in un campo (chat, credenziali, gruppi) i tasti sono solo testo
  if (evento.target instanceof Element && evento.target.closest("input, textarea, select")) return;
  const tasto = evento.key.toLowerCase();
  if (evento.metaKey || evento.ctrlKey) return;
  if (tasto === "s") {
    sveglia ? spegni() : accendi();
  } else if (tasto === "m") {
    if (!sveglia) accendi();
    else if (micVoluto) spegniMicrofono();
    else accendiMicrofono();
  }
});

document.addEventListener("pointerdown", segnalaAttivita);

function spegniMicrofono() {
  micVoluto = false;
  clearTimeout(riprovaMicrofono);
  chiudiMicrofono();
  segnalaSenzaMicrofono(false);
  impostaFase("pronto");
}

function chiudiMicrofono() {
  if (nodoRec) nodoRec.disconnect();
  if (flusso) flusso.getTracks().forEach((traccia) => traccia.stop());
  if (ctxRec) ctxRec.close().catch(() => {}); // Chrome regge pochi contesti audio
  nodoRec = null;
  flusso = null;
  ctxRec = null;
  parlando = false;
  bufferIngresso = [];
  PRE_ROLL.length = 0;
  micAttivo = false;
  micInUso = "";
}

// ------------------------------------------------- fine dell'ascolto, avvio
bottoneAvvio.addEventListener("click", async () => {
  if (!paginaAttiva) return; // la seconda scheda resta ferma
  avvio.classList.remove("visibile");
  await ctxUscita.resume();
  // la prima volta che un utente usa Ciro parte la calibrazione (come la
  // configurazione di Siri); se la interrompe, riparte alla prossima sessione
  let primaVolta = false;
  try {
    const quadro = await (await fetch("/api/quadro", { cache: "no-store" })).json();
    primaVolta = !quadro.calibrato && !sessionStorage.getItem("ciro-prima-calibrazione");
  } catch (errore) { /* senza quadro si parte normalmente */ }
  if (!primaVolta) {
    accendi();
    return;
  }
  try { sessionStorage.setItem("ciro-prima-calibrazione", "1"); } catch (errore) { /* pazienza */ }
  accendi(false);
  di(T("È la prima volta che ci sentiamo: ti guido in una calibrazione di cinquanta secondi."));
  avviaCalibrazione();
});

// ------------------------------------------- aggiornamento automatico
// Quando arriva una versione nuova (file della pagina cambiati o server
// riavviato) la pagina si ricarica da sola, ma non mentre Ciro parla o pensa
// o mentre stai scrivendo; dopo il ricaricamento torna com'era.
const CHIAVE_RIAVVIO = "ciro-riavvio";
let versioneCaricata = null;

async function controllaVersione() {
  try {
    const risposta = await fetch("/api/versione", { cache: "no-store" });
    if (!risposta.ok) return;
    const { versione } = await risposta.json();
    if (versioneCaricata === null) {
      versioneCaricata = versione;
      return;
    }
    if (versione === versioneCaricata) return;
    const occupato = fase === "parlo" || fase === "penso" || inCorso || parlando ||
      (document.activeElement === chatTesto && chatTesto.value.trim());
    if (occupato || calibrando) return; // riprovo al giro dopo
    try {
      sessionStorage.setItem(CHIAVE_RIAVVIO, JSON.stringify({
        sveglia, microfono: micVoluto, chat: chat.classList.contains("aperta"),
        bozza: chatTesto.value,
      }));
    } catch (errore) { /* senza memoria del browser riparte dalla schermata iniziale */ }
    evento("ricarica", "versione " + versione);
    location.reload();
  } catch (errore) {
    /* server fermo o in riavvio: riprovo al giro dopo */
  }
}
setInterval(controllaVersione, 3000);
controllaVersione();

(function riprendiDopoAggiornamento() {
  let stato = null;
  try {
    stato = JSON.parse(sessionStorage.getItem(CHIAVE_RIAVVIO) || "null");
    sessionStorage.removeItem(CHIAVE_RIAVVIO);
  } catch (errore) { return; }
  if (!stato) return;
  avvio.classList.remove("visibile");
  if (stato.chat) chat.classList.add("aperta");
  if (stato.bozza) chatTesto.value = stato.bozza;
  if (!stato.sveglia) return;
  accendi(false);
  if (!stato.microfono) spegniMicrofono();
  // se il browser blocca l'audio senza un clic, riparte al primo clic o tasto
  ctxUscita.resume().catch(() => {});
  const sblocca = () => ctxUscita.resume().catch(() => {});
  window.addEventListener("pointerdown", sblocca, { once: true });
  window.addEventListener("keydown", sblocca, { once: true });
})();

// Il mouse sposta lo sguardo: la faccia sembra viva. Dal 14/12/2026 (#98) Ciro sta
// in un angolo (dal #109 in basso a destra): lo sguardo parte dal centro della faccia, non della finestra.
const figuraCiro = document.getElementById("faccia");
window.addEventListener("mousemove", (evento) => {
  const r = figuraCiro.getBoundingClientRect();
  const x = (evento.clientX - (r.left + r.width / 2)) / window.innerWidth * 10;
  const y = (evento.clientY - (r.top + r.height * 0.45)) / window.innerHeight * 7;
  sguardoBersaglio = { x: Math.max(-4, Math.min(4, x)), y: Math.max(-3, Math.min(3, y)) };
});

// ------------------------------------------------------------ pannello laterale
// 14/12/2026 (#98): due colonne. A sinistra appuntamenti e domande delle sessioni,
// a destra Google Chat. Ogni colonna scorre da sola; una colonna vuota sparisce.
const colonnaDomande = document.getElementById("attese-domande");
const colonnaChat = document.getElementById("attese-chat");
let pannelloAttese = colonnaDomande;   // la colonna in cui disegnano le funzioni qui sotto
const contaAttese = document.getElementById("conta-attese");

function testoAttesa(secondi) {
  const minuti = Math.round((secondi || 0) / 60);
  if (minuti < 1) return T("adesso");
  if (minuti < 60) return T("da %d min", minuti);
  const ore = Math.floor(minuti / 60);
  return ore < 24 ? T("da %d h %d min", ore, minuti % 60) : T("da %d g", Math.floor(ore / 24));
}

// 19/11/2026 (proposta in OpenDesign): due gruppi. Le domande delle sessioni
// (Claude Code, OpenCode) tutte dello stesso colore; Google Chat con una scheda
// per casella, ognuna con il suo colore fisso, una riga per messaggio e gli
// spazi non urgenti compressi in una riga.
const COLORI_CASELLE = ["139, 124, 246", "52, 211, 153", "96, 165, 250", "244, 114, 182", "45, 212, 191", "251, 146, 60"];
function coloreCasella(account) {
  let h = 0;
  for (const c of String(account || "")) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return COLORI_CASELLE[h % COLORI_CASELLE.length];
}

function gruppo(titolo, quanti, tinta) {
  const li = document.createElement("li");
  li.className = "gruppo";
  if (tinta) {
    li.classList.add("tinto");
    li.style.setProperty("--tinta", tinta);
  }
  const a = document.createElement("span");
  a.textContent = titolo;
  const b = document.createElement("span");
  b.textContent = String(quanti);
  li.append(a, b);
  return li;
}

function numeroDi(attesa) {
  const numero = document.createElement("span");
  numero.className = "numero-domanda";
  numero.textContent = "#" + attesa.numero;
  return numero;
}

// la × di ogni voce: sparisce dal pannello finche' non arriva qualcosa di nuovo
function bottoneChiudi(attesa) {
  const bottone = document.createElement("button");
  bottone.type = "button";
  bottone.className = "chiudi-voce";
  bottone.textContent = "×";
  bottone.title = T("Chiudi: non la mostro finché non arriva qualcosa di nuovo");
  bottone.addEventListener("click", async (evento) => {
    evento.stopPropagation();
    bottone.disabled = true;
    try {
      await fetch("/api/nascondi", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ chiave: attesa.chiave }) });
    } catch (errore) { /* al giro dopo */ }
    aggiornaQuadro();
  });
  return bottone;
}

function rigaMessaggio(attesa) {
  const riga = document.createElement("div");
  riga.className = "messaggio" + (attesa.urgente ? " urgente" : "");
  riga.title = attesa.motivo || attesa.testo || "";
  const chi = document.createElement("span");
  chi.className = "chi";
  chi.textContent = attesa.mittente || "?";
  if (attesa.urgente) chi.dataset.urgente = T("urgente");
  const quando = document.createElement("span");
  quando.className = "quando";
  quando.textContent = testoAttesa(attesa.secondi);
  const testo = document.createElement("span");
  testo.className = "testo";
  testo.textContent = attesa.testo || "";
  // uno spazio senza anteprima: solo nome e tempo, niente «Messaggi non letti»
  const vuoto = !attesa.testo || ["Messaggi non letti", "Unread messages"].includes(attesa.testo);
  if (vuoto) riga.classList.add("corta");
  if (attesa.chiave) quando.appendChild(bottoneChiudi(attesa));
  riga.append(attesa.numero ? numeroDi(attesa) : document.createElement("span"), chi, quando);
  if (!vuoto) riga.appendChild(testo);
  if (attesa.motivo) {   // il giudizio del modello: perche' e' (o non e') urgente
    const motivo = document.createElement("span");
    motivo.className = "motivo";
    motivo.textContent = attesa.motivo;
    riga.appendChild(motivo);
  }
  return riga;
}

function disegnaCaselle(chat) {
  const perCasella = new Map();
  for (const attesa of chat) {
    const casella = attesa.account || "?";
    if (!perCasella.has(casella)) perCasella.set(casella, []);
    perCasella.get(casella).push(attesa);
  }
  for (const [casella, voci] of perCasella) {
    const scheda = document.createElement("li");
    scheda.className = "casella";
    scheda.style.setProperty("--c", coloreCasella(casella));
    const testa = document.createElement("div");
    testa.className = "casella-testa";
    const pallino = document.createElement("span");
    pallino.className = "pallino-casella";
    const mail = document.createElement("span");
    mail.className = "mail";
    mail.textContent = casella;
    testa.append(pallino, mail);
    const fallita = voci.find((v) => String(v.chat_id || "").startsWith("lettura|"));
    const messaggi = voci.filter((v) => !String(v.chat_id || "").startsWith("lettura|"));
    // in cima gli urgenti, poi i messaggi diretti; gli spazi non urgenti in una riga
    const diretti = messaggi.filter((v) => v.diretto || v.urgente)
      .sort((a, b) => Number(Boolean(b.urgente)) - Number(Boolean(a.urgente)));
    const spazi = messaggi.filter((v) => !v.diretto && !v.urgente);
    const info = document.createElement("span");
    if (fallita) {
      info.className = "avviso";
      info.textContent = fallita.silenzioso ? T("Scheda di Chat chiusa") : T("Lettura non riuscita");
    } else {
      info.className = "conta";
      const parti = [];
      if (diretti.length) parti.push(T(diretti.length === 1 ? "%d non letto" : "%d non letti", diretti.length));
      if (spazi.length) parti.push(T(spazi.length === 1 ? "%d spazio" : "%d spazi", spazi.length));
      info.textContent = parti.join(" · ");
    }
    testa.appendChild(info);
    scheda.appendChild(testa);
    if (fallita) {
      const nota = document.createElement("div");
      nota.className = "spazi-chiusi";
      nota.textContent = fallita.testo || "";
      scheda.appendChild(nota);
    }
    for (const attesa of diretti) scheda.appendChild(rigaMessaggio(attesa));
    // 19/11/2026: ogni spazio su una riga corta (numero, nome, da quanto), tutti visibili
    for (const attesa of spazi) scheda.appendChild(rigaMessaggio(attesa));
    pannelloAttese.appendChild(scheda);
  }
}

// issue #50: con la pagina in secondo piano e sessioni in attesa, il titolo della scheda lampeggia
const TITOLO_PAGINA = document.title;
let sessioniInAttesa = 0;
let timerTitolo = null;
function titoloLampeggiante(quante) {
  sessioniInAttesa = quante;
  const serve = quante > 0 && document.hidden;
  if (!serve) {
    if (timerTitolo) clearInterval(timerTitolo);
    timerTitolo = null;
    document.title = TITOLO_PAGINA;
    return;
  }
  if (timerTitolo) return;
  let acceso = false;
  timerTitolo = setInterval(() => {
    acceso = !acceso;
    document.title = acceso ? `(${sessioniInAttesa}) ${T("Ti aspettano")}` : TITOLO_PAGINA;
  }, 1000);
}
document.addEventListener("visibilitychange", () => titoloLampeggiante(sessioniInAttesa));

let ultimeAttese = [];
function disegnaAttese(elenco) {
  ultimeAttese = elenco;
  const scorriDomande = colonnaDomande.scrollTop, scorriChat = colonnaChat.scrollTop;
  colonnaDomande.innerHTML = "";
  colonnaChat.innerHTML = "";
  pannelloAttese = colonnaDomande;
  contaAttese.textContent = elenco.length ? `(${elenco.length})` : "";
  titoloLampeggiante(elenco.filter((a) => a.tipo !== "chat").length);
  if (!elenco.length) {
    const vuoto = document.createElement("li");
    vuoto.className = "vuoto";
    vuoto.textContent = T("nessuno: tutto in ordine");
    pannelloAttese.appendChild(vuoto);
    return;
  }
  const chat = elenco.filter((a) => a.tipo === "chat");
  const appuntamenti = elenco.filter((a) => a.tipo === "calendario");
  const tutte = elenco.filter((a) => a.tipo !== "chat" && a.tipo !== "calendario");
  const ferme = tutte.filter((a) => a.fermo);
  const sessioni = tutte.filter((a) => !a.fermo);
  // appuntamenti rossi del calendario: in cima, non si possono spostare (M6)
  if (appuntamenti.length) {
    pannelloAttese.appendChild(gruppo(T("Appuntamenti rossi"), appuntamenti.filter((a) => !a.non_aggiornato).length));
    disegnaDomande(appuntamenti);
  }
  // issue #119: prima le domande che tengono fermo un cliente o un collega
  if (ferme.length) {
    pannelloAttese.appendChild(gruppo(T("Tengono fermo qualcuno"), ferme.length));
    disegnaDomande(ferme);
  }
  // i messaggi di Chat urgenti (giudicati da DeepSeek) stanno in cima, gia' aperti
  const urgenti = chat.filter((a) => a.urgente);
  const altri = chat.filter((a) => !a.urgente);
  // issue #104: divise negli stessi gruppi delle sessioni, nello stesso ordine e colore
  const nomi = [...gruppiNoti, ""];
  const gruppoDi = (a) => (nomi.includes(a.gruppo) ? a.gruppo : "");
  for (const nome of nomi) {
    const voci = sessioni.filter((a) => gruppoDi(a) === nome);
    if (!voci.length) continue;
    pannelloAttese.appendChild(gruppo(nome || T("Altre"), voci.length, nome && tintaDi(nome)));
    disegnaDomande(voci, nome && tintaDi(nome));
  }
  pannelloAttese = colonnaChat;
  if (urgenti.length) {
    pannelloAttese.appendChild(gruppo(T("Urgenti in Google Chat"), urgenti.length));
    disegnaCaselle(urgenti);
  }
  if (altri.length) {
    pannelloAttese.appendChild(gruppo("Google Chat", altri.filter((a) => !String(a.chat_id || "").startsWith("lettura|")).length));
    disegnaCaselle(altri);
  }
  pannelloAttese = colonnaDomande;
  adattaAttese();
  colonnaDomande.scrollTop = scorriDomande;
  colonnaChat.scrollTop = scorriChat;
}

// Testo grande quanto permette lo schermo (anche una TV vista da lontano): si riduce
// solo se serve a far entrare tutte le voci; sotto il minimo la colonna scorre.
// #144: la stessa grandezza di --base in stile.css (clamp(15px, 1.05vw, 22px)), per tutti i riquadri
function testoBase() {
  return Math.max(15, Math.min(22, Math.round(innerWidth * 0.0105)));
}

function adattaAttese() {
  const massimo = testoBase();   // #144: come gli altri riquadri (prima fino a 28 px)
  const minimo = Math.max(15, Math.round(innerWidth * 0.0084));
  const prove = [[massimo, 5]];
  for (let px = massimo - 1; px >= minimo; px--) prove.push([px, 3]);
  prove.push([minimo, 2]);
  for (const colonna of [colonnaDomande, colonnaChat]) {
    for (const [px, righe] of prove) {
      colonna.style.fontSize = px + "px";
      colonna.style.setProperty("--righe", righe);
      if (colonna.scrollHeight <= colonna.clientHeight + 1) break;
    }
  }
}
window.addEventListener("resize", adattaAttese);

function disegnaDomande(elenco, tinta) {
  for (const attesa of elenco) {
    const riga = document.createElement("li");
    if (tinta) riga.style.setProperty("--tinta", tinta);
    const diChat = attesa.tipo === "chat";
    const diCalendario = attesa.tipo === "calendario";
    // issue #113: un appuntamento rosso sta tutto su una riga, con il pulsante a destra
    const unaRiga = diCalendario && !attesa.non_aggiornato;
    riga.className = "attesa " + (attesa.tipo === "domanda" ? "" : diCalendario ? "calendario"
      : diChat ? "chat" : "posta") +
      (diChat && attesa.urgente ? " urgente" : "") + (attesa.fermo ? " ferma" : "") + (unaRiga ? " una-riga" : "") +
      (diChat || diCalendario ? "" : " lampeggia");   // issue #50: una sessione ti aspetta
    riga.title = diChat ? (attesa.motivo || attesa.testo || "")
      : (attesa.testo ? attesa.testo + "\n" : "") + (unaRiga ? [attesa.account, attesa.calendario].filter(Boolean).join(" · ")
        : diCalendario ? "" : T("Clicca per rispondere a %s", attesa.progetto));
    const testa = document.createElement("div");
    testa.className = "attesa-testa";
    const progetto = document.createElement("b");
    // un messaggio di Google Chat: chi scrive al posto del progetto
    // il nome dato alla sessione con /rename, se c'e', prima del progetto
    progetto.textContent = diCalendario ? (attesa.non_aggiornato ? T("Calendario") : attesa.ora || "?")
      : diChat ? (attesa.mittente || "?")
      : (attesa.sessione && attesa.sessione.toLowerCase() !== String(attesa.progetto || "").toLowerCase()
        ? `${attesa.sessione} · ${attesa.progetto}` : (attesa.progetto || "?"));
    progetto.title = progetto.textContent;   // il nome intero quando e' tagliato
    if (attesa.numero && !diChat && !diCalendario) riga.dataset.numero = attesa.numero;
    if (attesa.numero) {
      // il numero della domanda: a voce «tre, sì» invece del nome del progetto
      const numero = document.createElement("span");
      numero.className = "numero-domanda";
      numero.textContent = "#" + attesa.numero;
      progetto.prepend(numero);
    }
    const quando = document.createElement("span");
    // la casella intera: con piu' profili si capisce dove e' arrivato
    const dove = diChat ? "Chat " + String(attesa.account || "") : T(attesa.tipo);
    quando.textContent = unaRiga ? T("tra %s min", attesa.minuti) : diCalendario
      ? [attesa.account, attesa.calendario].filter(Boolean).join(" · ")
      : `${attesa.fermo ? T("aspetta %s", attesa.fermo) : dove} · ${testoAttesa(attesa.secondi)}`;
    const testo = document.createElement("p");
    testo.textContent = attesa.testo_breve || attesa.testo;
    if (unaRiga) {
      testa.append(progetto, testo, quando);
      riga.append(testa);
    } else {
      if (attesa.chiave) quando.appendChild(bottoneChiudi(attesa));
      testa.append(progetto, quando);
      riga.append(testa, testo);
    }
    // appuntamento rosso: «Lo gestisco» ferma gli avvisi di quell'evento (#29)
    if (unaRiga && attesa.calendario_id) {
      const pulsante = document.createElement("button");
      pulsante.type = "button";
      pulsante.textContent = T("Lo gestisco");
      pulsante.addEventListener("click", async (evento) => {
        evento.stopPropagation();
        pulsante.disabled = true;
        try {
          await fetch("/api/calendario/conferma", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ chiave: attesa.calendario_id }) });
          riga.remove();
        } catch (errore) { pulsante.disabled = false; }
      });
      testa.appendChild(pulsante);
    }
    if (unaRiga && attesa.chiave) testa.appendChild(bottoneChiudi(attesa));
    // domanda strutturata: un pulsante per opzione, la risposta parte subito
    const opzioni = Object.entries(attesa.opzioni || {});
    if (attesa.domanda_id && opzioni.length) {
      const pulsanti = document.createElement("div");
      pulsanti.className = "opzioni";
      for (const [lettera, spiegazione] of opzioni) {
        const pulsante = document.createElement("button");
        pulsante.type = "button";
        // come le dice la voce: numeri (le lettere si confondono), sì/no
        pulsante.textContent = { A: "1", B: "2", C: "3", D: "4", E: "5", S: T("Sì"), N: "No" }[lettera] || lettera;
        pulsante.title = spiegazione;
        pulsante.addEventListener("click", (evento) => {
          evento.stopPropagation();
          pulsanti.querySelectorAll("button").forEach((b) => { b.disabled = true; });
          chiediAlCervello(`${lettera} per ${attesa.progetto}`);
        });
        pulsanti.appendChild(pulsante);
      }
      riga.appendChild(pulsanti);
    }
    // clic: prepara nel campo di Ciro la risposta a quella sessione (pagina stretta: apre la chat)
    if (!diChat && !diCalendario) riga.addEventListener("click", () => {
      chat.classList.add("aperta");
      chatTesto.value = T("Di' a %s: ", attesa.progetto);
      chatTesto.focus();
    });
    pannelloAttese.appendChild(riga);
  }
}

// ------------------------------------------- colonna destra: le sessioni
const pannelloSessioni = document.getElementById("pannello-sessioni");
const contaSessioni = document.getElementById("conta-sessioni");

// Quello che ti aspetta su GitHub (issue #142, #148): issue assegnate a te, PR da approvare
// e URGENT, per progetto, URGENT in cima, poi le PR (l'ordine lo decide il server). Si ridisegna solo quando cambiano, cosi' lo scorrimento resta dov'e'.
const pannelloIssue = document.getElementById("pannello-issue");
const elencoIssue = document.getElementById("elenco-issue");
const contaIssue = document.getElementById("conta-issue");
let firmaIssue = "";
function disegnaIssue(dati) {
  const visibile = !!(dati && dati.disponibile);
  pannelloIssue.hidden = !visibile;
  document.body.classList.toggle("con-issue", visibile);
  if (!visibile) { firmaIssue = ""; return; }
  const progetti = Array.isArray(dati.progetti) ? dati.progetti : [];
  const firma = LINGUA + JSON.stringify(progetti);
  if (firma === firmaIssue) return;
  firmaIssue = firma;
  contaIssue.textContent = dati.totale ? `(${dati.totale})` : "";
  elencoIssue.innerHTML = "";
  if (!progetti.length) {
    const vuoto = document.createElement("li");
    vuoto.className = "vuoto";
    vuoto.textContent = T("nessuna issue");
    elencoIssue.appendChild(vuoto);
    return;
  }
  for (const progetto of progetti) {
    const testata = document.createElement("li");
    testata.className = "progetto-issue" + (progetto.urgenti ? " con-urgenti" : "");
    testata.title = progetto.repo || "";
    const nome = document.createElement("span");
    nome.textContent = progetto.nome;
    const quante = document.createElement("span");
    quante.className = "quante";
    quante.textContent = String((progetto.issue || []).length);
    // #174: con un clic il progetto va in fondo (e ci resta); lo stesso pulsante lo riporta su
    const coda = document.createElement("button");
    coda.type = "button";
    coda.className = "coda-issue";
    coda.textContent = progetto.in_coda ? "↑" : "↓";
    coda.title = T(progetto.in_coda ? "Riporta su" : "Sposta in fondo");
    coda.setAttribute("aria-label", coda.title + " " + progetto.nome);
    coda.addEventListener("click", () => spostaInCoda(progetto, coda));
    if (progetto.in_coda) testata.classList.add("in-coda");
    testata.append(nome, quante, coda);
    elencoIssue.appendChild(testata);
    for (const issue of progetto.issue || []) {
      const riga = document.createElement("li");
      riga.className = "issue" + (issue.urgente ? " urgente" : "") + (issue.tipo === "pr" ? " pr" : "");
      const link = document.createElement("a");
      link.href = issue.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.title = `${progetto.repo}#${issue.numero} ${issue.titolo}`;
      const numero = document.createElement("b");
      numero.textContent = (issue.tipo === "pr" ? "PR " : "") + "#" + issue.numero;
      const titolo = document.createElement("span");
      titolo.className = "titolo";
      titolo.textContent = issue.titolo;
      link.append(numero, titolo);
      if (issue.urgente) {
        const segno = document.createElement("span");
        segno.className = "segno-urgente";
        segno.textContent = "URGENT";
        link.appendChild(segno);
      }
      riga.appendChild(link);
      elencoIssue.appendChild(riga);
    }
  }
}

function disegnaSessioni(elenco) {
  // il pannello si ridisegna ogni 3 secondi: chi usa la tastiera resta sulla stessa riga
  const conFuoco = pannelloSessioni.contains(document.activeElement)
    ? [...pannelloSessioni.querySelectorAll("button.nome")].indexOf(document.activeElement) : -1;
  pannelloSessioni.innerHTML = "";
  contaSessioni.textContent = elenco.length ? `(${elenco.length})` : "";
  if (!elenco.length) {
    const vuoto = document.createElement("li");
    vuoto.className = "vuoto";
    vuoto.textContent = T("nessuna sessione aperta");
    pannelloSessioni.appendChild(vuoto);
    return;
  }
  const conGruppi = elenco.some((s) => s.gruppo);
  let gruppo = null;
  for (const sessione of elenco) {
    if (conGruppi && sessione.gruppo !== gruppo) {
      gruppo = sessione.gruppo;
      const testata = document.createElement("li");
      testata.className = "testata-gruppo";
      if (gruppo) testata.style.setProperty("--tinta", tintaDi(gruppo));
      else testata.classList.add("altre");
      const titolo = document.createElement("span");
      titolo.textContent = gruppo || T("Altre");
      const quante = document.createElement("span");
      quante.textContent = elenco.filter((s) => s.gruppo === gruppo).length;
      testata.append(titolo, quante);
      pannelloSessioni.appendChild(testata);
    }
    const riga = document.createElement("li");
    riga.className = sessione.stato === "aspetta te" ? "attende" : sessione.stato === "al lavoro" ? "lavora" : "";
    const pallino = document.createElement("span");
    pallino.className = "pallino-sessione";
    const dati = document.createElement("div");
    dati.className = "dati";
    const nome = document.createElement("button");
    nome.type = "button";
    nome.className = "nome";
    nome.setAttribute("aria-haspopup", "dialog");
    nome.textContent = sessione.repo || sessione.titolo || sessione.progetto;
    if (sessione.gruppo) {
      // stesso gruppo, stessa tinta
      riga.style.setProperty("--tinta", tintaDi(sessione.gruppo));
      riga.classList.add("con-gruppo");
    }
    riga.title = (sessione.titolo || sessione.progetto) + " · " + T("cartella") + " " + sessione.progetto
      + "\n" + T("Clicca per cambiare gruppo");
    riga.addEventListener("click", () => apriMenuGruppo(sessione, riga));
    const mini = document.createElement("span");
    mini.className = "mini";
    mini.textContent = `${T(sessione.stato)} · ${testoAttesa(sessione.secondi)}`;
    dati.append(nome, mini);
    if (sessione.sintesi) {
      const sintesi = document.createElement("span");
      sintesi.className = "domanda";
      sintesi.textContent = sessione.sintesi;
      dati.append(sintesi);
    }
    riga.append(pallino, dati);
    pannelloSessioni.appendChild(riga);
  }
  adattaSessioni();
  if (conFuoco >= 0) pannelloSessioni.querySelectorAll("button.nome")[conFuoco]?.focus();
}

async function spostaInCoda(progetto, pulsante) {
  pulsante.disabled = true;
  try {
    await fetch("/api/issue/coda", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ repo: progetto.repo, in_coda: !progetto.in_coda }),
    });
  } catch (errore) {
    /* server non raggiungibile: il pulsante torna attivo al prossimo giro */
  }
  firmaIssue = "";
  aggiornaQuadro();
}

// ------------------------------------------- gruppo di una sessione (issue #100)
// Il menu sta fuori dall'elenco, cosi' il ridisegno ogni 3 secondi non lo chiude.
const menuGruppo = document.getElementById("menu-gruppo");
const menuNuovo = document.getElementById("menu-gruppo-nuovo");
const menuEsito = document.getElementById("menu-gruppo-esito");
let gruppiNoti = [];
let sessioneDelMenu = null;

function apriMenuGruppo(sessione, riga) {
  sessioneDelMenu = sessione;
  document.getElementById("menu-gruppo-titolo").textContent =
    T("Gruppo di %s", sessione.repo || sessione.titolo || sessione.progetto);
  const scelte = document.getElementById("menu-gruppo-scelte");
  scelte.innerHTML = "";
  for (const nome of [...gruppiNoti, ""]) {
    const bottone = document.createElement("button");
    bottone.type = "button";
    bottone.textContent = nome || T("Altre");
    bottone.setAttribute("aria-pressed", String(nome === sessione.gruppo));
    bottone.addEventListener("click", () => salvaGruppo(nome));
    scelte.appendChild(bottone);
  }
  const automatico = document.getElementById("menu-gruppo-automatico");
  automatico.textContent = T("Automatico: %s", sessione.gruppo_automatico || T("Altre"));
  automatico.hidden = !sessione.gruppo_scelto;
  menuNuovo.value = "";
  menuEsito.textContent = "";
  menuGruppo.hidden = false;
  // sotto la riga cliccata, sempre tutto dentro la finestra
  const posto = riga.getBoundingClientRect();
  const misura = menuGruppo.getBoundingClientRect();
  menuGruppo.style.left = Math.max(12, Math.min(posto.left + 24, innerWidth - misura.width - 12)) + "px";
  menuGruppo.style.top = Math.max(12, Math.min(posto.bottom + 6, innerHeight - misura.height - 12)) + "px";
  (scelte.querySelector('[aria-pressed="true"]') || menuNuovo).focus();
}

function chiudiMenuGruppo() {
  menuGruppo.hidden = true;
  sessioneDelMenu = null;
}

async function salvaGruppo(gruppo) {   // null = di nuovo quello automatico
  if (!sessioneDelMenu) return;
  try {
    const risposta = await fetch("/api/gruppo", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ titolo: sessioneDelMenu.titolo, gruppo }),
    });
    if (!risposta.ok) {
      const dati = await risposta.json().catch(() => ({}));
      menuEsito.textContent = T("Non salvato: %s", dati.errore || risposta.status);
      return;
    }
    chiudiMenuGruppo();
    aggiornaQuadro();
  } catch (errore) {
    menuEsito.textContent = T("Il server non risponde. Riprova.");
  }
}

menuGruppo.addEventListener("submit", (evento) => {
  evento.preventDefault();
  if (menuNuovo.value.trim()) salvaGruppo(menuNuovo.value.trim());
});
document.getElementById("menu-gruppo-automatico").addEventListener("click", () => salvaGruppo(null));
document.getElementById("menu-gruppo-chiudi").addEventListener("click", chiudiMenuGruppo);
document.addEventListener("keydown", (evento) => {
  if (evento.key === "Escape" && !menuGruppo.hidden) chiudiMenuGruppo();
});
document.addEventListener("pointerdown", (evento) => {
  if (!menuGruppo.hidden && !menuGruppo.contains(evento.target)) chiudiMenuGruppo();
});

function tintaDi(testo) {
  let h = 0;
  for (const c of testo.toLowerCase()) h = (h * 31 + c.charCodeAt(0)) % 360;
  return String(h);
}

// Tutte le sessioni sempre visibili, senza scorrere: prima riduco le righe di
// sintesi da 3 a 1 e la grandezza del testo; poi, ogni volta ripartendo dal testo grande,
// nascondo la sintesi e avvicino le righe. Solo alla fine scendo fino a 8 px.
const pannelloDestra = document.getElementById("pannello-destra");
function adattaSessioni() {
  const entra = () => pannelloSessioni.scrollHeight <= pannelloSessioni.clientHeight + 1;
  const prove = [];   // [px, righe di sintesi, righe fitte]
  const massimo = testoBase();   // #144: come gli altri riquadri (prima fino a 24 px)
  for (const righe of [3, 2]) prove.push([massimo, righe]);
  // sotto queste misure, da lontano, non si legge: meglio togliere qualcosa (issue #107)
  const conSintesi = innerWidth * 0.0075, soloNomi = innerWidth * 0.0068;
  const scendi = (fino, ...altro) => {
    for (let px = massimo; px >= fino; px -= 0.5) prove.push([px, ...altro]);
  };
  scendi(conSintesi, 1);
  scendi(soloNomi, 0);
  scendi(8, 0, true);
  for (const [px, righe, fitte] of prove) {
    pannelloSessioni.style.fontSize = px + "px";
    pannelloSessioni.style.setProperty("--righe", righe || 1);
    pannelloSessioni.classList.toggle("senza-sintesi", !righe);
    pannelloSessioni.classList.toggle("fitte", Boolean(fitte));
    if (entra()) return;
  }
}
window.addEventListener("resize", adattaSessioni);

// la colonna destra parte sotto i pulsanti in alto, anche se vanno a capo
const comandiAlto = document.getElementById("comandi-alto");
function adattaComandi() {
  const altezza = comandiAlto ? comandiAlto.getBoundingClientRect().bottom : 56;
  document.documentElement.style.setProperty("--sotto-comandi", Math.ceil(altezza + 20) + "px");
}
window.addEventListener("resize", adattaComandi);
if (window.ResizeObserver && comandiAlto) new ResizeObserver(adattaComandi).observe(comandiAlto);

// pausa progetti: Ciro non annuncia le sessioni (tranne i progetti permessi)
const pulsantePausa = document.getElementById("pausa-progetti");
function disegnaPausa(pausa) {
  const attiva = Boolean(pausa && pausa.attiva);
  pulsantePausa.classList.toggle("attiva", attiva);
  pulsantePausa.setAttribute("aria-pressed", String(attiva));
  const tranne = attiva && pausa.solo && pausa.solo.length ? " tranne " + pausa.solo.join(", ") : "";
  pulsantePausa.textContent = T(attiva ? "▶ Riprendi progetti" : "⏸ Pausa progetti");
  pulsantePausa.title = attiva
    ? T("Progetti in pausa") + (tranne ? T(" (parlano solo: %s)", pausa.solo.join(", ")) : "") + T(". Premi per riprendere.")
    : T("Ciro smette di annunciare le domande delle sessioni (restano nel pannello)");
  adattaComandi();
}
pulsantePausa.addEventListener("click", async () => {
  const attiva = !pulsantePausa.classList.contains("attiva");
  try {
    const risposta = await fetch("/api/pausa", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ attiva, solo: [] }),
    });
    if (risposta.ok) disegnaPausa(await risposta.json());
  } catch (errore) { /* riprovo al prossimo clic */ }
});

// silenzio durante una spiegazione (#117): il pulsante c'e' solo quando serve
const pulsanteSilenzio = document.getElementById("silenzio");
function disegnaSilenzio(attivo) {
  silenzio = Boolean(attivo);
  if (pulsanteSilenzio.hidden === !silenzio) return;
  pulsanteSilenzio.hidden = !silenzio;
  adattaComandi();
}
pulsanteSilenzio.addEventListener("click", async () => {
  try {
    const risposta = await fetch("/api/silenzio", { method: "POST",
      headers: { "Content-Type": "application/json" }, body: "{}" });
    if (risposta.ok) disegnaSilenzio(false);
  } catch (errore) { /* riprovo al prossimo clic */ }
});

// modo di ascolto: «Ciro» (risponde solo se chiamato) o sempre in ascolto
const pulsanteAscolto = document.getElementById("modo-ascolto");
function disegnaModoAscolto() {
  pulsanteAscolto.textContent = T(modoAscolto === "nome" ? "Ascolto: «Ciro»" : "Ascolto: sempre");
  pulsanteAscolto.title = T(modoAscolto === "nome"
    ? "Ciro risponde solo se lo chiami per nome (e per 15 secondi dopo che ha parlato). Premi per tenerlo sempre in ascolto."
    : "Ciro ascolta tutto. Premi per farlo rispondere solo quando lo chiami «Ciro».");
  pulsanteAscolto.setAttribute("aria-pressed", String(modoAscolto === "sempre"));
  aggiornaStatoAscolto();
}
pulsanteAscolto.addEventListener("click", () => {
  modoAscolto = modoAscolto === "nome" ? "sempre" : "nome";
  try { localStorage.setItem("ciro-ascolto", modoAscolto); } catch (errore) { /* solo per questa pagina */ }
  evento("modo-ascolto", modoAscolto);
  disegnaModoAscolto();
});
disegnaModoAscolto();

// lingua: dal server (impostazione "lingua"); il pulsante IT/EN la cambia
const pulsanteLingua = document.getElementById("lingua");
function disegnaLingua(lingua) {
  if (lingua && lingua !== LINGUA) {
    applicaLingua(lingua);
    interruttoreTesto.textContent = T(sveglia ? "Acceso" : "Spento");
    const attuale = fase;
    fase = null; // ridisegna lo stato nella nuova lingua
    impostaFase(attuale);
  }
  pulsanteLingua.textContent = LINGUA === "en" ? "IT" : "EN";
  disegnaModoAscolto();
  pulsanteLingua.title = T("Passa all'inglese");
}
pulsanteLingua.addEventListener("click", async () => {
  try {
    await fetch("/api/lingua", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lingua: LINGUA === "en" ? "it" : "en" }),
    });
  } catch (errore) { /* riprovo al prossimo clic */ }
  aggiornaQuadro();
});


function disegnaQuadro(dati) {
  disegnaLingua(dati.lingua);
  disegnaPausa(dati.pausa);
  disegnaSilenzio(dati.silenzio);
  avvisiOgni = Number(dati.avvisi_ogni) || 0;
  disegnaGuida(dati.guida);
  const calibrata = dati.microfono && Number(dati.microfono.soglia);
  if (calibrata > 0) sogliaCalibrata = calibrata;
  const fine = dati.microfono && Number(dati.microfono.fine_frase_ms);
  if (fine >= 500 && fine <= 1500) fineFrase = fine;
  const ecoProfilo = dati.microfono && Number(dati.microfono.eco);
  if (ecoProfilo > 0) ecoCalibrata = ecoProfilo;
  gruppiNoti = dati.gruppi || [];
  disegnaAttese(dati.attese || []);
  disegnaSessioni(dati.sessioni || []);
  disegnaIssue(dati.issue);
  riprendiDialogo(dati.dialogo);
  // dopo un ricaricamento: una credenziale ancora chiesta riapre il campo
  const credenziale = (dati.attese || []).find((a) => a.operazione === "credenziali" && a.domanda_id);
  if (credenziale) mostraCredenziale(credenziale);
}

// ------------------------------------------------ campo per le credenziali
// Il valore va solo al server, che lo mette nel Portachiavi: non si dice,
// non si scrive nei sottotitoli e il campo si svuota subito dopo l'invio.
const moduloCredenziale = document.getElementById("credenziale");
const chiuseCredenziali = new Set();
let credenzialeAperta = null;

function mostraCredenziale(domanda) {
  if (credenzialeAperta === domanda.domanda_id || chiuseCredenziali.has(domanda.domanda_id)) return;
  credenzialeAperta = domanda.domanda_id;
  document.getElementById("credenziale-titolo").textContent =
    T("Credenziale per %s: %s", domanda.progetto || T("una sessione"), domanda.testo || "");
  document.getElementById("credenziale-prefisso").textContent = "ciro-" + (domanda.progetto || "") + "-";
  document.getElementById("credenziale-nome").value = domanda.nome_credenziale || "";
  document.getElementById("credenziale-valore").value = "";
  document.getElementById("credenziale-esito").textContent = "";
  moduloCredenziale.hidden = false;
  document.getElementById("credenziale-valore").focus();
}

function chiudiCredenziale() {
  document.getElementById("credenziale-valore").value = "";
  if (credenzialeAperta) chiuseCredenziali.add(credenzialeAperta);
  credenzialeAperta = null;
  moduloCredenziale.hidden = true;
}

document.getElementById("credenziale-chiudi").addEventListener("click", chiudiCredenziale);
moduloCredenziale.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const campo = document.getElementById("credenziale-valore");
  const esito = document.getElementById("credenziale-esito");
  const corpo = JSON.stringify({
    domanda_id: credenzialeAperta,
    nome: document.getElementById("credenziale-nome").value.trim(),
    valore: campo.value,
  });
  campo.value = "";
  esito.textContent = T("Salvo…");
  try {
    const risposta = await fetch("/api/credenziale", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: corpo,
    });
    const dati = await risposta.json().catch(() => ({}));
    if (risposta.ok) {
      chiudiCredenziale();
      aggiornaQuadro();
    } else {
      esito.textContent = T("Non salvata: %s. Riscrivila.", dati.errore || risposta.status);
    }
  } catch (errore) {
    esito.textContent = T("Il server non risponde. Riscrivila.");
  }
});

// issue #115: i numeri delle domande che si leggono davvero adesso (pagina in primo piano, box
// intero dentro la colonna). A queste si risponde «3 S» senza che Ciro le rilegga.
function domandeInVista() {
  if (document.hidden) return [];
  const colonna = colonnaDomande.getBoundingClientRect();
  return [...colonnaDomande.querySelectorAll(".attesa[data-numero]")].filter((riga) => {
    const box = riga.getBoundingClientRect();
    return box.height > 0 && box.top >= colonna.top - 2 && box.bottom <= colonna.bottom + 2;
  }).map((riga) => riga.dataset.numero);
}

async function aggiornaQuadro() {
  try {
    const viste = domandeInVista();
    const risposta = await fetch("/api/quadro" + (viste.length ? "?viste=" + viste.join(",") : ""), { cache: "no-store" });
    if (!risposta.ok) return;
    disegnaQuadro(await risposta.json());
  } catch (errore) {
    /* server non raggiungibile: riprovo al giro dopo */
  }
}

// "Ti aspettano" deve sparire appena una richiesta e' gestita: giro ogni 3 s
// (il server risponde in 0,1 s) e subito quando la finestra torna davanti,
// perche' Chrome rallenta i timer delle finestre in secondo piano.
setInterval(aggiornaQuadro, 3000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) aggiornaQuadro();
});
window.addEventListener("focus", aggiornaQuadro);
aggiornaQuadro();

// ------------------------------------------- scheda guida (calibrazione e collaudo)
const schedaGuida = document.getElementById("guida");
let contoSilenzio = 0; // secondi rimasti mentre misura il silenzio

function disegnaGuida(g) {
  // nella prova del nome (fase «sveglie») si ascolta come sempre: si contano le sveglie sbagliate
  calibrando = Boolean(g && g.fase !== "fine" && g.fase !== "sveglie");
  schedaGuida.hidden = !g;
  if (!g) return;
  document.getElementById("guida-titolo").textContent = g.titolo || "";
  const esiti = g.esiti || [];
  let passi = "";
  for (let i = 0; i < (g.totale || 0); i++) {
    passi += i < esiti.length ? (esiti[i] ? "✓" : "✗") : i === esiti.length ? "●" : "○";
  }
  document.getElementById("guida-passi").textContent = passi;
  const spiegazione = document.getElementById("guida-spiegazione");
  const dire = document.getElementById("guida-dire");
  const sentito = document.getElementById("guida-sentito");
  sentito.className = "";
  sentito.textContent = "";
  dire.textContent = "";
  if (g.fase === "silenzio") {
    spiegazione.textContent = contoSilenzio > 0 ? T("Resta in silenzio… %d", contoSilenzio) : T("Resta in silenzio");
  } else if (g.fase === "frasi") {
    spiegazione.textContent = g.spiegazione || T("Di':"); // addestramento del nome: la condizione
    dire.textContent = `«${g.dire}»`;
    if (g.ultima) {
      sentito.textContent = T("Ho sentito: «%s» %s", g.ultima.sentito, g.ultima.ok ? "✓" : "✗");
      sentito.className = g.ultima.ok ? "ok" : "no";
    }
  } else if (g.fase === "compiti" || g.fase === "sveglie") {
    spiegazione.textContent = g.spiegazione || "";
  } else {
    spiegazione.textContent = g.riepilogo || "";
  }
  const finita = g.fase === "fine";
  document.getElementById("guida-ripeti").hidden = finita;
  document.getElementById("guida-ferma").hidden = finita;
  document.getElementById("guida-chiudi").hidden = !finita;
}

async function azioneGuida(azione) {
  try {
    const risposta = await fetch("/api/collaudo", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ azione }),
    });
    const dato = await risposta.json();
    if (dato.risposta) di(dato.risposta);
  } catch (errore) { /* riprovo al prossimo clic */ }
  aggiornaQuadro();
}
document.getElementById("guida-ripeti").addEventListener("click", () => azioneGuida("ripeti"));
document.getElementById("guida-ferma").addEventListener("click", () => azioneGuida("ferma"));
document.getElementById("guida-chiudi").addEventListener("click", () => azioneGuida("chiudi"));
document.getElementById("calibra").addEventListener("click", () => avviaCalibrazione());

async function avviaCalibrazione() {
  if (!sveglia) accendi(false); // per misurare serve il microfono acceso
  try {
    const risposta = await fetch("/api/collaudo", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ azione: "avvia" }),
    });
    const dato = await risposta.json();
    if (dato.risposta) {
      aggiungiMessaggio("lui", dato.risposta);
      di(dato.risposta);
    }
    eseguiComando(dato);
  } catch (errore) { /* riprovo al prossimo clic */ }
  aggiornaQuadro();
}

// ------------------------------------------- calibrazione guidata
// «Ciro, calibrati»: il server chiede di misurare il silenzio dopo aver parlato.
function eseguiComando(dato) {
  if (dato && dato.comando === "misura-silenzio") misuraSilenzio(Number(dato.secondi) || 10);
}

async function misuraSilenzio(secondi) {
  // aspetto che Ciro finisca di parlare (e la sua eco si spenga)
  while (inCorso || coda.length) await new Promise((r) => setTimeout(r, 200));
  await new Promise((r) => setTimeout(r, 600));
  misurando = [];
  stato.textContent = T("Misuro il silenzio…");
  for (contoSilenzio = secondi; contoSilenzio > 0; contoSilenzio--) {
    const testo = document.getElementById("guida-spiegazione");
    if (testo) testo.textContent = T("Resta in silenzio… %d", contoSilenzio);
    await new Promise((r) => setTimeout(r, 1000));
  }
  const campioni = misurando.slice().sort((a, b) => a - b);
  misurando = null;
  impostaFase(micAttivo ? "ascolto" : "pronto");
  if (!campioni.length) return;
  const medio = campioni.reduce((a, b) => a + b, 0) / campioni.length;
  const p95 = campioni[Math.min(campioni.length - 1, Math.floor(campioni.length * 0.95))];
  const massimo = campioni[campioni.length - 1];
  try {
    const risposta = await fetch("/api/collaudo", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tipo: "silenzio", medio, p95, massimo, eco: eco || null }),
    });
    const dato = await risposta.json();
    sogliaCalibrata = null; // la nuova arriva con il quadro
    aggiornaQuadro();
    if (dato.risposta) {
      aggiungiMessaggio("lui", dato.risposta);
      di(dato.risposta);
    }
  } catch (errore) {
    evento("errore-collaudo", errore && errore.message);
  }
}

// ------------------------------------------------- messaggi spinti da fuori
async function controllaMessaggi() {
  if (!sveglia) return; // se dorme restano in coda e li dice quando si sveglia
  try {
    const risposta = await fetch("/api/messaggi", { cache: "no-store" });
    if (!risposta.ok) return;
    const { messaggi, muto: zitto } = await risposta.json();
    muto = Boolean(zitto);
    for (const messaggio of messaggi) {
      if (!sveglia || deveTacere({ avviso: messaggio })) { // partito prima di «3 spiega», arrivato dopo
        rimettiAvvisi([{ primo: true, avviso: messaggio }]);
        continue;
      }
      segnalaAttivita();
      if (messaggio.operazione === "credenziali" && messaggio.domanda_id) {
        mostraCredenziale({ domanda_id: messaggio.domanda_id, progetto: messaggio.progetto,
                            testo: messaggio.testo, nome_credenziale: messaggio.nome_credenziale });
      }
      aggiungiMessaggio("lui", messaggio.testo, true);
      di(messaggio.testo, messaggio);
      eseguiComando(messaggio);
    }
  } catch (errore) {
    /* server non raggiungibile: riprovo al giro dopo */
  }
}

setInterval(controllaMessaggi, 1200);

// API per chi vuole comandare la faccia da fuori (pagina o console)
window.faccia = {
  di,
  parla: di,
  ascolta: accendiMicrofono,
  ferma: spegniMicrofono,
  accendi,
  spegni,
  fischia,
  quadro: aggiornaQuadro,
  richiamo: () => {
    ultimaAttivita = performance.now() - ATTESA_RICHIAMO - 1; // prova immediata
    controllaInattivita();
  },
  accesa: () => sveglia,
  stato: () => fase,
};
