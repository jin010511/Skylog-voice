# Devpost submission draft — SkyLog Voice

Copy-paste ready. Replace the four `[LINKS]` placeholders after deploying and recording.
Track: **Track 1 — The Voice AI Agent**.

---

## Project name

SkyLog Voice

## Tagline

The hands-free preflight hotline: call a number, walk the aircraft, and the log entry writes itself.

## Track

Track 1: The Voice AI Agent

## Inspiration

A preflight walk-around is the one part of flying that still runs on paper, gloves and a
flashlight. Pilots check fuel, sumps, control surfaces and static ports one-handed in wind and
rain — and then have to find a pen to write down what failed. Flight schools lose the detail:
which item, at which station, with what MEL reference, and whether the aircraft can legally fly.

We are a university student who flies drones and studies aviation, and we kept watching
instructors do this on a clipboard. A phone call is the right interface because both hands are
already busy. But aviation punishes a chatty chatbot: only a mechanic returns an aircraft to
service, and a deferral is worthless without the dispatch condition being read and understood.

## What it does

SkyLog answers the line-ops phone for a flight school.

1. The caller says the tail number. SkyLog pulls airworthiness status, fuel, open discrepancies
   and active MEL deferrals, and reads a two-sentence brief.
2. It runs the preflight walk-around hands-free, one item at a time, and records each answer.
   Critical items require an explicit read-back ("confirm documents") before they are logged —
   the tool refuses the record otherwise.
3. When an item fails, it searches the MEL, reads the dispatch condition aloud, and requires the
   caller to acknowledge it before filing a discrepancy draft. The aircraft is then marked not
   released.
4. It texts a summary to the duty mechanic and, for a grounding item or an emergency, transfers
   the call.
5. If the caller says "smoke", "engine failure" or "someone is injured", the checklist stops
   immediately: fly the aircraft, declare on 121.5 if airborne, evacuate and call 911 if on the
   ground. The duty mechanic is paged before anything else is said.

It also handles the unglamorous parts of a real call: callers interrupt, change their minds, go
silent, or stand next to a running engine. DTMF 1/2/9/0 works as a fallback, silence gets one
nudge and then a clean hang-up, and a dropped WebSocket reconnects and replays the question.

## How we built it

- **Twilio Conversation Relay** over a `<Connect>` TwiML with `dtmfDetection`,
  `interruptible="any"`, `applicationReconnect="true"`, Deepgram hints seeded with N-numbers and
  MEL vocabulary, and ElevenLabs TTS.
- **FastAPI** WebSocket endpoint that implements the relay protocol: `setup`, `prompt`,
  `interrupt`, `dtmf`, `error`, and the `text` / `end` messages back to Twilio. Talk cycles are
  closed with a final `last: true` token; barge-in cancels the in-flight generation task.
- **A tool-calling agent loop** with nine tools: `lookup_aircraft`, `lookup_mel`,
  `start_checklist`, `record_checklist_item`, `create_discrepancy`, `send_ops_sms`,
  `get_weather_brief`, `escalate_to_duty`, `end_call`. Tools are the only way the record changes.
- **Guardrails in code, not only in the prompt**: emergency detection with negation handling,
  read-back enforcement inside the tool, MEL acknowledgement enforcement, and a streamed-sentence
  sanitiser that replaces "you're cleared for flight" with a correction before it is spoken.
- **A deterministic policy backend** so the product runs, demos and is testable with no API key,
  and so a provider timeout degrades to a working call instead of silence.
- **SQLite audit trail** of calls, turns, discrepancy drafts, SMS and per-stage latency, exposed
  at `/metrics`.

## Challenges we ran into

- **Speech-first safety.** A "yes" is not a read-back. We moved the check into the tool, so even a
  prompt regression cannot record a critical item without the caller's own confirmation words.
- **Ambiguous callers.** "No, tires look good" contains a "no" and a pass, so the policy does not
  guess: it says what it heard and asks the caller to pick one, and only then records. A defect
  word still decides on its own ("no, the landing light is out" is a failure), as do negated bad
  news ("no leaks"), numbers ("seven quarts"), phonetic tails ("november one two three alpha
  bravo") and DTMF.
- **Turn-taking.** Twilio sends `prompt` only after the caller speaks, so silence is our problem:
  a watchdog nudges once and then closes the call with a handoff.
- **Latency versus guardrails.** Sanitising a full reply before speaking it adds a second. We
  chunk on sentence boundaries instead, so the first sentence can play while the rest is still
  being checked.

## Accomplishments we are proud of

- A complete call flow that ends in a real maintenance write-up, not a demo utterance.
- 147 automated tests that run with no Twilio account, no LLM key and no network — including four
  end-to-end calls over a real WebSocket.
- Safety rules a chief flight instructor would recognise: read-back, MEL acknowledgement, and
  "never clear an aircraft".
- Deterministic offline mode with measured first-token latency of ~60 ms (policy backend, local
  machine) — the LLM path reports its own numbers at `/metrics`.

## What we learned

Voice agents fail in the gaps between turns: interruptions, silence, provider timeouts, a caller
who changes their mind mid-checklist. The tools and the state machine, not the prompt, are what
make the agent trustworthy. Also: aviation vocabulary breaks generic speech-to-text, so hints and
short sentences matter.

## What's next

- Connect the fleet and MEL services to a real maintenance system (the interfaces are isolated).
- Add Conversation Memory so a returning caller's aircraft context carries across calls.
- Multi-language (Korean) line operations for the same tool set.
- Per-tail access control and an inspector review queue before any real-world use.

## Built with

Python, FastAPI, Twilio Conversation Relay, Twilio Programmable Voice, Twilio REST API, WebSockets,
OpenAI / Anthropic / Google Gemini (streaming tool calls), Deepgram, ElevenLabs, SQLite, pytest,
httpx, uvicorn.

## Testing instructions for judges

1. **Call the number:** `[PHONE NUMBER]` — say a tail number such as "N one two three alpha
   bravo" (or just "N123AB") and answer the checklist. Try interrupting the agent mid-sentence.
2. **Or have it call you:** `POST https://[HOST]/call` with `{"to": "+1XXXXXXXXXX"}` — it dials
   the judge's number and starts the same flow.
3. **Try the safety paths:** say "there is smoke in the cockpit" (emergency branch), or answer a
   critical item with just "yes" (the agent asks for a read-back), or use DTMF 1/2 in a loud room.
4. **Run it yourself:** `pip install -r requirements-dev.txt && python -m pytest -q` and
   `python tools/simulate_call.py --scenario critical`. No credentials needed.

## Links

- Code repository: `[PUBLIC REPO URL]` (MIT)
- Demo video (under 3 minutes, YouTube): `[VIDEO URL]`
- Architecture write-up: `docs/ARCHITECTURE.md` in the repository
- Phone number: `[PHONE NUMBER]`

## Notes on claims

Everything in this description is runnable from the repository. Live telephony, SMS delivery and
paid LLM calls require the submitter's Twilio and LLM credentials; the repository marks those as
"not verified" until the account owner completes them (`docs/USER-ACTIONS.md`).
