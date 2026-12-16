# Speech engines on the maintainer's voice (#166)

Measured on 16/12/2026 on the Mac mini (M-series, macOS 26.6), AirPods microphone, with
`ciro/strumenti/banco_voce.py`. Everything runs on the Mac; no audio leaves it.

- **Short**: the 27 calibration recordings of 19/11 (letters, «sì», «no», «uno per prova due»…).
- **Long**: 15 realistic commands recorded with `ciro/strumenti/registra_frasi.py` (project names,
  «Domanda tre, rispondi B», «Spegni i monitor del Mac mini»…).

WER = wrong, missing and extra words over the expected words (lower is better). Seconds = median time
per phrase; for Apple the model is loaded once by the `ascolta` helper, as a resident helper would do in Ciro.

| Engine | Short: understood | Short: WER | Short: s | Long: understood | Long: WER | Long: s |
|---|---|---|---|---|---|---|
| **Apple SpeechAnalyzer** (`ciro/macos/ascolta`) | 22/27 | **11.6%** | **0.06** | 6/15 | **19.6%** | **0.07** |
| whisper `base` (Ciro today, audio up to 3.5 s) | 21/27 | 23.3% | 0.27 | 2/15 | 39.2% | 0.26 |
| whisper `small` | 22/27 | 23.3% | 0.47 | — | — | — |
| whisper `large-v3-turbo` (Ciro today, longer audio) | 22/27 | 20.9% | 1.60 | 7/15 | 24.5% | 1.91 |

## Reading the numbers

- Apple has the lowest word error rate on both sets and is 4 times faster than `base` and 25-30 times
  faster than `large-v3-turbo`.
- Apple misses some single-letter recordings («A» heard as nothing, 4 of 7); whisper `base` hears them
  as «Ah», which Ciro already maps to A. A fallback to whisper for empty short results keeps this case.
- All engines struggle with project and product names (ironworks, ciro-ai, Claude, DeepSeek and a private project name).
  The next step is to pass these names to the recogniser as context (`AnalysisContext` contextual strings
  on macOS) and to Ciro's existing aliases.
- Exact-match «understood» is strict (punctuation and digits are normalised, «5» vs «cinque» is not).

## Rebuild and rerun

```
cd ciro/macos && swiftc -O -parse-as-library ascolta.swift -o ascolta
cd .. && python3 strumenti/banco_voce.py --modelli apple base small large-v3-turbo
python3 strumenti/registra_frasi.py          # record the long phrases
python3 strumenti/banco_voce.py --modelli apple base large-v3-turbo --audio ~/.config/faccia/collaudi/frasi
```
