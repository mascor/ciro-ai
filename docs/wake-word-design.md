# «Ehi Ciro» recognised every time (M19)

Date: 18/12/2026. Scope approved by the user (option A).

## Why

Ciro answers only when called by name, so a missed «Ehi Ciro» makes him look deaf. Two days of
logs showed the name rarely transcribed correctly: Apple speech returned nothing for most short
captures and wrote the name as other words («Hero»). There was not enough labelled audio to know
which engine hears the name best, or how often normal talk would wake him.

## Decision

- **A (chosen):** guided training, learned variants, engine choice from the user's own
  recordings. Cheap, local, reversible.
- **B (later, if A is not enough):** a small dedicated wake-word detector trained on the same
  recordings. The recordings from A are its training data, so A comes first either way.

## Pieces

1. **Name training, «Ciro, impara il nome» (#182).** 20 calls in 4 conditions (close, across the
   room, quietly, name followed by a request), then 10 everyday phrases that must not wake him.
   One try per phrase: it is a measure. Each capture is transcribed as when Ciro waits for his
   name and saved with its label in `~/.config/faccia/collaudi/audio*/nome/` (never in the
   repository). Calls teach name variants as before (#39); a learned variant that a normal phrase
   also matches is forgotten. A call heard as nothing counts as missed.
2. **Name bench (#183).** Runs the saved recordings through every local engine and keeps the best
   one for waiting for the name.
3. **Wake path (#184).** Uses the bench choice (`motore_nome` in the voice profile; whisper large
   always last) and logs near misses as `nome-quasi` (distance and word count only, never text).
4. **Final test (#185).** «Ciro, prova il nome»: the 20 calls without learning anything (one try
   each), then 10 minutes of normal talk with the usual wake path: every call heard there is a
   false wake, counted and not opened as a conversation («Ciro, basta» still stops the test).
   The spoken result says whether the goal is reached; the report lists the false wakes.

## Done when

At least 19 calls out of 20 heard in the final test, and zero false wakes in 10 minutes of normal
conversation.
