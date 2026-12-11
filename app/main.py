"""FastAPI application: TwiML webhooks, the Conversation Relay socket, and ops endpoints."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse

from .calls import place_outbound_call
from .config import Settings
from .llm.factory import build_backend
from .llm.policy import PolicyBackend
from .notify import Notifier
from .orchestrator import AgentOrchestrator
from .services import build_services
from .session import CallSession
from .signature import params_from_form, verify_signature, ws_signature_url
from .store import Store, summarize
from .tools.registry import Toolbox
from .twiml import action_twiml, error_twiml, inbound_twiml, outbound_twiml, parse_handoff

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    store = Store(settings.store_path)
    services = build_services(settings)
    notifier = Notifier(settings, store)
    toolbox = Toolbox(
        store=store,
        fleet=services["fleet"],
        mel=services["mel"],
        weather=services["weather"],
        notifier=notifier,
    )
    backend = build_backend(settings)
    fallback = PolicyBackend()
    orchestrator = AgentOrchestrator(settings, backend, fallback, toolbox, store)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        store.close()

    app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.store = store
    app.state.orchestrator = orchestrator
    app.state.toolbox = toolbox
    app.state.sessions = []
    app.state.backend_name = getattr(backend, "name", "unknown")

    def _session_send(websocket: WebSocket):
        async def send(payload: dict[str, Any]) -> None:
            await websocket.send_json(payload)

        return send

    # -- TwiML -----------------------------------------------------------
    def _xml(body: str) -> Response:
        return Response(content=body, media_type="application/xml")

    @app.api_route("/twiml/inbound", methods=["GET", "POST"])
    async def twiml_inbound(request: Request):
        tail = request.query_params.get("tail")
        if request.method == "POST":
            try:
                form = await request.form()
                tail = tail or form.get("tail")
            except Exception:
                pass
        return _xml(inbound_twiml(settings, tail=tail))

    @app.api_route("/twiml/outbound", methods=["GET", "POST"])
    async def twiml_outbound(request: Request):
        tail = request.query_params.get("tail")
        return _xml(outbound_twiml(settings, to="", tail=tail))

    @app.post("/twiml/action")
    async def twiml_action(request: Request):
        form = await request.form()
        params = params_from_form(form)
        if not verify_signature(
            settings.twilio_auth_token,
            request.headers.get("X-Twilio-Signature"),
            settings.action_url,
            params,
            enabled=settings.validate_signatures,
        ):
            return JSONResponse({"error": "invalid signature"}, status_code=403)
        raw = params.get("HandoffData") or params.get("handoffData") or params.get("handoff_data")
        if not raw:
            # Older relays pass the last token only; keep the call graceful.
            return _xml(error_twiml("Log entry saved. Fly safe."))
        return _xml(action_twiml(settings, parse_handoff(raw)))

    @app.post("/twiml/status")
    async def twiml_status(request: Request):
        return Response(status_code=204)

    # -- outbound trigger for judges ------------------------------------
    @app.post("/call")
    async def trigger_call(request: Request):
        try:
            body = await request.json()
        except Exception:
            body = {}
        to_number = str(body.get("to") or "").strip()
        if not to_number.startswith("+"):
            return JSONResponse({"error": "to must be an E.164 number, e.g. +14155550100"}, status_code=400)
        result = await place_outbound_call(settings, to_number, body.get("tail"))
        return JSONResponse(result)

    # -- Conversation Relay socket --------------------------------------
    @app.websocket("/ws")
    async def relay_socket(websocket: WebSocket):
        if settings.validate_signatures:
            signature = websocket.headers.get("x-twilio-signature")
            if not verify_signature(
                settings.twilio_auth_token, signature, ws_signature_url(settings.public_base_url)
            ):
                await websocket.close(code=1008)
                return
        await websocket.accept()
        session = CallSession(
            settings=settings,
            store=store,
            orchestrator=orchestrator,
            send=_session_send(websocket),
        )
        app.state.sessions.append(session)
        try:
            while True:
                raw = await websocket.receive_text()
                await session.handle_raw(raw)
        except WebSocketDisconnect:
            log.info("call %s disconnected", session.session_id)
        except Exception as exc:  # keep the server alive on a bad frame
            log.exception("socket error: %s", exc)
        finally:
            await session.on_disconnect()

    # -- ops -------------------------------------------------------------
    @app.get("/healthz")
    async def healthz():
        return {
            "ok": True,
            "app": settings.app_name,
            "backend": app.state.backend_name,
            "twilio_live": bool(settings.twilio_account_sid and settings.twilio_auth_token),
            "ws_url": settings.ws_url,
        }

    @app.get("/metrics")
    async def metrics():
        rows = store.metrics()
        names = sorted({r["name"] for r in rows})
        return {
            "turns": len(store.metrics("turn.total_ms")),
            "interrupts": len(store.metrics("ws.interrupt")),
            "emergencies": len(store.metrics("guardrail.emergency")),
            "claims_blocked": len(store.metrics("guardrail.claim_blocked")),
            "latency": {name: summarize(rows, name) for name in names},
        }

    @app.get("/", response_class=HTMLResponse)
    async def index():
        return HTMLResponse(_landing_page(settings))

    return app


def _landing_page(settings: Settings) -> str:
    number = settings.twilio_from_number or "(Twilio number not configured)"
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>{settings.app_name}</title>
<style>body{{font-family:system-ui;margin:3rem;max-width:44rem;line-height:1.5}}
code{{background:#f4f4f5;padding:.15rem .35rem;border-radius:4px}}</style></head>
<body>
<h1>{settings.app_name}</h1>
<p>Hands-free preflight and discrepancy line for a flight school.</p>
<p><strong>Call:</strong> {number}</p>
<p>Judges: use <code>POST /call</code> with <code>{{"to": "+1415..."}}</code> and we dial you.</p>
<p>Run the simulated call locally: <code>python tools/simulate_call.py</code></p>
</body></html>"""


app = create_app()
