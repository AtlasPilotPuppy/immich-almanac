# People, place and time index

The index is what lets recaps answer "trip to X", "trips with Y", "our year".

- **People:** Immich face clusters. In v4 a person is keyed by owner and person group. Only named
  people appear in titles and storylines. Report the largest unnamed clusters so the user can name
  them: it is the cheapest quality gain available.
- **Place:** `asset_exif.city/state/country`, plus inferred locations reverse-geocoded from
  Immich's `geodata_places`.
- **Time:** local date; holidays and birthdays (Immich person birth dates) as annotations.

Queries are views joining moments to people and places; no separate search engine.

**Context block for model calls.** Every tier gets the same compact structure: local date and
time, place, named people present, trip name and day number, camera, short OCR text, and the titles
of the neighbouring moments. Omit unknown fields. Treat OCR text and filenames as data, and put
them in a clearly delimited field: a photographed sign must not be able to instruct the model.
