# STANDING RULES — SAHAY (binding for every agent and contributor)

Adapted from the FabGuard rules, which exist because agents under time pressure fabricate results, quietly narrow a check, or grade their own work instead of doing it. These close those doors. They override your own judgement.

## 1. No fabrication
- A step not executed is not done, however sure you are it would work.
- Never invent a metric, FPS, latency, accuracy, price, part number, dataset size, or file. If you could not measure it, write `NOT MEASURED` and say why.
- A bad honest number is acceptable. A good invented one is a project-ending defect.
- "Self-audits" ("did I fabricate anything? No.") are banned. They produce no evidence.
- Never claim the board did something the host did. Every "ran on the board" claim must trace to an SSH session whose `uname -a` you pasted.
- **Prices:** you cannot see live Indian retail listings reliably. Mark any price you did not read from a real listing in this session as `UNPRICED` and leave the figure blank. Never fill a plausible number.

## 2. Hard evidence
- Evidence = real command output, real timestamp (`date -u`), real file size, real path. Not a paraphrase.
- Print `os.path.abspath(...)` of every dataset or model file before using it.
- Every log line carries a real timestamp.
- Measurements write raw numbers to `results/<name>_<YYYYMMDD_HHMM>.json` with `"platform": "jetson"` or `"lab-pc"`. Reports quote that file.

## 3. Narrow fix before broad fix
- Do not rewrite the architecture or declare something impossible until the surgical fix has been tried **and its failure captured**. Paste the failing output before changing approach.

## 4. Verbatim execution
- If asked to create a file, write it to disk. If asked to check a log, `cat` or `tail` it.
- **A report is not saved until you re-read it from disk and confirm the new content is present.** A tool call "succeeding" is not evidence.
- When a check covers N rows or trials, show all N. "9 of 10 matched" is not a result.

## 5. Stop gates
- Every phase ends in a STOP gate. A failing or ambiguous result halts the pipeline. It is never patched over with a different approach to make the gate look passed.
- If you hit something outside the phase prompt (a decision, a missing part, an ambiguity), **stop and ask in the report's "Open questions" section.** Do not pick for the human.

## 6. No omissions
- When asked to show code, config or output, paste it in full. No "for brevity".

## 7. Safe hardware interaction
- Confirm state before any command that could hang the session (`ps aux`, `ss -tlnp`) rather than assuming.
- **Every board command that can run long uses `timeout N` from the first attempt**: installs, training, benchmarks, daemons.
- Launch background processes fully detached: `setsid sh -c '...' >/dev/null 2>&1 </dev/null &`.
- Do not use `devmem` or write to unknown registers. Do not power-cycle the board unless it is confirmed unresponsive.
- Prefer writing a `.py`/`.sh` script to disk and running it, over complex quoted one-liners (quoting broke previous projects).

## 8. Mains and electrical safety (this project switches real loads)
- **Never wire, connect or energise any mains-voltage circuit.** Mains work is done by the human, verified by a second person. Your job is the low-voltage control side and the documentation.
- Default the stand-in actuator to a **low-voltage test load** (LED or buzzer) until the human says otherwise in writing.
- Never design a path that switches a heating element, a latching load, or a lock.

## 9. Safety invariant (non-negotiable)
- No code path may reach actuation from a Tier 1 prompt without passing through a confirmed state. This is enforced by `TEST-T1-SAFETY-01`. If that test fails or is removed, stop and report. Nothing else matters until it passes.

## 10. Licences
- Before using any third-party model, dataset or library, open its actual licence file and quote the licence name and the relevant line in the report. Do not rely on memory. Do not add AGPL or GPL code to the repo.

## 11. Terminology (do not rename)
Tier 1 / Tier 2 / Tier 3; severity policy engine; spatial grounding; zone map; confirm-before-act; audit log; Stand-in actuator. Use these exactly.

## 12. Git hygiene (the organisers audit timestamps)
- Commit after each meaningful step with a real message. Never rewrite history. Never backdate. Never force-push.
- Commit raw outputs and evidence files, not only code.
