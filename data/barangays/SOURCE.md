# Barangay list and centres: source and license

Files:

- `metro_cebu.csv` (columns `code`, `barangay`, `city`)
- `centres.csv` (columns `code`, `latitude`, `longitude`)
- `boundaries.geojson` (properties `code`, `barangay`, `city`)

All come from the same dataset page:

- Title: Philippines - Subnational Administrative Boundaries
- Source: https://data.humdata.org/dataset/cod-ab-phl (OCHA Philippines; source PSA and NAMRIA)
- License: CC BY 3.0 IGO, http://creativecommons.org/licenses/by/3.0/igo/legalcode
- Retrieved: 2026-12-25

## Changes made

For `metro_cebu.csv`:

- Filtered to 9 Metro Cebu cities and municipalities: Cebu City, Compostela,
  Consolacion, Cordova, Lapu-Lapu City, Liloan, Mandaue City, Minglanilla and
  Talisay City.
- Kept only the codes and names.
- Simplified the city names.

For `centres.csv`:

- Taken from the GeoJSON boundaries on the dataset page
  (`phl_admin_boundaries.geojson.zip`), retrieved 2026-12-25. The GeoJSON's
  metadata says updated 2026-12-18, valid_from 2025-02-13.
- Computed the area-weighted centroid of each barangay polygon
  (`adm4_pcode`).
- 243 rows, one for each code in `metro_cebu.csv`.

For `boundaries.geojson`:

- Derived from the same GeoJSON as `centres.csv`: the `adm4` polygons for the
  codes listed in `metro_cebu.csv`.
- Simplified with Douglas-Peucker at 0.00008 degrees (about 9 m), and
  coordinates rounded to 5 decimals.
- Edges are therefore approximate, and neighbouring barangays may not meet
  exactly.

`aliases.csv` (columns `code`, `alias`) is not part of the source. It was added
for this project and lists common alternative spellings and short forms.

## Limits

- The list's boundaries are recorded as dating from 2018, so later renames and
  mergers may be missing. This has not been reconciled with the dates in the
  GeoJSON's metadata.
- A centre is not an exact position of a report or a place.
- A centroid can fall outside an irregularly shaped barangay.
- A place in a town that is not covered, but that shares a barangay name with
  one that is, could be matched wrongly.
