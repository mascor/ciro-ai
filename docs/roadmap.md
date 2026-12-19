# Roadmap: planned, not started

On 2026-12-17 the maintainer reduced the open milestones to the work in progress
(M17 and M18). Both were completed the same day; the maintainer's spoken check of
them is one final round, tracked in the daily manual check (#45). The milestones below were never started: they are closed and
their issues closed as «not planned». Each one can be reopened, with a new
approved milestone of at most 6 issues, when the maintainer decides to do it.
The last section is only an idea, without issues.

## Away from the desk: tablet and MacBook Air (was M2)
- #2 Design note on safe access to the Mac from the tablet (VPN or tunnel, authentication).
- #9 Send the tablet microphone audio to the Mac transcription.
- #10 Play Ciro's voice on the tablet, one page speaking at a time.
- #11 End-to-end voice answer from the tablet.

## Server agents (was M3)
- #4 Design note: transport, authentication, link down.
- #12 A remote agent asks a question that appears in «Ti aspettano».
- #13 The answer reaches the remote agent.
- #14 Sensitive operations stay confirmed on the server.

## Open to others (was M4)
- #16 First-run guide: calibration and Chrome extension.

## 3D Ciro (was M5)
- #18 Prepare the avatar (export and Blender script).
- #3 three.js vendored and the avatar loaded in the page.
- #19 Desk scene and lights.
- #20 Monitors show the live session states.
- #21 Mouth and gestures follow the real voice events.
- #22 Performance check.

Design: [ciro-3d-design.md](ciro-3d-design.md).

## Portable core (was M10)
- #90 Linux: secrets, notifications, autostart and install script.
- #91 Windows: secrets, notifications, autostart and install notes.

Design: [portability.md](portability.md).

## Session start and end commands (idea, no milestone yet)
Two generic Claude Code skills, each scoped to one session:
- `/end` goes through the open questions one at a time, asks before stopping
  anything still running (background or delegated tasks) and writes a short
  handoff file: waiting for the user, done, pending, learned. No secrets.
- `/start` reads that file at the start of the next session, re-checks the real
  state and asks the first open question.

A private version is already in use by the maintainer; a public one would need
configurable paths and no personal data.
