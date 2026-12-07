# malaysia-with-regions_.geojson

Malaysia's 13 states and 3 federal territories, used by the `/maps` and `/Cmaps` pages and the dashboard map.

- **Source:** geoBoundaries, gbOpen, Malaysia ADM1, simplified geometry
  (boundaryID `MYS-ADM1-15666254`, source data 2017, OpenStreetMap / Wambacher), downloaded 2026-12-07 from
  https://www.geoboundaries.org/api/current/gbOpen/MYS/ADM1/
- **Licence:** Open Data Commons Open Database License (ODbL) 1.0.
  Boundaries © OpenStreetMap contributors, https://www.openstreetmap.org/copyright.
  This converted file is also made available under the ODbL 1.0; maps drawn from it must credit
  OpenStreetMap contributors (the app shows the credit under each map).
- **Changes made for TechVerse:**
  - property `name` set to the names the app uses (`views.STATE_NAME_MAPPING`):
    Kuala Lumpur, Labuan, Putrajaya become "Federal Territory of …" and Malacca becomes "Melaka";
  - `iso` (ISO 3166-2 code) and `source_name` (original geoBoundaries name) kept as extra properties;
  - coordinates rounded to 5 decimal places (about 1 m); no other geometry changes.

To use a different boundary file, set `GEOJSON_PATH`; it needs one feature per state with a `name` property
matching the values in `STATE_NAME_MAPPING` in `WebApp/website/views.py`.
