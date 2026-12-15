# Demo video script — under 3 minutes

Target length **2:40**. Judges may stop at 3:00, so the live call must appear in the first
**10–15 seconds**. Record the phone screen (speaker on) and the terminal side by side, or a
phone-only shot with a small overlay of the log entry at the end.

Prepare before recording:

```bash
# record against the deployed instance (docs/DEPLOY-NOW.md), not a laptop:
#   https://<host>/healthz  must say ok:true and twilio_live:true
#   Twilio number -> Voice webhook -> https://<host>/twiml/inbound (POST)
# Local + ngrok also works for a one-off recording, but the free URL changes on restart.
```

Reset the demo database so the discrepancy ID is D-1: `rm -f var/skylog.db`.
Have the caller script open, not visible on screen. Set the phone to speaker, ring volume up.

---

## 0:00–0:10 — Hook (no setup talk)

**Shot:** phone in hand, already ringing, agent answers.

> **SkyLog:** "SkyLog, line operations. Tell me the tail number and whether this is a preflight,
> an in-flight discrepancy, or a maintenance question."

**On-screen text:** `One call. Hands-free preflight.`

Do not explain the product first. Let them hear it answer.

## 0:10–0:35 — Aircraft brief

> **Caller:** "N one two three alpha bravo, preflight."
>
> **SkyLog:** "N123AB, Cessna 172S Skyhawk. Airworthiness status is current, annual due
> 2027-03-14. Fuel is 35.5 gallons against a 24 gallon minimum. One deferred item on the MEL:
> landing light inoperative, day VFR only. Let's run the preflight walk-around. Answer out loud,
> and I'll read back anything critical."

**Cut to:** `data/fleet.json` or a small caption: `aircraft + MEL from tools, not from the prompt`.

## 0:35–1:15 — The walk-around, and a read-back

Show two items only; cut the rest.

> **SkyLog:** "Cabin. Are the airworthiness certificate, registration, and operating limitations
> on board? Say confirm with the item name when it's good."
>
> **Caller:** "Confirm documents, all three are on board."

Then the read-back refusal — this is the moment that should be in the video:

> **SkyLog:** "Fuel. Did you sump both tanks, and is the fuel clear of water and sediment?"
>
> **Caller:** "Yeah, it's fine."
>
> **SkyLog:** "For the log, say back: fuel sump confirmed. I need that read-back before I record it."
>
> **Caller:** "Confirm fuel sump, both tanks clear, no water."

Then five seconds that show it does not guess (optional but strong):

> **Caller:** "No, tires look good."
>
> **SkyLog:** "I heard both a no and an okay, and I log exactly what you say. Landing gear. Tires
> look good? Is it good, or is there a defect?"

**On-screen text:** `A contradiction is asked again, never recorded as a failure.`

**On-screen text:** `Critical items need a read-back — enforced in code.`

## 1:15–1:45 — A failure, an MEL, and an acknowledgement

Skip ahead (cut) to the lights item.

> **SkyLog:** "Exterior. Walk the lights: nav, strobe, and landing light, any of them out?"
>
> **Caller:** "No, the landing light is out."
>
> **SkyLog:** "Before I defer it I need you to acknowledge the dispatch condition out loud. Say
> acknowledged if that works for today's flight."
>
> **Caller:** "Acknowledged, day VFR works for today."

**Cut to:** the terminal — the terminal is the receipt:

```
sqlite3 var/skylog.db "select id, tail, mel_ref, severity, status from discrepancies;"
1|N123AB|MEL-33-41|normal|draft
```

## 1:45–2:05 — Closing summary and the SMS

> **SkyLog:** "Preflight is done. I filed D-1 as a draft for the duty mechanic. Operations has the
> summary by text. Nothing here is a maintenance sign-off. Fly safe."

**Shot:** the mechanic's phone receiving the SMS. Cut to the TwiML transfer behaviour only if you
show the critical scenario (below).

## 2:05–2:30 — The safety path (fast cut, second call)

> **Caller:** "N123AB, I'm airborne and I smell smoke."
>
> **SkyLog:** "Stop the checklist. If you are airborne, fly the aircraft first, and declare an
> emergency on one two one point five. … I am paging the duty mechanic now and I will stay on the
> line."

**On-screen text:** `Emergency overrides the checklist. The LLM is never consulted.`

## 2:30–2:45 — How it is built (one breath)

**Shot:** architecture diagram from `docs/ARCHITECTURE.md`, then `/metrics`.

> **Voiceover:** "Twilio Conversation Relay handles speech, turn-taking and interruptions. Our
> FastAPI agent runs a tool loop over the aircraft, MEL and log, with guardrails in code. If the
> LLM times out, a deterministic policy keeps the call working. 154 tests, no Twilio account
> needed."

**On-screen:** `github.com/[you]/skylog-voice` · `MIT` · `/metrics` first-token latency.

## 2:45–2:55 — Close

> **Voiceover:** "SkyLog Voice — the preflight that writes its own log entry."

---

## Recording checklist

- [ ] First live audio at 0:00–0:10 (no logo intro longer than 2 s)
- [ ] Real phone audio, not a laptop simulation
- [ ] At least one interruption shown live (talk over the agent; it stops)
- [ ] One read-back refusal, one MEL acknowledgement
- [ ] The SQLite row / SMS proving the write-up exists
- [ ] One contradictory answer ("no, tires look good") gets a clarifying question, not a verdict
- [ ] 3:00 hard limit; cut dead air, no loading screens
- [ ] No copyrighted music, no third-party trademarks in frame
- [ ] Upload to YouTube as **Public**, title "SkyLog Voice — hands-free preflight hotline (Twilio
      Voice AI Hackathon)"

## If the live call fails on the day

Record the offline path instead, and say so honestly:

```bash
python tools/simulate_call.py --scenario nominal
```

The script prints the same transcript over the real WebSocket protocol. Do not present a
simulated call as a PSTN call; label it on screen as "simulated call, real protocol".
