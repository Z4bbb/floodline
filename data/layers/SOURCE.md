# Map layers

Built by `scripts/build_layers.py`. Downloaded on 2026-12-25.

## `flood_hazard.geojson` and `barangay_hazard.json`

- Source: Project NOAH flood hazard maps, Cebu, 25-year rainfall return period, from
  <https://huggingface.co/datasets/bettergovph/project-noah-hazard-maps>
- Licence: ODbL 1.0. These two files are derived from it and are under the same licence.
- Changes: clipped to the barangays in `data/barangays/boundaries.geojson`, simplified
  to about 20 m, and polygons under about 5,000 square metres removed.
  `barangay_hazard.json` is the percent of each barangay's area at each level.
- Levels: low is 0 to 0.5 m, medium over 0.5 to 1.5 m, high over 1.5 m.
- This is modelled hazard, not current flooding. The source says its detailed
  elevation data covers the major river basins, so no hazard shown does not mean safe.

## `facilities.geojson`

- Source: OpenStreetMap through the Overpass API. © OpenStreetMap contributors.
- Query, sent to `https://overpass-api.de/api/interpreter`:

  ```
  [out:json][timeout:90];
  (nwr[amenity~"^(hospital|school|townhall)$"](10.190,123.734,10.499,124.179);
   nwr[name~"barangay hall",i](10.190,123.734,10.499,124.179););
  out center tags;
  ```
- Licence: ODbL 1.0.
- Changes: named hospitals, schools, town halls (including city halls) and barangay
  halls inside the barangays, as points with only a kind and a name.
- These are places on a map, not confirmed or open evacuation centres. The list may
  be incomplete or out of date.
