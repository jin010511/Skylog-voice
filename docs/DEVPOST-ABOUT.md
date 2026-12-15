## Inspiration

A preflight walk-around is the one part of flying that still runs on paper, gloves and a flashlight. Pilots check fuel, sumps, control surfaces and static ports one-handed in wind and rain — and then have to find a pen to write down what failed. Flight schools lose the detail: which item, at which station, with what MEL reference, and whether the aircraft can legally fly.

We are a university student who flies drones and studies aviation, and we kept watching instructors do this on a clipboard. A phone call is the right interface because both hands are already busy. But aviation punishes a chatty chatbot: only a mechanic returns an aircraft to service, and a deferral is worthless without the dispatch condition being read and understood.

## What it does

SkyLog answers the line-ops phone for a flight school.

1. The caller says the tail number. SkyLog pulls airworthiness status, fuel, open discrepancies and active MEL deferrals from its tools and reads a two-sentence brief.
2. It runs the preflight walk-around hands-free, one item at a time, and records each answer. Critical items require an explicit read-back ("confirm documents") — the tool refuses the record otherwise.
3. When an item fails, it searches the MEL, reads the dispatch condition aloud, and requires the caller to acknowledge it before filing a discrepancy draft. The aircraft is then marked not released.
4. It texts a summary to the duty mechanic and, for a grounding item or an emergency, transfers the call.
5. If the caller says "smoke", "engine failure" or "someone is injured", the checklist stops immediately: fly the aircraft, declare on 121.5 if airborne, evacuate and call 911 if on the ground. The duty mechanic is paged before anything else is said.

It also handles the unglamorous parts of a real call: callers interrupt, change their minds, go silent, or stand next to a running engine. DTMF 1/2/9/0 works as a fallback, silence gets one nudge and then a clean hang-up, and a dropped WebSocket reconnects and replays the question. A contradictory answer ("no, tires look good") is never guessed into a verdict — it says what it heard and asks.

## How we built it

- **Twilio Conversation Relay** over `<Connect>` TwiML with `dtmfDetection`, `interruptible="any"`, `applicationReconnect="true"`, Deepgram hints seeded with N-numbers and MEL vocabulary, and ElevenLabs TTS.
- **FastAPI** WebSocket endpoint implementing the relay protocol: `setup`, `prompt`, `interrupt`, `dtmf`, `error`, and the `text` / `end` messages back to Twilio. Every talk cycle closes with a final `last: true`; barge-in cancels the in-flight generation task.
- **A tool-calling agent loop** with nine tools: `lookup_aircraft`, `lookup_mel`, `start_checklist`, `record_checklist_item`, `create_discrepancy`, `send_ops_sms`, `get_weather_brief`, `escalate_to_duty`, `end_call`. Tools are the only way the record changes.
- **Guardrails in code, not only in the prompt**: emergency detection with negation handling, read-back enforcement inside the tool, MEL acknowledgement enforcement, and a streamed-sentence sanitiser that replaces "you're cleared for flight" before it is spoken.
- **A deterministic policy backend** so the product runs, demos and is testable with no API key, and so a provider timeout degrades to a working call instead of silence.
- **SQLite audit trail** of calls, turns, discrepancy drafts, SMS and per-stage latency, shown on the landing page and at `/metrics`.

## Challenges we ran into

- **Speech-first safety.** A "yes" is not a read-back. We moved the check into the tool, so even a prompt regression cannot record a critical item without the caller's own confirmation words.
- **Ambiguous callers.** "No, tires look good" contains a "no" and a pass, so the agent does not guess: it repeats what it heard and asks. A defect word still decides on its own ("no, the landing light is out" is a failure).
- **Turn-taking.** Twilio sends `prompt` only after the caller speaks, so silence is our problem: a watchdog nudges once and then closes the call with a handoff.
- **Latency versus guardrails.** Sanitising a full reply adds a second, so we chunk on sentence boundaries and let the first sentence play while the rest is still being checked.

## Accomplishments we are proud of

- A complete call flow that ends in a real maintenance write-up, not a demo utterance.
- 154 automated tests that run with no Twilio account, no LLM key and no network — including four end-to-end calls over a real WebSocket.
- Safety rules a chief flight instructor would recognise: read-back, MEL acknowledgement, and "never clear an aircraft".

## What we learned

Voice agents fail in the gaps between turns: interruptions, silence, provider timeouts, a caller who changes their mind mid-checklist. The tools and the state machine, not the prompt, are what make the agent trustworthy. Aviation vocabulary also breaks generic speech-to-text, so hints and short sentences matter.

## What's next

- Connect the fleet and MEL services to a real maintenance system (the interfaces are isolated for it).
- Conversation Memory so a returning caller's aircraft context carries across calls.
- Korean line operations on the same tool set.
- Per-tail access control and an inspector review queue before any real-world use.

## Testing instructions for judges

Call the number in the "Try it out" field and say "N one two three alpha bravo, preflight". Then answer the checklist: try interrupting, try answering a critical item with just "yes" (it asks for a read-back), and try "there is smoke in the cockpit" (emergency branch). Or run it yourself with no account: `pip install -r requirements-dev.txt && python -m pytest -q` and `python tools/simulate_call.py --scenario critical`.

`docs/TESTING.md` in the repository is a two-minute script of what to say and what should happen.

## What is verified, and what is not

Everything described here runs from the repository. The live phone call, SMS delivery and paid LLM calls need the submitter's Twilio and LLM credentials; the repository and `docs/USER-ACTIONS.md` mark those as "not verified" until the account owner completes them, and the demo aircraft and MEL data are fixtures, not a real operator's records.
