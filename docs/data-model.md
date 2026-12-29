# Data model (`almanac` schema)

Implemented in `contracts/migrations`:

| Migration | Tables |
|---|---|
| `0001_init` | `user_setting`, `job`, `run`, `change`, `model_call` |
| `0007_chapters` | a trip's kind (trip, journey, chapter, day) and the journey it is part of |
| `0008_captions` | what is to be written (occasions, key pictures, album texts) with its card of facts, and what each writer made of it |
| `0009_caption_sheets` | the exact contact sheets that were allowed when a caption was laid out |
| `0010_caption_basis` | how much about places a caption tells, which providers a go-ahead named, photos held back for good |
| `0011_voices` | the voice and wording of each text, whether names and signs were told, and why a caption was not written |
| `0012_text_told` | whether the writer of each text had been told names and signs |
| `0006_typed_words` | whether a person wrote a trip's words; accepted words are let go when an approval is undone |
| `0005_answer_photos` | which photos an answer was made from; checked before an answer is used in a shared album |
| `0004_go_ahead` | who allowed a set, and when that was last checked |
| `0003_held_back` | `reviewed_asset`; why a photo is held back; what a trip preview shows |
| `0002_pipeline` | `user_setting.profile`, `moment`, `moment_asset`, `refused_asset`, `answer`, `trip`, `trip_asset`, `trip_moment` |
| `0013_keys_and_judge` | who said yes to an album, what an occasion weighs, what the judge said of a text |
| `0014_typed_by` | whose words an album has |
| `0015_quality` | measurements of a photo, and photos a person is asked to judge, with the answers |
| `0020_quality_draft` | the critics' draft of each judgement, for a person to correct |
| `0021_quality_go_ahead` | which of those photos may be sent to the critics, by whose word and to whom |
| `0016_prints` | which photos were taken of old printed photographs |
| `0023_picks` | what of a trip goes into its album, what is worth a print, and why |
| `0024_photo_score` | what the critics think of each trip photo, with whose yes; how a library looked at the last build; one word per person and photo |
| `0025_score_stopped` | who took back the yes for a photo that was not sent yet |
| `0026_instance` | defaults for everybody, set by an admin on the page; tokens the provider still knew |
| `0027_batches` | since when new photos wait for enough others |
| `0028_keys` | how many key pictures a person wants for a trip |
| `0029_work` | runs an admin starts, with their limit and how far they are; which jobs and calls belong to one; signs of life of runner and worker |
| `0030_access` | who may use the page and who is signed in; whose eyes saw a contact sheet |
| `0017_stacks_first` | the frame that stands for a picture taken several times; the photos on each contact sheet, also with each answer |
| `0018_graph` | a person's knowledge graph: `node`, `edge`, and `graph_moment` with the stamp of what each occasion's links were made from |
| `0019_photo_mark` | what a person said about one photo: kind, sharpness, subject, light, whether to keep it, and which frame stands for a picture |
| `0042_whose_links` | for whom an album was linked to a trip |
| `0043_who_gets_it` | `trip.readers` and `trip_reader`: who gets the album besides the trip's people; `contact` and `guest_link`: guests without an account |
| `0044_added_later` | `late_photo`: what others added to an album after it was made; `trip_moment.late`: occasions of nothing else, which are not labelled or written about |
| `0045_kept_faces` | `known_face`: a copy of every named face; `contact.send`: whether a guest is offered albums; `album_mail`: mails to those with an account |
| `0046_same_face` | `same_face`: two faces somebody said are one person; the opposite of `not_same` |
| `0047_ask_first` | `same_face.waiting`: whose yes a join still needs; empty means it counts |
| `0048_named_by_others` | `person_name.said_by`: who named a face in somebody else's library; empty means its owner did |
| `0049_tagged` | `photo_person`: who is on a photo by the word of a person, with the face if one was found; `somebody`: people of whom Immich made no person |
| `0050_weight_said` | `moment_weight`: how much an occasion matters by the word of a person |
| `0051_known_there` | `known_there`: which person of Immich somebody named by hand is, in each library; `face_given`: faces given to them there, or waiting for it |
| `0052_under_way` | `trip.open_until`: until when a trip counts as still going on; `live`: its album grows with it; `wrote_at`, `wrote_open`: when it was written about last, and whether that was before its end |
| `0053_credits` | `money`: who manages, who gets mails, what comes each month; `credit`: each amount given, by whom and why; `request`: what waits for a yes; `payer` on runs, jobs and calls: whose credits they use |
| `0054_heard` | `heard`: what people changed in Immich, whether it counts here, and what was before; `last_seen`: the stars, favourites, descriptions and print tags of photos in our albums at the last look; `written.words`: the caption written into Immich |
| `0055_quicker` | indexes for what is asked before each paid call and each scored photo |
| `0056_settled` | `written.again`: how often tags, stars or a caption that Immich lost were put back; twice at most |
| `0057_guests_wait` | `trip.guests_add`: whether guests add photos to an album, after a look or at once; `guest_link.inbox_id` and its link: the album in Immich where theirs wait; `late_photo.guest`, `waits`: who sent a photo, and whether somebody still has to decide |
| `0058_passed_over` | photos of trips a run does not send although nobody scored them, and why; `watched.passed`: what that was worked out from |
| `0059_replaced_link` | `guest_link.replaced_at`: when a guest's link was deleted and made anew because Immich would not close it for uploads |
| `0060_rerun` | `job.rerun`: asked for again while it was being done, so it is done once more after that |

`moment` belongs to one owner, `trip` to a group (`members`). `answer` holds one row per moment and model, and
`person` for a correction, which always wins. Ids are hashes of the owner or group and the first photo, so a
rebuild keeps them; a trip a person renamed or decided keeps its id even when earlier photos arrive.

Planned:

Each stage adds its tables in its own migration. No foreign keys into `public`.

| Table | Key | Holds | Stage |
|---|---|---|---|
| `asset_feature` | asset_id | owner_id, source checksum, PDQ hash and quality, blur, exposure, flags (screenshot, document, scan, sensitive), aesthetic score, model versions | quality |
| `hash_band` | (band, value, asset_id) | banded PDQ lookup | similarity |
| `group_stack` / `group_stack_asset` | id | owner_id, kind, primary, score, published Immich stack id | similarity |
| `event` / `event_moment` | id | multi-day events near home, across a group | moments |
| `home_location` | (owner_id, from_date) | inferred home cell | moments |
| `inferred_location` | asset_id | lat, lon, source asset, confidence. EXIF is never changed | moments |
| `score` | (asset_id, kind) | value, producer, run_id | ratings |
| `decision` | (asset_id, prompt_version) | the `decision` schema output | cloud |
| `recap` | id | subject (trip, month, year, person), asset list, text, published album id | highlights |
| `date_proposal` | asset_id | proposed range, evidence, status, original value | history |

The embedding model and dimension differ between instances (Immich 4 defaults new installs to
a 768-dimension model), so read them at run time.

Derived rows record the asset checksum or model version they came from, so a changed input or
model marks them stale. A reconcile job deletes rows whose assets are gone.
