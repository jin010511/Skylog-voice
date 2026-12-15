# Deploy in 15 minutes (Render, no card)

The submission needs a **public HTTPS URL that accepts a WebSocket**. This is the shortest path
that works from a phone with no computer.

## 1. One-time: put this repo on GitHub

Already done for the current repo: `https://github.com/jin010511/Skylog-voice` (public, MIT in About).

## 2. Create the service

1. <https://render.com> → **Get Started** → *Sign in with GitHub* (no card for the free plan).
2. **New → Blueprint** → pick the `Skylog-voice` repository → **Apply**.
   `render.yaml` in the repo already declares the Docker service, the health check, and the env var
   names, so nothing else to configure.
3. Wait for the first build (~3–4 minutes). Note the URL:
   `https://<service-name>.onrender.com`.

## 3. Fill the environment

Render → the service → **Environment**:

| Key | Value |
|---|---|
| `PUBLIC_BASE_URL` | `https://<service-name>.onrender.com` |
| `TWILIO_ACCOUNT_SID` | `AC…` from the Twilio Console |
| `TWILIO_AUTH_TOKEN` | from the Twilio Console |
| `TWILIO_FROM_NUMBER` | the number you bought, `+1…` |
| `DUTY_PHONE` | your own mobile, `+82…` — the summary SMS lands here |
| `VALIDATE_SIGNATURES` | `true` |
| `LLM_MODE` | `offline` (works with no key; `openai` needs `LLM_API_KEY`) |

Save → Render redeploys. Check `https://<host>/healthz` returns `"ok": true` and
`"twilio_live": true`.

## 4. Point the Twilio number at it

Twilio Console → **Phone Numbers → Manage → Active numbers → (your number)** →
**Voice Configuration → A call comes in**:

- Webhook: `https://<host>/twiml/inbound`
- HTTP: **POST**

Save. Then call the number from your phone and say *“N one two three alpha bravo, preflight.”*

## 5. Keep it awake during judging

**This is the one setting that can silently cost the prize.** Render's free plan sleeps after
15 minutes of inactivity; a judge dialling a sleeping instance hears a failure while it cold-starts
(~30–60 s), or Twilio's webhook times out.

Pick one before you submit:

- **Paid instance** ($7/month, Starter) — no sleep. Simplest and what the rules' "available free of
  charge until the Judging Period ends" is really about.
- **Keep-alive ping** (free): <https://cron-job.org> or UptimeRobot, HTTP GET on
  `https://<host>/healthz` every 10 minutes, starting now and running until **2027-02-16** (end of
  judging).

`/healthz` is deliberately cheap (no database writes), so a 10-minute ping costs nothing.

## Notes

- SQLite lives inside the container. A redeploy wipes `var/skylog.db` — the audit trail the demo
  shows is per-instance, which is fine for judging. Add a Render disk if you want it to persist.
- `/call` has no authentication: it can place a Twilio call to any number. Keep the URL unlisted,
  and take the service down after judging.
- Free plan + `render.yaml` means the same blueprint also works on Fly.io/Railway with the included
  `Dockerfile`, if Render is unavailable.
