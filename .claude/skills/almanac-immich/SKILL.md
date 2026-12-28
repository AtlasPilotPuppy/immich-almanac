---
name: almanac-immich
description: How Almanac reads and writes Immich, and what goes wrong - tags, stars, captions, albums, stacks, faces, shared links, rights of logins and keys, a new Immich version. Use before changing anything in source/, publish/, heard.py, guests.py, tagged.py or deploy/roles*.sql.
---
# Reading and writing Immich

| | Way | Who |
|---|---|---|
| Read | SQL as `almanac_ro` (`source/db.py`), read-only at the login itself | page, runner |
| Write | REST with the key of the person whose photo or album it is (`source/api.py`) | worker |
| Write, if an admin allows `db_write` and a key is missing | SQL as `almanac_rw` (`source/direct.py`): names, tags, stars, descriptions, nothing else | runner |

Read `docs/research/immich-capabilities.md` and `immich-api.md` first. What is not in there: look it up in the code of the supported version, then probe it, then write it down there.

## Rules
- Only additions, and only where nobody said anything: stars where there are none, a caption where the description is empty, our own tags under `Almanac/`.
- **Remember it before it happens**: albums and stacks in `change`, tags, stars and captions in `written` (`done=false` until it is through). A job that was cut
  off runs again and must end the same.
- Everything can be taken back, and taking back leaves alone what a person changed since.
- A key belongs to one person: check `api.me()`. An admin's key cannot act for others. Never ask for `asset.delete`.
- Visible to whom? `db.visible_to(user, ids)`, `db.opens(user, album)`. Left out always: deleted, locked, and hidden photos.
- A new right means a line in `deploy/roles.sql` or `roles-write.sql`, a check with `has_table_privilege` so that an older login still works, and a word in `docs/install.md` under Update.

## Traps, all met for real
- **Immich loses tags that are written one after the other.** After each change it writes a file beside the photo and reads it back later; when two overlap, the
  older list wins. With one call for each tag only about a third of the photos kept all of theirs. So: stars and caption first, then **all tags of a photo in one call**
  (`probe_tags`). A few still get lost: `heard.py` sees it and puts them back, twice at most.
- **So a difference is not yet a person's wish.** It counts only once our own write was seen there (`last_seen`), not within 15 minutes of it, and not when other
  tags are missing too. This was learned from photos that lost their print pick because Immich had dropped the tag.
- Immich does not tell who added or removed a photo in an album. If only the owner may, it was them; otherwise nobody in particular.
- It drops its lock on a field after writing the file, so "locked" does not tell what a person set.
- Phones miss rows of long transactions: one short transaction for each change.
- `geodata_places` is made anew now and then and loses its grant; vectors can be `vector` or `halfvec`.
- What is uploaded through a shared link belongs to the owner of the link.
- Never an index, trigger or column in Immich's schema.

## A new Immich version
Set `IMMICH_VERSION`, recreate the testbed, compare its schema and API with what `docs/research` says, run all probes, look at an album in its web page and app. Only then
add it to `SUPPORTED_VERSIONS` in `source/db.py`, and name it in `docs/install.md`. Until then Almanac stops by itself with that version, which is right.
