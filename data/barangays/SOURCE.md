# Barangay list: source and license

File: `metro_cebu.csv` (columns `code`, `barangay`, `city`)

- Title: Philippines - Subnational Administrative Boundaries
- Source: https://data.humdata.org/dataset/cod-ab-phl (OCHA Philippines; source PSA and NAMRIA)
- License: CC BY 3.0 IGO, http://creativecommons.org/licenses/by/3.0/igo/legalcode
- Retrieved: 2026-12-25

## Changes made

- Filtered to 9 Metro Cebu cities and municipalities: Cebu City, Compostela,
  Consolacion, Cordova, Lapu-Lapu City, Liloan, Mandaue City, Minglanilla and
  Talisay City.
- Kept only the codes and names.
- Simplified the city names.

`aliases.csv` (columns `code`, `alias`) is not part of the source. It was added
for this project and lists common alternative spellings and short forms.

## Limits

- The boundaries date from 2018, so later renames and mergers may be missing.
- The source spreadsheet has no coordinates.
- A place in a town that is not covered, but that shares a barangay name with
  one that is, could be matched wrongly.
