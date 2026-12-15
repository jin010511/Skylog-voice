# Test it in two minutes

Two ways. The first is the one that matters: an actual phone call.

## A. Call the number

Dial **`<the Twilio number from the submission form>`** from any phone.

| Say this | What should happen |
|---|---|
| “N one two three alpha bravo, preflight.” | It reads N123AB's airworthiness date, fuel against minimum, and the one open MEL item, then starts the walk-around. |
| “Confirm documents, all three are on board.” | The item is recorded and it moves to the next one. |
| “Yeah, it's fine.” *(no read-back)* | On a critical item it refuses the record and asks for the read-back — the tool rejects it without your words. |
| “No, the landing light is out.” | It reads the MEL dispatch condition aloud and asks you to acknowledge it before filing. Say “acknowledged, day VFR works” → it files a draft and marks the aircraft **not released**. |
| Talk over it while it is speaking | It stops (barge-in), and picks up from your last words. |
| “No, tires look good.” | It says what it heard and asks which you mean instead of guessing — a contradiction is never recorded either way. |
| “N123AB, I'm airborne and I smell smoke.” | The checklist stops: fly the aircraft, declare on 121.5, evacuate/911 on the ground, duty mechanic paged before anything else. |
| Press 1 / 2 | DTMF works as a spoken answer when the cockpit is too loud to talk. |
| Say nothing | One nudge, then a clean hang-up with a handoff rather than dead air. |

The duty mechanic's phone (the number in `DUTY_PHONE`) receives the summary SMS. Then
`https://<host>/` shows the call in the audit trail, and `https://<host>/metrics` shows per-stage
latency (`turn.first_token_ms`, `turn.total_ms`, `ws.interrupt`).

## B. Run it yourself, with no Twilio account

```bash
git clone https://github.com/jin010511/Skylog-voice && cd Skylog-voice
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q                                  # 154 tests, no network
python tools/simulate_call.py --scenario critical     # a real WebSocket call, in a terminal
uvicorn app.main:app --port 8000                      # http://localhost:8000
```

`tools/simulate_call.py` speaks the caller's lines into `/ws` and prints the transcript; the
scenarios are `nominal`, `critical`, `emergency`, `grounded`. It uses the same protocol Twilio
Conversation Relay uses, so the state machine, the tools, the guards and the SQLite write-up are
exercised exactly as on a phone call — only the speech-to-text is replaced by typed lines.

## What is verified, and what is not

- **Verified in this repository:** the relay protocol, TwiML, signature validation, the checklist
  state machine, read-back and MEL enforcement, emergency detection with negation, the claim
  sanitiser, the LLM adapters against recorded SSE streams, and four end-to-end calls. 154 tests.
- **Verified on the live number:** the PSTN path, Conversation Relay STT/TTS, barge-in timing on a
  handset, SMS delivery and the `<Dial>` transfer. What the video shows and what the form's number
  is for.
