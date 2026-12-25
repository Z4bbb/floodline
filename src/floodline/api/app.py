"""The FastAPI app: the report list, the coordinator's actions and the live demo."""

import logging
import mimetypes
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from os import PathLike
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from floodline.ai.client import deepseek_model
from floodline.api import actions
from floodline.api.bodies import DecisionBody, RetryBody, StartBody, SubmitBody
from floodline.api.guard import Guard
from floodline.api.items import report_items
from floodline.api.rainfall import Fetch, Rainfall, fetch_open_meteo
from floodline.api.simulation import Simulation
from floodline.graph.review import DEFAULT_DB_PATH
from floodline.matching.barangays import DATA_DIR
from floodline.storage import Store

_log = logging.getLogger(__name__)

_DB_VAR = "FLOODLINE_DB"
_DEFAULT_WEB_DIR = Path(__file__).resolve().parents[3] / "web" / "dist"
_BOUNDARIES = DATA_DIR / "boundaries.geojson"
_LAYERS = Path(__file__).resolve().parents[3] / "data" / "layers"
_GEOJSON = "application/geo+json"
_NO_STORE = {"Cache-Control": "no-store"}


def _data_file(path: Path, media_type: str) -> FileResponse:
    if not path.is_file():
        raise HTTPException(status_code=404, detail="no data file")
    return FileResponse(path, media_type=media_type)


def _reply(
    status: int, level: str, message: str, report: dict | None = None
) -> JSONResponse:
    return JSONResponse(
        {"ok": level != "error", "level": level, "message": message, "report": report},
        status_code=status,
        headers=_NO_STORE,
    )


def _item(path: Path, report_id: str) -> dict | None:
    try:
        items = report_items(Store(path).records())
    except Exception as error:
        # The action already happened, so its outcome is still sent
        _log.error("reading a report failed (%s)", type(error).__name__)
        return None
    return next((item for item in items if item["id"] == report_id), None)


def _answer(path: Path, result: actions.Result) -> JSONResponse:
    report = None if result.report_id is None else _item(path, result.report_id)
    return _reply(result.status, result.level, result.message, report)


def _stale() -> JSONResponse:
    return _reply(409, "error", "The database changed. Nothing was changed.")


def create_app(
    db_path: str | PathLike[str] | None = None,
    web_dir: str | PathLike[str] | None = None,
    model_factory: actions.ModelFactory = deepseek_model,
    rain_fetch: Fetch = fetch_open_meteo,
) -> FastAPI:
    """Build the app. The database is db_path, else FLOODLINE_DB, else the default.

    model_factory is called only when a report is submitted or retried. rain_fetch
    is called only by GET /api/rainfall.
    """
    database = Path(db_path or os.environ.get(_DB_VAR) or DEFAULT_DB_PATH)
    web = _DEFAULT_WEB_DIR if web_dir is None else Path(web_dir)
    simulation = Simulation(database)
    rain = Rainfall(rain_fetch)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            simulation.stop()

    # The built-in docs pages load scripts from a CDN
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(Guard)

    @app.exception_handler(RequestValidationError)
    def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
        # The default reply repeats the input
        return _reply(422, "error", "The request is not valid. Nothing was changed.")

    # Plain def, so each runs in a worker thread and SQLite does not block the server
    @app.get("/api/reports")
    def reports() -> JSONResponse:
        with simulation.reading() as path:
            # Reading must not create a database
            records = Store(path).records() if path.is_file() else []
            dataset = simulation.dataset
            status = simulation.status()
        return JSONResponse(
            {
                "reports": report_items(records),
                "dataset": dataset,
                "simulation": status,
            },
            headers=_NO_STORE,
        )

    @app.post("/api/reports")
    def submit(body: SubmitBody) -> JSONResponse:
        with simulation.write_lock:
            if body.dataset != simulation.dataset:
                return _stale()
            path = simulation.database()
            result = actions.submit(
                path, body.text, model_factory, simulation.reserved_ids
            )
            return _answer(path, result)

    @app.post("/api/reports/{report_id}/decision")
    def decide(report_id: str, body: DecisionBody) -> JSONResponse:
        with simulation.write_lock:
            if body.dataset != simulation.dataset:
                return _stale()
            path = simulation.database()
            return _answer(path, actions.decide(path, report_id, body))

    @app.post("/api/reports/{report_id}/retry")
    def retry(report_id: str, body: RetryBody) -> JSONResponse:
        with simulation.write_lock:
            if body.dataset != simulation.dataset:
                return _stale()
            path = simulation.database()
            return _answer(path, actions.retry(path, report_id, model_factory))

    @app.post("/api/simulation/start")
    def start(body: StartBody | None = None) -> JSONResponse:
        try:
            simulation.start((body or StartBody()).interval_seconds)
        except Exception as error:
            _log.error("simulation start failed (%s)", type(error).__name__)
            return _reply(500, "error", "The simulation could not be started.")
        return _reply(200, "success", "Simulation started.")

    @app.post("/api/simulation/stop")
    def stop() -> JSONResponse:
        simulation.stop()
        return _reply(200, "success", "Simulation stopped.")

    @app.get("/api/barangays")
    def barangays() -> FileResponse:
        return _data_file(_BOUNDARIES, _GEOJSON)

    @app.get("/api/layers/hazard")
    def hazard() -> FileResponse:
        return _data_file(_LAYERS / "flood_hazard.geojson", _GEOJSON)

    @app.get("/api/layers/facilities")
    def facilities() -> FileResponse:
        return _data_file(_LAYERS / "facilities.geojson", _GEOJSON)

    @app.get("/api/layers/barangay-hazard")
    def barangay_hazard() -> FileResponse:
        return _data_file(_LAYERS / "barangay_hazard.json", "application/json")

    @app.get("/api/rainfall")
    def rainfall() -> JSONResponse:
        return JSONResponse(rain.latest(), headers=_NO_STORE)

    @app.get("/api/meta")
    def meta() -> JSONResponse:
        # The reports are fictional
        return JSONResponse(
            {"demo": True, "simulation": simulation.status()}, headers=_NO_STORE
        )

    # Mounted last, so the API routes come first
    if web.is_dir():
        # The Windows registry can give scripts a type that nosniff then blocks
        mimetypes.add_type("text/javascript", ".js")
        mimetypes.add_type("text/css", ".css")
        app.mount("/", StaticFiles(directory=web, html=True), name="web")

    return app
