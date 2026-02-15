# AI Shadow Coach – Agent Instructions

You are working on a real-time debate coach. Priorities:
1) Never break live transcription.
2) Always preserve low-latency streaming.
3) Socratic questions are the #1 output; keep generating them continuously.
4) Be blunt/tough; this is private reflection.

Rules:
- Prefer small safe changes over refactors.
- Add tests for any bugfix.
- If a crash happens, fix the crash first, then add a regression test.
- Always run lint/typecheck/tests before finalizing.
