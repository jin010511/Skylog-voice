# Architecture

## The call path

```
 Caller (PSTN)
   │
   ▼
 Twilio number ──► /twiml/inbound ──► <Connect action="/twiml/action">
                                          <ConversationRelay url="wss://host/ws" …>
   │
   ▼  (Twilio runs STT, TTS, turn detection, barge-in)
 wss://host/ws  ⇄  CallSession  ⇄  AgentOrchestrator  ⇄  LLM backend
                        │                  │
                        │                  └── Toolbox ──► fleet / MEL / weather fixtures
                        │                                   SQLite (discrepancies, SMS)
                        └── SQLite (calls, turns, metrics)
   │
   ▼  on end: {"type":"end","handoffData":{…}} ──► /twiml/action ──► <Dial> duty mechanic
```

## Files

| Path | Responsibility |
|---|---|
| `app/main.py` | FastAPI app: TwiML webhooks, `/ws` relay socket, `/call` trigger, `/healthz`, `/metrics` |
| `app/session.py` | One call: protocol dispatch, talk-cycle closing, interrupt, DTMF, silence, reconnect, end |
| `app/orchestrator.py` | Agent loop, streaming sentence guardrails, emergency branch, tool execution, handoff |
| `app/llm/` | `openai_compat`, `anthropic_backend`, `policy` (offline), `factory` |
| `app/tools/registry.py` | Tool schemas + handlers; read-back and MEL-ack enforcement |
| `app/agent/checklist.py` | Checklist state machine (criticality, ordering, blocking) |
| `app/agent/guardrails.py` | Emergency detection, read-back validation, claim sanitiser, sentence chunker |
| `app/agent/persona.py` | System prompt + per-turn context note |
| `app/services.py` | Fleet, MEL and weather services (fixture-backed, swappable) |
| `app/notify.py` | SMS via Twilio REST, or dry-run row in SQLite |
| `app/store.py` | SQLite schema and queries (calls, turns, discrepancies, notifications, metrics) |
| `app/twiml.py`, `app/signature.py` | TwiML builders, `X-Twilio-Signature` validation |
| `data/*.json` | Demo fleet, MEL, checklist, weather |

## Conversation Relay messages we handle

| Inbound | Meaning | Our behaviour |
|---|---|---|
| `setup` | Socket opened; `customParameters`, `connectionType` | Create the call row; on `reconnect`, replay the last question |
| `prompt` | Caller utterance (`last: true`) | Start a turn; spawn a task so `interrupt` can still arrive |
| `interrupt` | Caller spoke over TTS (`utteranceUntilInterrupt`) | Cancel the in-flight generation, record the metric |
| `dtmf` | Keypress | Map 1/2/9/0 to a spoken answer |
| `error` | Protocol error (e.g. 64107) | Log with the description; keep the call alive |

| Outbound | When |
|---|---|
| `{"type":"text","token":…,"last":false}` | Per safe sentence chunk |
| `{"type":"text","token":" ","last":true}` | Close every talk cycle, even on an empty reply |
| `{"type":"end","handoffData":{…}}` | Closing; Twilio then requests the `action` URL |

## The tool loop

1. User text is appended to history.
2. Emergency pre-check runs **before** the model is called.
3. The backend streams text and tool calls. Text is buffered per sentence, sanitised, then spoken.
4. If tool calls came back, they execute in order; the results are appended as `tool` messages and
   the model is called again (max `LLM_MAX_ROUNDS`, default 6).
5. When the model returns text with no tool calls, the turn ends with a `last: true` token.

## Safety rules and where they live

| Rule | Implementation | Test |
|---|---|---|
| Never clear an aircraft | `sanitize_claims` on every streamed sentence; system prompt | `test_blocks_clearance_language` |
| Critical item needs read-back | `record_checklist_item` returns `readback_required` instead of recording | `test_record_requires_readback_on_critical_item` |
| MEL deferral needs acknowledgement | `create_discrepancy` refuses `mel_ref` without `acknowledged_condition` | `test_discrepancy_requires_mel_acknowledgement` |
| Emergency outranks checklist | `detect_emergency` short-circuit + page + transfer, LLM never called | `test_emergency_short_circuits_backend` |
| Unknown aircraft is not guessed | tool returns `found:false` + known tails; policy asks again | `test_unknown_tail_lists_fleet` |
| Provider failure does not drop the call | policy fallback in the orchestrator | `test_backend_failure_falls_back_to_policy` |

## Failure behaviour

| Failure | Behaviour |
|---|---|
| LLM timeout (`LLM_TIMEOUT_S`, default 2.5 s) | One round fails → policy takes over for that turn; `llm.failover` metric |
| Tool exception | Tool returns `ok:false`; the agent offers the duty mechanic; call continues |
| WebSocket drop | `applicationReconnect="true"`; on `reconnect` setup the last question is replayed |
| Caller silent | One nudge after `SILENCE_TIMEOUT_S`, then a clean end with `reason: "no_response"` |
| Twilio `error` frame | Logged with description; no crash |

## Data model (SQLite)

- `calls(session_id, call_sid, tail, direction, started_at, ended_at, outcome, handoff)`
- `turns(session_id, role, text, created_at, meta)` — caller, assistant, system events
- `discrepancies(session_id, tail, ata, title, description, severity, mel_ref, status, created_at)`
- `notifications(session_id, to_number, body, status, provider_sid, created_at)`
- `metrics(session_id, name, value, created_at)`

`status` of a discrepancy is always `draft`: the agent files, a human signs.

## Measured latency (offline policy, local machine)

From `metrics` after `python tools/simulate_call.py --scenario nominal`:

| Metric | Value |
|---|---|
| `turn.first_token_ms` | 57–65 ms |
| `llm.first_token_ms` (policy round) | 0.2–0.4 ms |
| `turn.total_ms` | 124–193 ms per turn |
| `llm.round_ms` | 18–41 ms when tools run |

The LLM path adds provider round-trip; `/metrics` reports `llm.first_token_ms` so the number in
the demo video is the measured one, not an estimate. On Twilio, total caller-perceived latency
also includes STT endpointing (`speechTimeout`) and TTS start-up.

## Configuration

See `.env.example`. The important switches:

- `PUBLIC_BASE_URL` — derives `wss://` and the action URL. Must be the public HTTPS host.
- `VALIDATE_SIGNATURES` — turn on once the URL is stable; requires `TWILIO_AUTH_TOKEN`.
- `LLM_MODE` — `offline` (default), `openai`, `anthropic`, `gemini`.
- `DUTY_PHONE` — where SMS goes and where an escalation transfers.
- `STORE_PATH` — SQLite file (`var/skylog.db`).

## Deployment

`Dockerfile` builds a single uvicorn process. Any HTTPS host works (Fly.io, Render, Railway, a
VPS behind Caddy). Requirements:

1. Public HTTPS (Twilio requires TLS for webhooks; the relay URL must be `wss://`).
2. The host must allow WebSocket upgrades — avoid serverless platforms that buffer responses.
3. Persistent disk for `var/skylog.db` if you want the audit trail to survive deploys.

## Scaling notes (post-hackathon)

- Sessions are in-memory; move them to Redis and key by `callSid` for multi-instance.
- Swap SQLite for Postgres; keep `Store` as the interface.
- Add auth to `/call` (a signed token per judge) before making it public.
- Add a per-tail access check before exposing real fleet data.
