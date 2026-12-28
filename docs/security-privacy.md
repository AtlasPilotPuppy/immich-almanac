# Security and privacy

## Consent
`consent_mode` sets the instance default (`opt_in` or `opt_out`); `almanac.user_setting` overrides
per user. The gateway checks every owner whose data a request carries, before the cache, so
withdrawing applies at once. One refusal blocks a shared contact sheet.

## What may leave the server
Previews or smaller, and the context block: date, place at the level the user chose, local tags, and the names
of activities they added. Never originals, emails or face embeddings. People's first names only go to the writers of captions, and only when approved.

By default a person first looks at each contact sheet. Their go-ahead is tied to the hash of that exact file, and the
worker checks the hash, the consent and the budget again just before sending. A set held back stays back: the refusal is
kept per photo, so it survives a rebuild. If a moment's photos change, it needs a new look.
The worker sends a set only within ten minutes of the last check that whoever allowed it may still see every photo in it. The
open page renews that check, so closing it for longer pauses sending.

## Local sensitivity gate
Before any upload, a local check holds back likely nude, bathing, or medical images and documents
that show identity or bank details. When unsure, keep it local. A CLIP-prompt
version holds back many harmless screenshots and papers, and will still miss some private photos. This is not a reliable classifier:
say so to users. People can go through what it holds back and release photos
([how it works](architecture-review.md#the-privacy-filter)). Providers may flag innocent family photos of children and retain flagged images
even under zero data retention.

## Family sharing
Adding one user's photos to an album another can see discloses them. A pool therefore holds only photos every
member already sees in Immich ([decision 0005](decisions/0005-shared-pools.md)), checked again at approval.

Photos that somebody else put into a shared album of a trip stay on the server, unless it is told otherwise (`send_shared`, off by default). Then they are sent like
those of the people on the trip, with three limits: only photos that are in the shared album, no contact sheet with anything else of that person on it, and
never against that person's own no to the cloud. Tell the people on the server before switching it on.

**Photos somebody did not share.** A trip's page says how many photos somebody else took while with the people on it: from occasions where one of them was
recognised, or close in time and place (closer in a large city). The usual way is to ask that person. With `admins_lend` (off by default) an admin of Immich (not just anybody with access to the page) can say yes for
them: Almanac makes a shared album with these photos in that person's Immich, with their key, and records who said so (`almanac.lent`). From then on they count like
any shared photos. Photos held back as private are never offered, and it can be taken back: the photos leave every trip and the albums Almanac made, and the shared
album is deleted, or, if somebody added to it, only these photos are taken out. What is held back after the yes does not go either.

**Added by themselves.** For people an admin of Immich chose on the People page (`auto_add`, nobody by default), and for whoever switches it on under About you, the photos
they took on a trip count for the others who were on it, without asking each time. When the trip has a shared album they are asked into it, see all of it, and their photos are
added with their own key; an album that is in Immich already follows by itself. A person's own choice stands above the admin's: with a no their photos leave other people's trips at
once, and nobody is asked into an album that holds photos of somebody who said no. Only admins of Immich change the settings that let people see or send more.

**What people say about a trip.** Albums linked to a trip give their names to the caption writers, and so does what somebody says a day was. Both are only sent where names may be.

**One person in several libraries.** Immich recognises faces for each account alone. With `same_people` (off by default) the average faces are compared on this server, so a
name one person gave is used for the same face in another library: in titles, in captions, for who was on a trip, and for guests. Accounts that share faces in Immich itself (a cluster group) count that way without the setting.
A new name is a new fact: the next run writes the texts it belongs to again, and its price says so. Photo judges hear only names the photo's owner gave. Nothing about faces leaves the server.

**How faces are joined.** With `same_people` on, faces are joined by likeness, over all libraries and within each: 0.70 between two of them, 0.65 between the middles of two groups, and nobody in a group below 0.45. Two faces with different names in one library are never joined, and an equal name joins only faces that are alike. With all names hidden, no two people whom one library names differently were merged. What a person says on the Faces page (`same_face`, `not_same`) stands above that, and they can only say it of faces from their own library or from trips they were on.
A face in somebody else's library is joined only after that person agrees, unless `join_faces` is on for the server (off by default) or that person chose it under About you; their own choice stands above the server's. Parting faces follows the same rule: your own from any other, others' only where their owners let everybody join them. By asking, you show the other person the picture of your face in question. When somebody joins faces of two others, neither learns the name, library or picture of a face they cannot see. With `join_faces` on for the server, all of that is shown to everybody a join concerns, and the pages say so.
**Naming a face in somebody else's library** follows the rule for joining: only a face from a trip one was on, only if its owner lets others join faces, and only while
its owner has not named it. Such a name (`person_name.said_by`) is written into the owner's Immich too, so that it recognises them there; the same holds for a face named by hand on
one of their photos (`almanac.known`). Names of a kind that only one family uses, such as Momma, stay out. The owner's own word replaces it. It is shown, and may be used in texts like any
joined name, but as long as only others said it, it puts nobody on a trip and gives nobody an album, also when Immich finds that person on more photos (`known.unsaid`).
**The page about a person** is worked out for whoever looks, from photos they can open in Immich and without those held back. It opens only for a face from their own library or
from a trip they were on.
Joined faces share a name and nothing else: whose photos make one trip (`Pipeline.met`), who was there (`readers.seen`) and what may be lent (`lend.near`) count only names the photo's owner gave.

**Kept faces.** Every named face is also in `almanac.known_face`: name, average face and small picture. "Regenerate people" in Immich deletes all its people with their names; whoever is
clearly the same face afterwards gets the name back here at once, and in Immich when somebody presses the button on the Faces page. A name taken away in Immich is forgotten here too. Faces without a name that are 0.50 or more like somebody known are offered on the Faces page, from 0.55 on ticked; none is joined before somebody presses the button. Anybody can say "not the same" for somebody in their own photos. What somebody said by hand counts for faces in fewer than 5 photos too, which are never joined by themselves. Names given on the page are written into Immich only for the person who gave them.

**Who reads what the models said.** Only the people on a trip, and about a guest's photo only the guest, unless `open_words` is on (off by default): then everybody who can see the trip.

**Who gets an album.** With `gets = "there"` everybody with an account who was on a trip is asked into its album, also into albums made before. Somebody counts as there with three photos of them
under a name the photo's owner gave, or with photos of their own from the same time and place. Each is asked in once: whoever leaves, or is taken out in Immich, is not put back. If somebody whose photos are in it said no to sharing,
nobody is added.

**Guests without an account.** Names and mail addresses are kept in Almanac's database (`contact`), because Immich has no place for them. They never go to a model, and can be deleted. Each guest gets a link of their own; ending one leaves the others. **Whoever has a link can open
the album**, so the page says so, and shows addresses and text before anything is sent. Links are kept encrypted. With `mail_to = "all"` those with an account in the album are chosen for a mail as well; Immich says to which address, and it is not kept.
Faces from trips are shown only to those who were on them and can open the photos. "Always chosen" for a guest sends nothing by itself. Mail goes only over an encrypted connection if there is a password. What guests send goes through the same privacy check as all photos; what passes it may be scored by a model like any photo of the album's owner, also while it waits for a look. By default it is in no shared album before somebody on the trip took it in: until then the people of the trip see it in the guest's own album in Immich, which other guests cannot open. With `guest_upload` a guest may add photos; Immich
puts them into the library of the album's owner, so they count as the owner's, also for what may be sent to a model. They are recognised by arriving in the album in the same moment as in Immich. They say nothing about where the owner was.

**The map** shows somebody only photos they can open in Immich, without those held back, and looks each up again before showing it. Its background comes from an online service only if `map_url` is set. This server asks for it, without anybody's name,
address or photo, and keeps the pieces for a month. The service can still see which areas of the world this server looks at.

## What is written into Immich
Albums and stacks a person asked for. With `write_back` (off by default) also tags under `Almanac/` and stars on photos of these albums, each with the photo owner's own
key. Immich copies both into an XMP file beside the photo. Stars a person gave are never replaced, and switching it off takes all of it away again. The photo's own file is never changed.
With `write_words` (off by default) captions go into the description of photos in these albums, only where it is empty, and only words the photo's owner may read. What somebody writes there
later is never replaced. Names in a caption are then seen by everybody who sees the photo in Immich.
With `db_write` (off by default) the runner may do the same directly in Immich's database where there is no key: names of faces, tags under `Almanac/`, stars, descriptions that are empty. Its login has rights to exactly these columns (`deploy/roles-write.sql`), and cannot change, add or
delete a photo, an album or a person. Immich writes no XMP file for these.

## Sensitive events
Births, accidents, illness, bereavement: stored as sensitive, shown only to the owner, never put
in shared albums or titles automatically.

## Secrets and roles
Keys come from the environment (a secrets manager), never from config files or the repo.
`almanac_ro` cannot read password hashes or write. `almanac_app` cannot touch `public`.
An Immich API key needs only the
permissions listed in `deploy/almanac.example.toml`; never `asset.delete`.

**One Immich key for each person.** By default each person adds theirs on the page: Immich is asked whose it is and what it may do, a key that could do more
than needed is refused, and it is stored encrypted in Almanac's own database (`almanac/vault.py`). The secret that opens it is `ALMANAC_SECRET`, or `vault.key` in the data folder (0600), and never in
the database: back it up apart from it. With a secrets manager the worker can get `IMMICH_API_KEYS` instead, as JSON `{user id: key}`, which comes first. Keys are for making albums and nothing else: all reading goes
through the read-only database role and the thumbnails. An album is made with the key of whoever said yes. A server admin can create the keys for
people who agreed (with wider ones only for those who want stacks) by adding their hashes to Immich's `api_key` table, as Immich does itself; each person sees the key in their account and can
delete it.

Provider keys live only in the worker's container. It cannot read Immich's tables or photos, so a stolen worker sees the contact sheets, and whatever its Immich keys
allow. The page takes the Immich keys people add and shows guests' links, so it has `ALMANAC_SECRET` too: whoever takes over the page can open the stored Immich keys. With `IMMICH_API_KEYS`
from a secrets manager only the worker holds them. The runner has neither.

`almanac_ro` reads whole tables of Immich, for all people, with faces, text read in photos and locked photos; what a person may see is decided in Almanac (`ImmichDB.visible_to`). The page and
the runner can also read Immich's whole upload folder, though they use small copies only. Treat both like Immich itself.

The web page listens on 127.0.0.1 unless told otherwise. The first person lets others in, and they sign in with their Immich login: see
[the console](console.md). It does not refuse plain HTTP, so putting it behind HTTPS is up to you: people type their Immich password. Everybody let in may start paid work within their credits; more needs a manager's yes, and only managers change the budget.

## Untrusted content
OCR text, filenames and descriptions are data. Model output is validated against a schema, and
free text from a model is length-limited and never interpreted as a command.

## Captions

The models that judge single photos get a small copy, what was measured and the occasion. First names of recognised people go with it only if `judge_names_level` (off by
default, each user can change theirs) allows it for everybody whose photo it is, and the go-ahead for that photo said so. Relations are never sent.

Writing a caption sends the contact sheet a person allowed, or one of its pictures at 512 px, and a card of facts: time, light, weather, place (as much
as the person's place setting allows), labels, readable signs, and people as P1, P2 with their side of the picture. Unless `names_level` was approved, names are replaced on this server,
also in what other models wrote and in album names. A name written on something in a picture is of course visible in it. Weather files are fetched by
hour for the whole world, so no place is asked for. Taking back a go-ahead stops everything that was not written yet. A caption
records every sheet its card draws on, also those of the occasions before and after, and is neither written nor shown once one of them is withdrawn or
redrawn, a photo can no longer be opened, the place setting got stricter, or its writer's provider was not named when the go-ahead was given. Signs are
read only from the pictures that are sent, without names of anybody known, phone numbers or addresses unless `signs_level` was approved.

What a model said of a set counts only while the set still shows exactly the photos it was said of. Once a photo is taken out, the old
labels are not sent to a caption writer, the captions built on them wait to be laid out anew, and the set is labelled again if a person
allows it. What a person said of a set stays.
