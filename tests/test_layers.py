"""The map layers (M8.5 stage 3): the endpoints and the data files they serve.

No test uses the network. Every database is in a temporary folder.
"""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from floodline.api import app as app_module
from floodline.api import create_app
from floodline.matching import load_barangays

ROOT = Path(__file__).resolve().parents[1]
LAYERS = ROOT / "data" / "layers"
BOUNDARIES = ROOT / "data" / "barangays" / "boundaries.geojson"
BASE = "http://127.0.0.1:8000"

ENDPOINTS = [
    ("/api/layers/hazard", "flood_hazard.geojson", "application/geo+json"),
    ("/api/layers/facilities", "facilities.geojson", "application/geo+json"),
    ("/api/layers/barangay-hazard", "barangay_hazard.json", "application/json"),
]


def forbidden(*args, **kwargs):
    raise AssertionError("a layer request built a model or fetched rainfall")


@pytest.fixture
def api(tmp_path):
    app = create_app(
        db_path=tmp_path / "main.db",
        web_dir=tmp_path / "no-web",
        model_factory=forbidden,
        rain_fetch=forbidden,
    )
    with TestClient(app, base_url=BASE) as test_client:
        yield test_client
    assert not (tmp_path / "main.db").exists()


@pytest.mark.parametrize("path, name, media_type", ENDPOINTS)
def test_a_layer_is_served_as_it_is_on_disk(api, path, name, media_type):
    response = api.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"] == media_type
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.content == (LAYERS / name).read_bytes()


@pytest.mark.parametrize("path, name, media_type", ENDPOINTS)
def test_a_missing_layer_is_404(api, tmp_path, monkeypatch, path, name, media_type):
    monkeypatch.setattr(app_module, "_LAYERS", tmp_path / "gone")
    response = api.get(path)
    assert response.status_code == 404
    assert response.json() == {"detail": "no data file"}
    assert str(tmp_path) not in response.text


@pytest.mark.parametrize("path, name, media_type", ENDPOINTS)
def test_a_folder_in_place_of_a_layer_is_404(
    api, tmp_path, monkeypatch, path, name, media_type
):
    (tmp_path / "layers" / name).mkdir(parents=True)
    monkeypatch.setattr(app_module, "_LAYERS", tmp_path / "layers")
    assert api.get(path).status_code == 404


@pytest.mark.parametrize("path, name, media_type", ENDPOINTS)
def test_layers_are_refused_for_another_host_and_cannot_be_written(
    api, path, name, media_type
):
    assert api.get(path, headers={"Host": "evil.example"}).status_code == 400
    assert api.post(path, json={}).status_code == 405


def test_an_unknown_layer_is_404(api):
    for path in ("/api/layers", "/api/layers/other", "/api/layers/SOURCE.md"):
        assert api.get(path).status_code == 404


# The data files


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def pairs(coordinates):
    """Every [longitude, latitude] in nested GeoJSON coordinates."""
    if isinstance(coordinates[0], (int, float)):
        yield coordinates
    else:
        for part in coordinates:
            yield from pairs(part)


@pytest.fixture(scope="module")
def bounds():
    """The box around the barangay boundaries, with about 200 m to spare."""
    features = read(BOUNDARIES)["features"]
    points = [p for f in features for p in pairs(f["geometry"]["coordinates"])]
    longitudes, latitudes = [p[0] for p in points], [p[1] for p in points]
    return (
        min(longitudes) - 0.002,
        max(longitudes) + 0.002,
        min(latitudes) - 0.002,
        max(latitudes) + 0.002,
    )


def inside(point, bounds):
    west, east, south, north = bounds
    return len(point) == 2 and west <= point[0] <= east and south <= point[1] <= north


def test_the_hazard_layer_has_the_three_levels_inside_the_area(bounds):
    data = read(LAYERS / "flood_hazard.geojson")
    assert data["type"] == "FeatureCollection"
    assert [f["properties"] for f in data["features"]] == [
        {"level": "low"},
        {"level": "medium"},
        {"level": "high"},
    ]
    for feature in data["features"]:
        geometry = feature["geometry"]
        assert geometry["type"] == "MultiPolygon" and geometry["coordinates"]
        for polygon in geometry["coordinates"]:
            for ring in polygon:
                assert len(ring) >= 4 and ring[0] == ring[-1]
                assert all(inside(point, bounds) for point in ring)


def test_facilities_are_named_points_of_known_kinds(bounds):
    data = read(LAYERS / "facilities.geojson")
    assert data["type"] == "FeatureCollection" and data["features"]
    kinds = set()
    for feature in data["features"]:
        # Only a kind and a name, as SOURCE.md says
        assert set(feature["properties"]) == {"kind", "name"}
        name = feature["properties"]["name"]
        assert isinstance(name, str) and name.strip() == name and name
        kinds.add(feature["properties"]["kind"])
        assert feature["geometry"]["type"] == "Point"
        assert inside(feature["geometry"]["coordinates"], bounds)
    assert kinds == {"hospital", "school", "hall"}


def test_barangay_hazard_covers_exactly_the_known_barangays():
    shares = read(LAYERS / "barangay_hazard.json")
    mapped = {f["properties"]["code"] for f in read(BOUNDARIES)["features"]}
    listed = {barangay.code for _, barangay in load_barangays()}
    assert set(shares) == mapped == listed


def test_barangay_hazard_percents_are_in_range():
    for code, levels in read(LAYERS / "barangay_hazard.json").items():
        assert set(levels) == {"low", "medium", "high"}, code
        for value in levels.values():
            assert type(value) is int and 0 <= value <= 100, code
        # The levels do not overlap. Rounding can add one.
        assert sum(levels.values()) <= 101, code


def test_the_layers_state_their_sources_and_limits():
    text = " ".join((LAYERS / "SOURCE.md").read_text(encoding="utf-8").split())
    for part in (
        "Project NOAH",
        "OpenStreetMap contributors",
        "ODbL",
        "not current flooding",
        "no hazard shown does not mean safe",
        "not confirmed or open evacuation centres",
    ):
        assert part in text
