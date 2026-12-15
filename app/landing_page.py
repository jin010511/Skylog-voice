"""Judge-facing landing page: what it is, how to call it, and this instance's audit trail."""

from __future__ import annotations

import html
from typing import Any

from .config import Settings


def _landing_page(settings: Settings, calls: list[dict[str, Any]] | None = None) -> str:
    number = settings.twilio_from_number or "(Twilio number not configured yet)"
    backend = "deterministic policy (no API key needed)" if settings.llm_mode == "offline" else settings.llm_mode
    calls = calls or []
    rows = "".join(
        f"<tr><td>{html.escape(str(c.get('tail') or '—'))}</td>"
        f"<td>{html.escape(str(c.get('outcome') or 'in progress'))}</td>"
        f"<td>{c.get('answers') or 0}</td>"
        f"<td>{c.get('discrepancies') or 0}</td>"
        f"<td>{c.get('notifications') or 0}</td></tr>"
        for c in calls
    )
    table = (
        "<table><thead><tr><th>Tail</th><th>Ended as</th><th>Answers</th><th>Drafts</th><th>Texts</th></tr></thead>"
        f"<tbody>{rows}</tbody></table>"
        if calls
        else "<p class=\"muted\">No calls yet on this instance. Call the number, or run "
        "<code>python tools/simulate_call.py</code> and reload.</p>"
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(settings.app_name)} — hands-free preflight hotline</title>
<style>
  :root {{ --ink:#0f172a; --muted:#5b6478; --line:#e3e7ee; --accent:#0e7490; --bg:#f7f9fb; }}
  * {{ box-sizing:border-box }}
  body {{ margin:0; background:var(--bg); color:var(--ink);
         font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,system-ui,sans-serif; }}
  main {{ max-width:60rem; margin:0 auto; padding:2.5rem 1.25rem 4rem; }}
  .kicker {{ letter-spacing:.14em; text-transform:uppercase; font-size:.72rem; color:var(--accent);
             font-weight:700; margin:0 0 .6rem }}
  h1 {{ font-size:clamp(1.7rem,4.5vw,2.6rem); line-height:1.15; margin:0 0 .8rem; letter-spacing:-.02em }}
  .lede {{ font-size:1.06rem; color:#243044; max-width:44rem; margin:0 0 1.6rem }}
  .grid {{ display:grid; gap:1rem; grid-template-columns:1fr; margin:1.6rem 0 }}
  @media (min-width:820px) {{ .grid {{ grid-template-columns:1.15fr .85fr }} }}
  .card {{ background:#fff; border:1px solid var(--line); border-radius:14px; padding:1.15rem 1.25rem;
           box-shadow:0 1px 2px rgba(15,23,42,.04) }}
  .card h2 {{ font-size:.78rem; text-transform:uppercase; letter-spacing:.1em; color:var(--muted);
              margin:0 0 .7rem; font-weight:700 }}
  .num {{ font-size:1.5rem; font-weight:700; letter-spacing:.01em; margin:.1rem 0 .35rem }}
  ol,ul {{ margin:.2rem 0 0; padding-left:1.15rem }}
  li {{ margin:.28rem 0 }}
  code {{ background:#eef2f7; padding:.1rem .35rem; border-radius:5px; font-size:.88em }}
  .badge {{ display:inline-block; font-size:.74rem; padding:.14rem .5rem; border-radius:999px;
            border:1px solid var(--line); background:#fff; color:var(--muted); margin:.15rem .3rem .15rem 0 }}
  .badge.on {{ color:#065f46; border-color:#a7f3d0; background:#ecfdf5 }}
  table {{ width:100%; border-collapse:collapse; font-size:.9rem }}
  th,td {{ text-align:left; padding:.42rem .3rem; border-bottom:1px solid var(--line) }}
  th {{ color:var(--muted); font-weight:600; font-size:.76rem; text-transform:uppercase; letter-spacing:.06em }}
  .muted {{ color:var(--muted) }}
  footer {{ margin-top:2rem; font-size:.85rem; color:var(--muted) }}
  a {{ color:var(--accent) }}
</style></head>
<body><main>
  <p class="kicker">SkyLog Voice · Twilio Conversation Relay</p>
  <h1>The preflight walk-around that writes its own log entry.</h1>
  <p class="lede">Call a number, say the tail number, and walk the aircraft with both hands free.
    SkyLog reads the checklist, records each answer, looks up the MEL dispatch condition, files a
    discrepancy draft for the duty mechanic, and texts the summary to line operations. It never
    clears an aircraft — only a mechanic does that.</p>

  <div class="grid">
    <div class="card">
      <h2>Call it</h2>
      <p class="num">{html.escape(number)}</p>
      <p class="muted" style="margin-top:0">Say “N one two three alpha bravo, preflight” and answer the
        checklist out loud. Or have it call you:
        <code>POST /call {{"to": "+1..."}}</code></p>
      <h2 style="margin-top:1.1rem">The call in four steps</h2>
      <ol>
        <li>Tail number → airworthiness, fuel, open discrepancies, active MEL items.</li>
        <li>Walk-around, one item at a time. Critical items need a spoken read-back.</li>
        <li>A failure → MEL dispatch condition read aloud and acknowledged, then a draft is filed
          and the aircraft is marked <strong>not released</strong>.</li>
        <li>Summary text to the duty mechanic; grounding items and emergencies transfer the call.</li>
      </ol>
    </div>

    <div class="card">
      <h2>Safety, enforced in code</h2>
      <ul>
        <li>No “cleared”, no “airworthy”: streamed sentences are scanned and corrected before speech.</li>
        <li>A critical item cannot be recorded without the caller's own read-back — the tool refuses it.</li>
        <li>An MEL deferral needs the dispatch condition acknowledged out loud.</li>
        <li>“Smoke”, “engine failure”, “someone is injured” stop the checklist and page the mechanic first.</li>
        <li>“No, tires look good” is ambiguous, so it asks — it does not guess a failure.</li>
      </ul>
      <h2 style="margin-top:1.1rem">This instance</h2>
      <span class="badge on">backend: {html.escape(backend)}</span>
      <span class="badge">{'Twilio credentials: set' if settings.twilio_account_sid else 'Twilio credentials: not set'}</span>
      <span class="badge">/metrics</span>
    </div>
  </div>

  <div class="card" style="margin-top:1rem">
    <h2>Recent calls (this instance's audit trail)</h2>
    {table}
  </div>

  <footer>
    Run it yourself: <code>pip install -r requirements-dev.txt &amp;&amp; python -m pytest -q</code> ·
    <code>python tools/simulate_call.py --scenario critical</code> ·
    <a href="/metrics">/metrics</a> · <a href="/healthz">/healthz</a><br>
    Demo fleet and MEL data are fixtures; no real operator data is stored.
  </footer>
</main></body></html>"""
