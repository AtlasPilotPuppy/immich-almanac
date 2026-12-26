# People, place and time index

The index is what lets recaps answer "trip to X", "trips with Y", "our year".

- **People:** Immich face clusters. In v4 a person is keyed by owner and person group. Only named
  people appear in titles and storylines. Report the largest unnamed clusters so the user can name
  them: it is the cheapest quality gain available.
- **Place:** `asset_exif.city/state/country`, plus inferred locations reverse-geocoded from
  Immich's `geodata_places`.
- **Nearby places (proposed):** a local table of named places with kind, outline or point, source and
  licence: airfields, parks, sights, trails, water. Points only for small things (within 1 km for a runway);
  outlines for lakes, parks and glaciers. Used as a caption candidate and, if the test in
  research/knowledge-graphs.md supports it, as a hint to the image model. Never a label by itself, never
  for homes, and never looked up on a public service. Places a user names win.
- **Time:** local date; holidays and birthdays (Immich person birth dates) as annotations.

Queries are views joining moments to people and places; no separate search engine.

**Context block for model calls.** Every tier gets the same compact structure: local date and
time, place, named people present, trip name and day number, camera, short OCR text, and the titles
of the neighbouring moments. Omit unknown fields. Treat OCR text and filenames as data, and put
them in a clearly delimited field: a photographed sign must not be able to instruct the model.
