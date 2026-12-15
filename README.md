# SkyLog Voice

**A hands-free preflight and discrepancy hotline for flight schools.**
Call a number, give the tail number, and walk the aircraft while an AI line-operations
assistant reads the checklist, records each answer, looks up MEL dispatch conditions, files a
discrepancy draft, and pages the duty mechanic — without the pilot touching a clipboard or a
screen. Built for the [Twilio Voice AI Hackathon](https://twilio.devpost.com/) (Track 1:
The Voice AI Agent).

```
Caller: "N one two three alpha bravo, preflight."
SkyLog: "N123AB, Cessna 172S Skyhawk. Airworthiness status is current, annual due 2027-03-14.
         Fuel is 35.5 gallons against a 24 gallon minimum. One deferred item on the MEL:
         landing light inoperative, day VFR only. Let's run the preflight walk-around."
...
SkyLog: "Before I defer it I need you to acknowledge the dispatch condition out loud."
Caller: "Acknowledged, day VFR works for today."
SkyLog: "Preflight is done. I filed D-1 as a draft for the duty mechanic. Operations has the
         summary by text. Nothing here is a maintenance sign-off. Fly safe."
```

## Why this exists

Preflight is the one part of a pilot's day that is still paper, gloves, and a flashlight.
Pilots run the walk-around one-handed, in wind and rain, and then have to find a pen. Line
operations, meanwhile, loses the information: which item failed, at which station, with what MEL
reference, and whether the aircraft can legally fly today.

A voice agent fits this better than an app, because both hands are already busy. But aviation
also punishes a chatty chatbot:

- Only a mechanic returns an aircraft to service. The agent must never imply otherwise.
- A critical item needs an explicit read-back before it is logged.
- An MEL deferral is only valid if the dispatch condition is read out and acknowledged.
- Smoke, fire, an engine failure or an injury outranks the checklist, every time.

SkyLog encodes those rules as code, not just as prompt text, and falls back to a deterministic
policy when the LLM is unavailable.

## How it works

```
PSTN caller
   │  (Twilio number)
   ▼
Twilio Conversation Relay  ── speech-to-text / text-to-speech / turn-taking / barge-in
   │  wss://<host>/ws   JSON: setup · prompt · interrupt · dtmf · error
   ▼
SkyLog (FastAPI)
   ├── CallSession        protocol, silence watchdog, reconnect, end-of-session handoff
   ├── AgentOrchestrator  tool loop, streaming sentences, emergency + claim guardrails
   ├── LLM backend        OpenAI / Anthropic / Gemini (streaming) or the offline policy
   └── Toolbox            lookup_aircraft · lookup_mel · start_checklist
                          record_checklist_item · create_discrepancy · send_ops_sms
                          get_weather_brief · escalate_to_duty · end_call
   │
   ├── SQLite audit trail (calls, turns, discrepancy drafts, SMS, latency metrics)
   └── Twilio REST (SMS to the duty mechanic, outbound call trigger)
```

- **Inbound**: `<Connect action="/twiml/action"><ConversationRelay url="wss://…/ws" …>` with
  `dtmfDetection`, `interruptible="any"`, `applicationReconnect="true"` and hints seeded with
  N-numbers and MEL vocabulary so Deepgram recognises "sump" and "squawk".
- **Landing page**: `GET /` is the judge's first screen — the number, the four steps, the safety
  rules, and this instance's recent calls read from SQLite.
- **Tools**: every answer that changes the record goes through a tool. `record_checklist_item`
  rejects a critical "pass" unless the caller's own words contain a read-back. `create_discrepancy`
  rejects an MEL deferral until the dispatch condition has been acknowledged.
- **Guardrails**: emergency phrases short-circuit the LLM entirely (with negation handling, so
  "no smoke" is not an emergency). Streamed sentences are scanned for claims like "cleared for
  flight" and replaced with a correction before they are spoken.
- **Resilience**: provider timeout → deterministic policy fallback; WebSocket drop →
  `applicationReconnect` plus a replayed question; silence → one nudge, then a clean hang-up;
  DTMF 1/2/9/0 works when the cockpit is too loud to talk.
