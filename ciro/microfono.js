// Quale microfono usa Ciro (issue #111). Niente pagina qui dentro: cosi' si prova con node.
"use strict";

// microfoni finti delle app di riunione e dei cavi audio: non sentono nessuno
const MICROFONI_FINTI = /teams|zoom|webex|blackhole|soundflower|loopback|virtual|aggregat/i;

// ingressi: l'elenco di enumerateDevices(). Restituisce quello scelto dal Mac se e' vero,
// altrimenti il primo vero; null se non ce n'e' nessuno.
function scegliMicrofono(ingressi) {
  const audio = (ingressi || []).filter((d) => d.kind === "audioinput");
  const veri = audio.filter((d) => d.deviceId && d.deviceId !== "default" && d.deviceId !== "communications"
    && !MICROFONI_FINTI.test(d.label));
  const predefinito = audio.find((d) => d.deviceId === "default");   // «Default - AirPods Pro»
  const delMac = predefinito && veri.find((d) => d.label && predefinito.label.endsWith(d.label));
  return delMac || veri[0] || null;
}

if (typeof module !== "undefined") module.exports = { scegliMicrofono };
