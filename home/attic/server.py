"""ATTIC Home: FastAPI app, JSON API, SSE timeline, static UI.

Run from the repository root:  python -m uvicorn --app-dir home attic.server:app --port 8080
or on the Home Sprite:          python -m attic.server   (cwd=home)
"""

import asyncio
import json
import logging
import os
import re
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from . import policy, proof  # noqa: E402
from .auth import COOKIE, SESSION_S, OwnerAuth  # noqa: E402
from .worker import DATA, TERMINAL, RescueService, corpus_samples, family_for, safe_name  # noqa: E402

HERE = Path(__file__).resolve().parent
INDEX = (HERE / "templates" / "index.html").read_text(encoding="utf-8")
LOG = logging.getLogger("attic")
PAGES = ("/", "/demo", "/attic", "/login", "/shelf", "/proof", "/search")
LIVE_FAMILIES = {"dos", "flash", "mac-classic"}


def create_app(data_dir=None, start_worker=True):
    service = RescueService(Path(data_dir) if data_dir else DATA)
    auth = OwnerAuth(service.root)

    @asynccontextmanager
    async def lifespan(_app):
        if start_worker:
            service.launch()
        yield
        service.shutdown()

    app = FastAPI(title="ATTIC", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.service = service
    app.state.auth = auth
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Content-Security-Policy",
                                    "default-src 'self'; img-src 'self' data:; media-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'none'")
        return response

    # ---- helpers --------------------------------------------------------
    def owner(request):
        return auth.is_owner(request)

    def require_owner(request):
        if not owner(request):
            raise HTTPException(401, "Sign in with the owner token to open your attic.")

    def load_item(item_id, request):
        if not re.fullmatch(r"[0-9a-f]{8,40}", item_id):
            raise HTTPException(404, "No such file.")
        item = service.ledger.get(item_id)
        if not item:
            raise HTTPException(404, "No such file.")
        if item["source"] != "demo" and not owner(request):
            raise HTTPException(403, "This file belongs to a private attic.")
        return item

    def card(item):
        return {k: item.get(k) for k in ("id", "name", "source", "state", "family", "format", "size", "sha256",
                                         "parent_id", "priority", "created_at", "updated_at")}

    def detail(item):
        result = json.loads(item["result"]) if item["result"] else {}
        base = f"/files/{item['id']}"
        renditions = [{k: r.get(k) for k in ("id", "name", "kind", "mime", "sha256", "size", "method")}
                      | {"url": f"{base}/r/{r['id']}"} for r in result.get("renditions", [])]
        root = service.root / "items" / item["id"]
        lab_runs = [r for r in service.ledger.lab_list() if item["id"] in (service.ledger.lab_get(r["id"]) or {}).get("item_ids_json", "")]
        return {
            **card(item), "events": service.ledger.events(item["id"]), "metrics": result.get("metrics", {}),
            "tools": result.get("tools", {}), "explanation": result.get("explanation"), "renditions": renditions,
            "decision": result.get("decision"), "identification": result.get("identification"),
            "original_url": f"{base}/original" if (root / "original" / item["name"]).is_file() else None,
            "sidecar_url": f"{base}/attic.json" if (root / "attic.json").is_file() else None,
            "live_available": bool(os.environ.get("ATTIC_LIVE_URL")) and item["family"] in LIVE_FAMILIES
                              and (root / "original" / item["name"]).is_file(),
            "lab_available": item["state"] == "could_not_rescue" and item["family"] == "unknown-lab" and bool(item["magic_hex"]),
            "lab_runs": [{"id": r["id"], "status": r["status"], "url": f"/lab/{r['id']}"} for r in lab_runs],
        }

    def visitor(request):
        forwarded = request.headers.get("fly-client-ip") or request.headers.get("x-forwarded-for", "")
        return (forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown"))[:64]

    async def body(request):
        try:
            data = await request.json()
        except ValueError:
            raise HTTPException(400, "Send a JSON body.") from None
        if not isinstance(data, dict):
            raise HTTPException(400, "Send a JSON object.")
        return data

    # ---- pages ----------------------------------------------------------
    for path in PAGES:
        app.add_api_route(path, lambda: Response(INDEX, media_type="text/html"), methods=["GET"], include_in_schema=False)

    @app.get("/item/{item_id}", include_in_schema=False)
    @app.get("/lab/{run_id}", include_in_schema=False)
    def page(item_id: str = "", run_id: str = ""):
        return Response(INDEX, media_type="text/html")

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "mode": service.mode}

    # ---- auth -----------------------------------------------------------
    @app.post("/api/login")
    async def login(request: Request):
        data = await body(request)
        if not auth.check_token(data.get("token")):
            await asyncio.sleep(0.5)
            raise HTTPException(401, "That owner token is not right.")
        response = JSONResponse({"ok": True})
        response.set_cookie(COOKIE, auth.issue(), max_age=SESSION_S, httponly=True, samesite="strict",
                            secure=request.url.scheme == "https")
        return response

    @app.post("/api/logout")
    def logout():
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE)
        return response

    # ---- demo -----------------------------------------------------------
    @app.get("/api/demo/samples")
    def samples():
        return {"samples": [{"id": s["id"], "name": s["name"], "format": s["format"], "family": s["family"],
                             "description": s["description"], "license": s["license"]} for s in corpus_samples().values()]}

    @app.post("/api/demo/rescue")
    async def demo_rescue(request: Request):
        data = await body(request)
        sample = corpus_samples().get(str(data.get("sample_id", "")))
        if not sample:
            raise HTTPException(404, "That sample is not in the demo attic.")
        per_minute = int(os.environ.get("ATTIC_DEMO_PER_MINUTE", policy.DEMO_PER_MINUTE))
        per_hour = int(os.environ.get("ATTIC_DEMO_PER_HOUR", policy.DEMO_PER_HOUR))
        if not owner(request) and not service.ledger.rate_check(visitor(request), time.time(), per_minute, per_hour):
            raise HTTPException(429, "The demo workbench is busy. Try again in a minute, or browse recent rescues.")
        item_id = uuid4().hex
        service.ledger.enqueue(item_id, sample["name"], "demo", sample["family"], sample["format"], sample_id=sample["id"])
        service.notify()
        return {"id": item_id}

    # ---- items ----------------------------------------------------------
    @app.get("/api/items")
    def items(request: Request, scope: str = "demo", state: str | None = None, family: str | None = None, q: str | None = None):
        if scope not in ("demo", "owner"):
            raise HTTPException(400, "scope is demo or owner.")
        if scope == "owner":
            require_owner(request)
        source = "demo" if scope == "demo" else "box"
        return {"items": [card(i) for i in service.ledger.list(source, state or None, family or None, (q or "").strip() or None)]}

    @app.get("/api/items/{item_id}")
    def item(item_id: str, request: Request):
        return detail(load_item(item_id, request))

    @app.post("/api/items/{item_id}/rerun")
    def rerun(item_id: str, request: Request):
        item = load_item(item_id, request)
        if item["source"] != "demo":
            require_owner(request)
        elif not owner(request):
            raise HTTPException(403, "Demo visitors can start a fresh sample rescue instead.")
        if item["state"] not in TERMINAL:
            raise HTTPException(409, "This file is still being rescued.")
        service.ledger.requeue(item_id, "Re-run requested")
        service.notify()
        return {"id": item_id, "state": "queued"}

    @app.post("/api/items/{item_id}/open-live")
    def open_live(item_id: str, request: Request):
        item = load_item(item_id, request)
        from .clients.bench import BenchError, LiveClient
        live = LiveClient.from_env()
        original = service.root / "items" / item_id / "original" / item["name"]
        if not live or item["family"] not in LIVE_FAMILIES or not original.is_file():
            raise HTTPException(409, "No live emulation workbench is configured for this format on this instance.")
        if not owner(request) and not service.ledger.rate_check("live:" + visitor(request), time.time(), 2, 20):
            raise HTTPException(429, "The live workbench is busy. Try again in a minute.")
        try:
            session = live.session(original)
        except BenchError as exc:
            raise HTTPException(502, str(exc)) from None
        service.ledger.note(item_id, f"Opened live in DOSBox-X on the dos workbench ({session['program']})")
        service.ledger.shelve("attic-shelf-dos", "dos", "sprite", session.get("tools") or {"DOSBox-X": "installed"},
                              checkpoint_id=session.get("pristine_checkpoint"),
                              comment="opener: dos | live: DOSBox-X → noVNC | restores pristine after each session")
        return session

    @app.get("/files/{item_id}/{kind}")
    @app.get("/files/{item_id}/{kind}/{rendition_id}")
    def files(item_id: str, kind: str, request: Request, rendition_id: str = ""):
        item = load_item(item_id, request)
        root = service.root / "items" / item_id
        if kind == "original":
            path = root / "original" / item["name"]
            return FileResponse(path, media_type="application/octet-stream", filename=safe_name(item["name"]))
        if kind == "attic.json":
            return FileResponse(root / "attic.json", media_type="application/json", filename="attic.json")
        if kind == "r":
            for rendition in (json.loads(item["result"]) if item["result"] else {}).get("renditions", []):
                if rendition["id"] == rendition_id:
                    path = (root / rendition["storage"]).resolve()
                    if path.is_relative_to(root.resolve()) and path.is_file():
                        mime = rendition.get("mime") or "application/octet-stream"
                        if mime.startswith("text/"):
                            mime += "; charset=utf-8"
                        return FileResponse(path, media_type=mime, filename=rendition["name"],
                                            content_disposition_type="inline")
        raise HTTPException(404, "No such file.")

    @app.get("/api/stream")
    async def stream(request: Request, item_id: str):
        load_item(item_id, request)

        async def events():
            last, deadline = 0, time.time() + 300
            while time.time() < deadline and not await request.is_disconnected():
                for event in service.ledger.events(item_id, last):
                    last = event["id"]
                    yield f"event: progress\ndata: {json.dumps(event)}\n\n"
                    if event["state"] in TERMINAL:
                        return
                yield ": keep-alive\n\n"
                await asyncio.sleep(0.5)

        return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    # ---- Box intake -----------------------------------------------------
    @app.post("/api/sources/box")
    async def box_source(request: Request):
        require_owner(request)
        data = await body(request)
        from .clients.box import BoxClient, BoxError
        try:
            from .clients.box import folder_name
            client = BoxClient.from_discovery(service.get_discovery(refresh=True) or _no_gateway())
            root_name = folder_name(client, str(data.get("folder_id", "")))
            found = 0
            for file in client.iter_files(str(data.get("folder_id", "")), max_files=int(data.get("max_files", 50))):
                if re.search(r"(^\._|^\.DS_Store$|^Thumbs\.db$)", file.name):
                    continue
                name = safe_name(file.name)
                service.ledger.enqueue(uuid4().hex, name, "box", family_for(Path(name).suffix.lower()), "Pending identification",
                                       file_id=file.id, size=file.size, box_root=root_name)
                found += 1
        except BoxError as exc:
            raise HTTPException(502, str(exc)) from None
        service.notify()
        return {"queued": found, "folder": root_name}

    def _no_gateway():
        raise HTTPException(503, "The connector gateway is disabled on this instance.")

    @app.delete("/api/owner/data")
    async def delete_owner_data(request: Request):
        require_owner(request)
        data = await body(request)
        if data.get("confirm") != "delete my attic":
            raise HTTPException(400, 'Confirm with {"confirm": "delete my attic"}. Box files are not touched.')
        import shutil
        removed = 0
        with service.ledger.connect() as db:
            ids = [r["id"] for r in db.execute("SELECT id FROM items WHERE source != 'demo'")]
            for item_id in ids:
                db.execute("DELETE FROM events WHERE item_id=?", (item_id,))
                db.execute("DELETE FROM search WHERE item_id=?", (item_id,))
                db.execute("DELETE FROM items WHERE id=?", (item_id,))
                shutil.rmtree(service.root / "items" / item_id, ignore_errors=True)
                removed += 1
        return {"removed_items": removed, "note": "Local rows and files were deleted. Pinecone namespace and Box folder deletion run only from the owner's own consoles."}

    # ---- shelf ----------------------------------------------------------
    @app.get("/api/shelf")
    def shelf():
        shelves = service.ledger.shelves()
        live = bool(os.environ.get("ATTIC_LIVE_URL")) and service.remote is not None
        if service.remote and type(service.remote).__name__ == "SpriteClient":
            # The token client reads status from the Fly API without waking anything. The bench client would
            # have to wake each workbench to ask, so with it the shelf renders from Home's own ledger.
            try:
                status = {s["name"]: s["status"] for s in service.remote.shelves()}
                for shelf_row in shelves:
                    shelf_row["status"] = status.get(shelf_row["sprite_name"], "unknown")
                    try:
                        shelf_row["checkpoints"] = service.remote.checkpoint_list(shelf_row["sprite_name"])[:20]
                    except Exception:
                        shelf_row["checkpoints"] = []
            except Exception:
                pass
        for shelf_row in shelves:
            shelf_row["wake_available"] = live and shelf_row["family"] in LIVE_FAMILIES
        return {"mode": service.mode, "shelves": shelves}

    @app.post("/api/shelf/{family}/wake")
    def wake(family: str, request: Request):
        if not owner(request) and not service.ledger.rate_check(visitor(request), time.time(), 2, 30):
            raise HTTPException(429, "Too many wake requests. Try again shortly.")
        target = next((s for s in service.ledger.shelves() if s["family"] == family), None)
        if not target or not service.remote:
            raise HTTPException(409, "Waking a workbench needs the Sprites deployment; this instance runs local fixtures.")
        result = service.remote.wake(target["sprite_name"])
        url = os.environ.get("ATTIC_LIVE_URL") if family in LIVE_FAMILIES else None
        return {**result, "url": url}

    # ---- lab ------------------------------------------------------------
    @app.post("/api/lab")
    async def lab_start(request: Request):
        data = await body(request)
        item = load_item(str(data.get("item_id", "")), request)
        if item["source"] != "demo" or not owner(request):
            require_owner(request)
        from .lab.run_lab import start
        try:
            run_id = start(service, item["id"])
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return {"id": run_id, "url": f"/lab/{run_id}"}

    @app.get("/api/lab/{run_id}")
    def lab_get(run_id: str, request: Request):
        run = service.ledger.lab_get(run_id)
        if not run:
            raise HTTPException(404, "No such lab run.")
        item_ids = json.loads(run["item_ids_json"])
        items_ = [service.ledger.get(i) for i in item_ids]
        if any(i and i["source"] != "demo" for i in items_) and not owner(request):
            raise HTTPException(403, "This lab run belongs to a private attic.")
        tests = json.loads(run["test_result_json"]) if run["test_result_json"] else None
        return {
            "id": run_id, "status": run["status"], "magic_hex": run["magic_hex"], "transcript": run["transcript"],
            "decoder": run["decoder"], "test_results": tests["summary"] if tests else None,
            "samples": tests["results"] if tests else [], "jev": json.loads(run["jev_json"]) if run["jev_json"] else None,
            "human_decision": run["human_decision"], "items": [card(i) for i in items_ if i],
            "can_promote": run["status"] == "awaiting_human" and owner(request),
        }

    @app.post("/api/lab/{run_id}/promote")
    def lab_promote(run_id: str, request: Request):
        require_owner(request)
        run = service.ledger.lab_get(run_id)
        if not run or run["status"] != "awaiting_human":
            raise HTTPException(409, "Only a decoder that passed every check can be promoted.")
        from .lab.promote import promote
        return promote(service, run)

    # ---- search & proof ------------------------------------------------
    @app.get("/api/search")
    def search(request: Request, q: str = ""):
        q = q.strip()[:200]
        if not q:
            return {"items": [], "mode": "keyword"}
        sources = ["demo", "box"] if owner(request) else ["demo"]
        mode, hits = "keyword", []
        pinecone = service.connector("Pinecone")
        if pinecone:
            try:
                for namespace in (["demo", "family-owner"] if owner(request) else ["demo"]):
                    hits += pinecone.search(namespace, q)
                mode = "semantic"
            except Exception:
                hits = []
        if not hits:
            hits = service.ledger.search(sources, q)
            mode = "keyword"
        results, seen = [], set()
        for hit in hits:
            item_row = service.ledger.get(hit["item_id"]) if hit.get("item_id") else None
            if item_row and item_row["id"] not in seen and item_row["source"] in sources:
                seen.add(item_row["id"])
                results.append({**card(item_row), "snippet": hit.get("snippet")})
        return {"items": results, "mode": mode}

    @app.get("/api/proof")
    def proof_json():
        return proof.build(service)

    return app


_default = None


def __getattr__(name):
    """`attic.server:app` builds the app on first use, so importing the module has no side effects."""
    global _default
    if name == "app":
        if _default is None:
            _default = create_app()
        return _default
    raise AttributeError(name)


if __name__ == "__main__":
    import uvicorn
    logging.basicConfig(level=logging.INFO)
    uvicorn.run(create_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
