# <img src="docs/images/logo.svg" alt="" width="40" align="top"> Almanac for Immich

Almanac finds the trips and big days in your [Immich](https://immich.app) library and proposes an album for each: the best photo of every moment, a title, and
captions that know where you were, who was there and what the day was about. It runs beside Immich, for everybody who has an account there.

Most of the work happens on your own server and costs nothing. Paid models see only a small part of the photos, as small copies, and only after somebody agreed
to what is sent and what it may cost.

> **Status: working prototype.** It is in daily use on one server. Expect rough edges and changes, and keep a backup of Immich's database.
> Not affiliated with the Immich project.

## What it does

- **Trips and big days** from time, place and faces, also when several people took the photos and share their libraries. Long journeys get parts and big days.
- **Albums** with the best frame of each view, a size you choose, and picks for prints. An album is made in Immich when you say so, and shared with those who were there.
- **Captions and titles** from facts first (place, weather, festival, who is in it), in a voice you choose. Each is checked against the facts, and doubts are flagged.
- **Scores** from 0 to 10 for quality and for what a photo expresses. On request they become stars and tags in Immich.
- **People:** a page for each person with your photos together, trips, companions and memories. Faces can be named, joined across libraries, and given a mail
  address, so that guests without an account get the album by link.
- **Maps and timelines** of who was where, when and with whom.
- **Stacks** of RAW and JPEG, and of the same view taken several times, for whoever asks for them.
- **Never deletes a photo.** What it writes into Immich is recorded first; albums, stacks, tags and stars can be taken back.

## What leaves your server

| | |
|---|---|
| Without a provider key | nothing. Trips, albums, faces, maps and the server's own quality guess still work; titles are plain facts |
| With one | contact sheets and single photos of 512 pixels at most, with the facts the person allowed (place, first names, words on signs are each a setting) |
| Held back always | screenshots, documents, and what a local filter takes for private. That filter is no guarantee: it is why you can look at each sheet first |

Any service that speaks the OpenAI chat format works; the example uses OpenAI and Fireworks. Once everything is sorted, expect about **$100 per million images
in the library**, and only new photos after that ([costs](docs/costs.md)). Every run shows its price first and has a limit.
People start paid work with credits a manager gives them, and ask when they need more ([credits](docs/console.md#credits)). Each person says yes or no to the cloud for their own photos.
Read [security and privacy](docs/security-privacy.md) before you switch it on for others.

## What you need

- Immich **4.0.0 or 4.0.1**. Almanac reads Immich's database, so it refuses to run with a version nobody has tested. An update of Immich can stop Almanac until it was checked, never Immich itself.
- Docker with Compose, the superuser of Immich's Postgres once (to make a login that can only read). Everything else is built into an image.
- Little memory while idle. Sorting a large library takes several GB: the limits in the compose file add up to 12.5 GB.

**[Install](docs/install.md)**

## Read more

| Read | For |
|---|---|
| [Walkthrough](docs/walkthrough.md) | from a photo to a caption, step by step |
| [The console](docs/console.md) | the pages, signing in, runs and their limits, credits |
| [Architecture](docs/architecture.md), [data model](docs/data-model.md) | components, rules, tables |
| [Pipeline specs](docs/pipeline/), [decisions](docs/decisions/) | what each stage does, and why |
| [Research](docs/research/) | Immich, providers, prior art, quality signals |
| [Roadmap](docs/roadmap.md) | what is next |
| [Development](docs/development.md), [contributing](CONTRIBUTING.md) | tests and the isolated test environment |
| [Security policy](SECURITY.md) | how to report a problem |

MIT licensed. Data and works of others: [NOTICE](NOTICE.md).
