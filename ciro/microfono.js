// Quale microfono usa Ciro (issue #111). Niente pagina qui dentro: cosi' si prova con node.
"use strict";

// microfoni finti delle app di riunione e dei cavi audio: non sentono nessuno
const MICROFONI_FINTI = /teams|zoom|webex|blackhole|soundflower|loopback|virtual|aggregat/i;

// cuffie Bluetooth: se il loro microfono e' aperto, macOS passa al profilo da telefonata
// (audio stretto in entrata e voce di Ciro a qualita' telefono in uscita), issue #191
const MICROFONI_BLUETOOTH = /bluetooth|airpods|beats|headset|hands-?free/i;
const eBluetooth = (d) => MICROFONI_BLUETOOTH.test((d && d.label) || "");

// ingressi: l'elenco di enumerateDevices(). Restituisce quello scelto dal Mac se e' vero,
// altrimenti il primo vero; null se non ce n'e' nessuno. Un microfono Bluetooth si usa
// solo se non ce n'e' un altro (webcam, USB, quello del Mac): la cuffia resta per ascoltare.
function scegliMicrofono(ingressi) {
  const audio = (ingressi || []).filter((d) => d.kind === "audioinput");
  const veri = audio.filter((d) => d.deviceId && d.deviceId !== "default" && d.deviceId !== "communications"
    && !MICROFONI_FINTI.test(d.label));
  const predefinito = audio.find((d) => d.deviceId === "default");   // «Default - AirPods Pro»
  const delMac = predefinito && veri.find((d) => d.label && predefinito.label.endsWith(d.label));
  const senzaBluetooth = veri.filter((d) => !eBluetooth(d));
  if (delMac && !eBluetooth(delMac)) return delMac;
  return senzaBluetooth[0] || delMac || veri[0] || null;
}

// Quanto forte devi parlare per interrompere Ciro mentre parla (#161): poco sopra la soglia con
// cui ti ascolta quando tace, perche' Chrome toglie gia' quasi tutta la sua voce dal microfono
// (eco misurata 0,000-0,003). Sale se la sua voce rientra forte dalle casse.
// sogliaAscolto: la soglia di quando tace (calibrata o 0,011, gia' alzata dal rumore di fondo).
function sogliaInterruzione(sogliaAscolto, eco, livelloVoce) {
  return Math.max((sogliaAscolto || 0.011) * 1.5, (eco || 0) * (livelloVoce || 0) * 1.8);
}

if (typeof module !== "undefined") module.exports = { scegliMicrofono, sogliaInterruzione, eBluetooth };