- **Latency**: every stage is measured (`llm.first_token_ms`, `turn.first_token_ms`,
  `turn.total_ms`, `tool.*`, `ws.interrupt`) and exposed at `/metrics`. See
  [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the measured offline numbers.

## Deploy and test

- `docs/DEPLOY-NOW.md` — Render blueprint, the env vars, and the one setting (keep-awake) that
  decides whether a judge's call answers.
- `docs/TESTING.md` — the two-minute test: what to say on the phone, or the same call over the
  WebSocket with no account at all.
- `docs/architecture.png` — the call path as one picture (`tools/make_diagrams.py` rebuilds it).

## Run it in two minutes (no Twilio account, no API key)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q                      # 154 tests
python tools/simulate_call.py            # a full call over the real WebSocket protocol
```

`tools/simulate_call.py` speaks the caller's lines into `/ws`, prints the transcript, and
checks the outcomes in SQLite. Scenarios: `nominal`, `critical`, `emergency`, `grounded`.

Run the server:

```bash
cp .env.example .env
uvicorn app.main:app --reload --port 8000
# http://localhost:8000/          landing page
# http://localhost:8000/healthz   backend + wiring
# http://localhost:8000/metrics   latency percentiles
```

## Connect a real phone number

1. Create a free Twilio account (<https://www.twilio.com/try-twilio>) and request the $25
   hackathon promo code — Conversation Relay is **not** available on trial accounts.
2. Buy a voice-capable number, then point it at `https://<your-host>/twiml/inbound`
   (HTTP POST) under **Phone Numbers → Voice Configuration**.
3. Expose this app on HTTPS (`ngrok http 8000`, Fly.io, Render, Railway — a `Dockerfile` is
   included). Set `PUBLIC_BASE_URL=https://<your-host>`; the WebSocket URL is derived.
4. Fill in `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `DUTY_PHONE`.
5. Optional LLM: set `LLM_MODE=openai|anthropic|gemini` and `LLM_API_KEY`. Without a key the
   deterministic policy runs the same tools and the same checklist.

Deploy notes and the exact Twilio Console clicks are in
[docs/USER-ACTIONS.md](docs/USER-ACTIONS.md) (Korean, for the account owner) and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (English).

## Tests

```
154 passed in 0.60s
```

The suite runs without network access, Twilio credentials or an LLM key:

| File | Covers |
|---|---|
| `tests/test_twiml.py` | TwiML shape, secure `wss://`, attributes, escaping, transfer vs. hang-up |
| `tests/test_signature.py` | `X-Twilio-Signature` HMAC validation, tampering, disabled mode |
| `tests/test_checklist.py` | item order, critical blocking, readback flags, completion |
| `tests/test_guardrails.py` | emergency detection with negation, readback, claim sanitiser, chunker |
| `tests/test_tools.py` | every tool, failure paths, MEL acknowledgement, dry-run SMS |
| `tests/test_policy.py` | tail-number extraction (spoken/phonetic), verdict parsing |
| `tests/test_orchestrator.py` | tool loop, provider failure → policy, emergency, claim blocking |
| `tests/test_session.py` | setup, prompts, interrupt/barge-in, DTMF, silence, reconnect, end |
| `tests/test_llm_clients.py` | OpenAI + Anthropic SSE parsing, timeouts, factory selection |
| `tests/test_api.py` | webhooks, signature rejection, outbound trigger, metrics |
| `tests/test_simulation.py` | four end-to-end calls over a real WebSocket |
| `tests/test_latency.py` | first-token metrics and percentiles |
| `tests/test_landing.py` | judge-facing page: number, safety promises, real audit trail |

## What is verified, and what is not

**Verified locally (this repository, offline):** protocol handling, TwiML, signatures, the tool
and checklist logic, guardrails, the LLM adapters against recorded SSE streams, and four
end-to-end simulated calls. All 154 tests pass.

**Not verified here (needs a Twilio account and a public host):** an actual PSTN call, real
Conversation Relay STT/TTS behaviour and barge-in timing on a handset, real SMS delivery, and a
live LLM call paid for by a real key. Those steps are listed in `docs/USER-ACTIONS.md`; nothing
in this repository claims they have been done.

## Safety and limits

- The agent is a **recorder**, not a release authority. It never says the aircraft is airworthy
  or cleared, and every summary ends by calling the entry a draft for the duty mechanic.
- Data is fixture aircraft (`data/fleet.json`, `data/mel.json`) for the demo. A real deployment
  would point `FleetService`/`MelService` at the operator's maintenance system; the interfaces
  are already isolated for that.
- This is a hackathon prototype: no authentication on `/call`, SQLite storage, single process.
  Before real use: add auth, move to Postgres, add per-tail access control, and review with the
  operator's chief inspector.

## License

MIT — see [LICENSE](LICENSE).
