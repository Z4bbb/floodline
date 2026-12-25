"""Build the map layers in data/layers/ from downloaded open data.

Needs pyshp and shapely, which the app itself does not use:

    pip install pyshp shapely
    python scripts/build_layers.py PH072200000_FH_25yr.shp facilities.json

The first file is from Flood/25yr/Cebu.zip in the Hugging Face dataset
bettergovph/project-noah-hazard-maps. The second is the reply of an Overpass query
for hospitals, schools, town halls and barangay halls. See data/layers/SOURCE.md.
"""

import json
import sys
from pathlib import Path

import shapefile
from shapely import make_valid
from shapely.geometry import MultiPolygon, Point, Polygon, box, mapping, shape
from shapely.ops import unary_union
from shapely.prepared import prep
from shapely.strtree import STRtree

ROOT = Path(__file__).resolve().parents[1]
BOUNDARIES = ROOT / "data" / "barangays" / "boundaries.geojson"
OUT = ROOT / "data" / "layers"

LEVELS = {1: "low", 2: "medium", 3: "high"}
TOLERANCE = 0.0002  # degrees, about 20 m
SMALLEST = 4e-7  # square degrees, about 5,000 square metres


def polygons(geometry):
    """The polygons inside any geometry."""
    if isinstance(geometry, Polygon):
        yield geometry
    else:
        for part in getattr(geometry, "geoms", []):
            yield from polygons(part)


def tidy(polygon):
    """Drop holes too small to see."""
    holes = [ring for ring in polygon.interiors if Polygon(ring).area >= SMALLEST]
    return Polygon(polygon.exterior, holes)


def rounded(value):
    if isinstance(value, (list, tuple)):
        return [rounded(item) for item in value]
    return round(value, 5)


def write(name, data):
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (OUT / name).write_text(text + "\n", encoding="utf-8")
    print(name, len(text) // 1024, "KB")


def main(hazard_path, facilities_path):
    OUT.mkdir(parents=True, exist_ok=True)
    collection = json.loads(BOUNDARIES.read_text(encoding="utf-8"))
    barangays = {
        feature["properties"]["code"]: make_valid(shape(feature["geometry"]))
        for feature in collection["features"]
    }
    area = unary_union(list(barangays.values()))
    frame = box(*area.bounds)
    inside = prep(area)

    hazard = {}
    for item in shapefile.Reader(hazard_path).iterShapeRecords():
        level = LEVELS[int(item.record["Var"])]
        kept = []
        for part in polygons(make_valid(shape(item.shape.__geo_interface__))):
            if part.area < SMALLEST or not frame.intersects(part) or not inside.intersects(part):
                continue
            simple = make_valid(part.simplify(TOLERANCE))
            if not inside.contains(simple):
                simple = simple.intersection(area)
            kept.extend(tidy(p) for p in polygons(simple) if p.area >= SMALLEST)
        hazard[level] = kept
        print(level, len(kept), "polygons")

    features = []
    for level, parts in hazard.items():
        geometry = mapping(MultiPolygon(parts))
        geometry["coordinates"] = rounded(geometry["coordinates"])
        features.append({"type": "Feature", "properties": {"level": level}, "geometry": geometry})
    write("flood_hazard.geojson", {"type": "FeatureCollection", "features": features})

    # Percent of each barangay's area at each level
    trees = {level: STRtree(parts) for level, parts in hazard.items()}
    shares = {}
    for code, barangay in barangays.items():
        shares[code] = {}
        for level, parts in hazard.items():
            hits = trees[level].query(barangay, predicate="intersects")
            covered = sum(make_valid(parts[i]).intersection(barangay).area for i in hits)
            shares[code][level] = min(100, round(100 * covered / barangay.area))
    write("barangay_hazard.json", shares)

    near = prep(area.buffer(0.001))
    points = []
    reply = json.loads(Path(facilities_path).read_text(encoding="utf-8"))
    for element in reply["elements"]:
        tags = element.get("tags", {})
        name = tags.get("name", "").strip()
        place = element.get("center", element)
        kind = {"hospital": "hospital", "school": "school", "townhall": "hall"}.get(
            tags.get("amenity")
        )
        if kind is None and "barangay hall" in name.lower():
            kind = "hall"
        if not name or kind is None or not near.contains(Point(place["lon"], place["lat"])):
            continue
        points.append(
            {
                "type": "Feature",
                "properties": {"kind": kind, "name": name},
                "geometry": {"type": "Point", "coordinates": rounded([place["lon"], place["lat"]])},
            }
        )
    points.sort(key=lambda f: (f["properties"]["kind"], f["properties"]["name"]))
    write("facilities.geojson", {"type": "FeatureCollection", "features": points})
    for kind in ("hospital", "school", "hall"):
        print(kind, sum(f["properties"]["kind"] == kind for f in points))


if __name__ == "__main__":
    main(*sys.argv[1:3])
