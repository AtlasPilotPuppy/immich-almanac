# The page an admin works with

Whoever looks after the photos of a family or a club uses this page; the others meet the results in their own Immich. So it is a console for one
server: it starts work, shows what it costs and how far it is. Of other people it shows numbers, never pictures.

## Who may use it

- The first person is named when the page is started (`almanac serve --user`). They need not be an admin of Immich.
- They let others in by name, on the People page. Everybody let in may look, choose, rate and name.
  What costs money is paid with credits, and *managers* look after those (see [Credits](#credits)).
- Everybody signs in the way they sign in to Immich (`almanac/web/access.py`): the page asks Immich which ways it offers, and shows the same. A password
  goes to Immich, which checks it, and is not kept. The button of a provider (OAuth) leads there and back through Immich, so Almanac needs no client of its
  own; the provider only has to know one more address to send people back to: `<address of this page>/signin/back`, added to Immich's client.
  Which account that opens is up to Immich, by the link between the two or by the same email. For a start page, `/signin?go=1` presses that button at
  once, and whoever is signed in already goes straight on.
- The session opened in Immich is closed again at once. Our own lasts 30 days without use; the database keeps only a hash of it.
- Access is looked up at each request, so taking it away, or deleting the account in Immich, ends it at once.
- Each person looks with their own eyes: photos they cannot open in Immich do not show here either.
- Five wrong passwords for one login from one place mean five minutes of waiting there. Fifty from everywhere together do the same for that
  login. Whoever signed in from a place before is spared that there. Behind a proxy give
  its address with `--behind-proxy` (`ALMANAC_PROXY` in `deploy/.env`), or everybody counts as one place. `private` means any private address, the
  rule Immich has too, and is for a page that only this machine can reach. That is all the address is used for: nobody is signed in by a header. What changes anything must come from the page itself (`Origin`).

## A run

Everything that costs money belongs to a run (`almanac/work.py`, table `work`).

| State | What happens | Leaves the server |
|---|---|---|
| planned | on the page: which period, whose photos, which steps, who looks first. A first price at once, counted where libraries are sorted, else estimated | nothing |
| sorting | the runner sorts what is not sorted yet, group by group. Broken off, it goes on where it was | nothing |
| ready | the exact price, who gets what, and a limit in USD | nothing |
| asked | it costs more than the credits of whoever started it, and waits for a manager | nothing |
| line | another run is being sent; this one starts by itself when it is its turn | nothing |
| sending | scores, then labels, then texts, since each step needs the one before | what the page named, to the providers it named |
| look | contact sheets wait for somebody to look at them; other runs go on meanwhile | nothing |
| paused | by whoever started it or a manager; at the limit; when the credits or the budget are used up; or because most answers fail | nothing |
| done, stopped | what is done stays. What was not sent can be asked for again | nothing |

- **One is sent at a time.** Each person can plan one, and the others stand in line. Runs that start by themselves go last, and a manager can let one go first.
- **Only what is new**: a second run over the same period costs nothing for what is done.
- **The limit is kept by the ledger**, in the same transaction that books each call at its highest price. The budget for everything stands above it.
- **The queue hands out jobs of a run only while it is being sent.** A job taken just before a pause is stopped by the ledger.
- **A person's no to the cloud holds**, whatever an admin asks for.
- **A trip belongs to the day it began**, so that a period never cuts one in two.
- **Nothing paid starts by itself** unless a manager switches that on, with a limit for a month. Then the runner starts a run when enough new photos have
  come together. It is in the list like any other. Looking for new photos and sorting them is free, and goes on without it.

"Who looks first?" matters when somebody works for others: they can only look at photos they can open in Immich. The others can be let in and look at
their own; or their sheets go after the local privacy filter without a look; or they are not sent. The page says so, and whoever starts the run decides.

**Only a person or a started run releases a contact sheet.** Sorting and drawing never do, whatever the settings file says. `looked_by` keeps whose eyes
saw a sheet: a run that wants a look accepts nothing else, and stopping a run takes back what it had let go without one.

## Credits

Whoever starts something that asks a model pays for it with their credits (`almanac/credits.py`). Everything else is free.

- **Managers** are the admins of Immich, the person who set the page up, and whoever those name on the People page. They need no credits: only the budget for
  everything stops them. They give credits, answer requests, set the budget, and may pause or stop any run.
- **A pool to use up.** A manager gives an amount to one person or to several at once and, if wanted, more on the first of each month. What is not used stays. Somebody new has nothing
  until they are given something. An amount below zero takes some back.
- **Not enough?** Then there is "Ask for approval" instead of the start button, with room for a note. The managers see the price, the dates, the number of photos and the note; the name of a
  trip only if they were on it. With a yes the missing part is given (the price and a tenth more, or less if the manager says so) and it starts by itself. Without an answer a request ends after 30 days.
- **The ledger checks each call** against the person's credits, the limit of the run and the budget, in one transaction. A run that has used up the credits pauses, and one can ask again.
- **Work that starts by itself** uses nobody's credits. It has its own limit, and stops before it would use what people were given and have not spent.
- **Given and not spent** stands next to what is left in the budget, with a warning when it is more. Credits promise nothing beyond the budget. The budget can grow by an amount each month too.
- **Whose photos?** With credits one can work on one's own photos and on those of people whose trip photos are added for others anyway, on trips one was on. A person's no to the cloud stands above everything.
- **Everything is written down**: who gave what, when and why. Each person sees their own list, managers all.
- **Mails** go to managers about new requests (at most one an hour), when 80% and 100% of the budget are used, and when a run stands still, pauses at a problem or waits for a look (also to whoever started it), and to whoever asked, with the answer. Each can be switched off per person. They
  need the mail settings of Immich, and a key of the person they go to.

## Cheap steps often, dear steps seldom

| | How often | Setting |
|---|---|---|
| Stack RAW and JPEG | every minute | `pairs_every` |
| Look for new photos, sort them into trips, choose photos. Free | every hour | `look_every` |
| Score and label, in a run by itself | at most every 12 hours, when enough have come (`least`, `longest`) | `every_hours` |
| Captions, key pictures, titles and texts | with such a run when a trip is over (`over`); or with each run, once a day, once a week, or only when somebody asks (`asked`) | `write_every` |

Each step builds on what is there, so the later ones can come at any time: a run by itself starts for the writing alone when there are new labels
nobody has written about, or a trip has ended. On a trip's page **Write them now** shows how many texts are missing and what they cost, and has them written.
A free look waits while a run is sending, but not for a run that waits for a person.

**A trip that still goes on** (see [trips](pipeline/moments-and-trips.md#a-trip-that-is-not-over)) is scored and labelled as it goes. Its title, text and key pictures wait for its
end in every run, also in one that somebody starts. Only its occasions can be written about before, if the setting says so.

**An album that grows** (`almanac/live.py`). Whoever makes the album of such a trip can let it take in new photos: one yes, and each look adds the best new ones.
Nothing people saw in it goes away again, except what one of them takes out. Its name follows the dates, unless somebody typed one. When the trip is
over and written about, the album is chosen once more as a whole, gets its title and text, and stays as it is. If no words come within a week, it ends without them. What was
changed in Immich always stands, and an album deleted there is not made again. Everything that is added is checked first as for any album: shared with all of them, and not held back.

## Three processes

| Process | Does | Holds |
|---|---|---|
| page (`almanac serve`) | shows, and writes down what an admin decides | read access to Immich's database |
| runner (`almanac watch`) | sorts, plans, lays out jobs, checks again what may be sent | the same |
| worker (`almanac work`) | calls models, makes albums | the keys, no access to Immich's photos or tables |

Runner and worker say every few seconds that they are there (`alive`), and the overview shows it. The numbers of the console have a database
connection of their own, so they answer while the rest is loading.

## Pages

The new pages are in `web/`: Next.js, exported as plain files, with shadcn/ui, Recharts and Tailwind. `almanac serve` hands them out and answers under
`/api/`. So there is no second server that could hold a key, and one address and one login for all. A browser may load and send nothing elsewhere
(`Content-Security-Policy`); the fonts are part of the files.

| Page | For |
|---|---|
| Overview, Runs, Costs, People | the work: what is going on, what it costs, who may come in |
| Requests | what waits for a manager's yes, and what was answered; everybody else sees their own |
| Rate photos | a slider for the quality, one for what a photo expresses, one for each detail |
| From Immich | what people changed in Immich about albums made here: suggestions to take or ignore, and what counted by itself, to undo |
| Trips | everything found, the latest first, and tabs for proposals to decide, big moments (near home, or without a known place), and albums: name, text, photos, prints, number of key pictures |
| Captions | what was written, and who writes |
| Quick look | contact sheets before they are sent |
| Held back | what looks private, what somebody kept private (only for the owner, who may think again), and what is no memory: screenshots, documents, photos of a screen or of film |
| Tags | what the models saw, and what a person says instead |
| Queue | what waits, for whom or for what, what failed and why, and "Try again" |
| Faces | who was on trips with somebody, to search and sort: guests, their address and whether they get albums; people with an account; faces still to name; which faces are one person, with a list of faces that may be somebody known, joined with one click and undone with another; a name somebody has already joins the two, or keeps them apart if it is somebody else |
| A person (from any face) | your photos of somebody, and what goes with them: who else is in them and on which trips, as two rows of faces and trips or as a grid of who was where, whichever one prefers. One picks somebody, a trip or both, and the photos follow; the best ones, what was written about occasions with them, places, years, their address. Only from photos you can open, worked out when you look |
| Map | every photo somebody can open and whose place is known, by person and year |
| Who, when, where | the trips on a map, with "all together" or "any of them", and views that each person chooses for themselves: life lines, replay, companions, people and places, weeks together, what stands out, timeline |
| Settings | where to begin, money, defaults for everybody |
| About you | what one person tells about themselves, and what may be sent |
| Library check | what is missing in the library, people to name, stacks |

- **Each line of a price opens** and says what one gets, what is sent, and why that model does it. "What does a run do?" tells the order of the steps.
- **Where to begin is a setting** ("Start with photos from"), not a rule: a first day, or everything. Without it, all photos count. Moved to an earlier
  day, older photos are sorted next, for free; moved to a later one, what was sorted stays. `date_floor` in the settings file is only a floor below it.
- **What is held back is shown where it is missed.** The album of a trip has a tab "Private" next to "Stays out", with the reason on each photo. They are blurred until tapped. "Add to album" says that it
  is not private and takes it in, in one step; "Not private" leaves the choice to the score. What somebody else kept private is shown to nobody but them. The check itself is not looser: on one library every
  photo that a person had kept private scored lower than most of the harmless ones, so no other limit would have been safe. What was cleared may go to the models with a later run, and the tab says so.
- **What is still to come has a sign.** New in Immich and not sorted yet: a clock and no picture, because nobody checked it. Waiting for labels, a score or a caption: a tag, an hourglass, a pen. A pause where a
  person, money or a key is needed, with the reason in words. The tab "Waiting" is there only while something waits.
- **Guests may add photos**: for each album not at all, after a look (the default), or at once, and for each guest alone. It can be changed at any time, also for links that are out: the address stays. What they
  send after a look waits in an album of their own in Immich and under "From guests", with name and score. Anybody on the trip can take them in, one by one or all good ones at once.
  Switched off for the whole server, it closes the links that are out too. Closing one needs the right `sharedLink.update` on the album owner's key. Without it the link is
  deleted and another one made, which the page asks you to send.
- **Photos that look the same lie in a pile**, under the best one or the first. An answer counts for the whole pile, and opening it allows one for each. Every order can be turned round.
- **Look for new photos** on a trip sorts only the libraries of that trip, at once and for free.
- **The overview counts every photo once**: sent, still to send with its price, done without a model, held back, not sorted yet. The number of images alone suggests a cost that never comes.
  The bar, the tiles and the chart over time read one count. It is made anew within a minute when something was sorted, scored or decided, else every ten minutes, and the page says how old it is.
- **Images over time has two readings**: how far Almanac is with them, and whose they are. By decade, year or month, back to the first photo, as numbers or shares, for everybody or one person, and as one small chart for each library.
- **Scans of old pictures** count on the day of the picture if somebody gave them its date (their file was written more than a year after it). Else they are dated when they were scanned, and belong to no day.
- **Held back** lists what may be private on the days of your trips, or on all days; the overview says how many are where. What the filter cannot name is called Unclear. *Privacy filter* in Settings: careful holds back whatever might be private; balanced compares with everyday scenes first (`tagger.closer`) and holds back far fewer, and is stricter where there may be bare skin.
- **Still to send** counts as a run does. The runner writes down which photos a run passes over (`quality.score.settle`, `almanac.passed_over`): those that look like one that goes for them, and those a person settled. *Set aside* are photos with a wrong date and those archived in Immich: they do not wait to be sorted. *Still to pay* names photos, labels and texts one by one, and says whether the open run does them.
- **Held back answers at once.** One question brings the piles and the first page, the page after it is fetched meanwhile, and a save shows it while the answers are written. Trip days are listed once (`pipeline._HELD`), and the RAW and finished versions of a shot are looked up by name (`db.versions`), not by reading libraries.
- **How much is still to write** is counted from the trips once a minute while texts are lined up (`work._check`, `work._ahead`), with the cost and, at the pace of the last ten minutes, the time.
- **A long sort gives way.** Measuring an old library takes an hour. It is saved every 400 photos, the page says how far it is, and it steps aside when a run has something to send. The cost of what is not sorted yet is a guess and is shown apart.
- **A trip shows its photos one by one**, not a drawing of them, so that one held back later takes only itself away.
- **Texts are put aside** when the contact sheets they were written from are drawn again with other photos. The next run writes them again, and its
  price says so.
- **Who is in it**: each trip shows the faces recognised in it. A face opens a window with that person's photos from this trip and from all others, their trips
  and what was written about occasions with them; from there one goes on to the next person or to the page about them. A face without a name opens in large,
  with all others of theirs, and gets a name and, if wanted, a mail address in one step. The same card says who gets the album: a click for those with an account, and for
  all others an icon under their face that makes them a guest. An address is kept with the face, so it is asked for once and known on every trip.
- **Who is on it** (`almanac.tagged`): Immich makes a person of a face only after several photos of it, and misses faces under helmets or from the side. So a
  trip also asks about faces Immich made nobody of (alike ones together, in two photos or more, or large on one), and on any photo somebody can be added by
  hand, with or without a face. They then count like everybody else: on the trip, on their own page, as a guest of the album, and for names in texts written
  later. Faces that look alike are only suggested.
- **Immich learns them too** (`almanac.known`): with a face, whoever is named becomes a person in Immich, or gets the face if they are there already. From
  then on Immich recognises them by itself: on each new photo, and on older ones it knew nobody for, which it tries again when new photos arrive. One face is
  enough; several from different sides help. Each library has its own people, so it is done in each where they are on a photo, with its owner's key
  (`person.create`, `person.update`, `face.read`, `face.update`; until a key may, or while Immich refuses one that was just replaced, it waits and says so). A face that Immich or its owner gave to somebody is
  never touched, and what is said in Immich later counts here. Immich has no way to take a face from somebody without giving it to somebody else: so then one
  says who it is instead. Somebody added to a photo without a face stays in Almanac. When Immich makes a person of the same faces by itself, the two are joined.
- **A photo in large** is the same everywhere: arrows, arrow keys or a swipe go on, F or the button fills the screen, and the faces can be shown on it. On a
  trip it also tells the scores and lets one choose, whether opened from the top of the page or from "What goes in".
  What it says can be corrected there: the two scores, each reason behind the album score (taken away, added, or given back), how much the occasion mattered,
  the kind of photo and the tags of its occasion. A person's word counts at once in the numbers, stays when the choice is made again, and can be taken back.
  Who is in the album changes with "Choose again".
- **Why a photo stayed out** (`almanac.left`): a chosen photo with others of the same view looks like a pile. It opens into a strip: the chosen one first, then
  the other photos and the frames of the very same shot. Any of them can be compared side by side with the chosen one and taken instead, or both. "Stays out"
  can be filtered by reason, and "Whole moment" shows all photos of an occasion with the chosen ones marked. A score with ~ is not the photo's own: it is a
  guess, or taken from a photo that looks the same.
- **Open in Immich**: every photo in large has a button to the same photo in Immich, and a trip one to its album, on its page and on its card; the albums people made themselves have one too. Only for whoever can open the
  album in Immich, and only while it is there. They need Immich's public address, which
  the page takes from Immich's settings (or `access.address`). The other way round, `link_albums` ends the text of an album with the address of its page here.
- **Immich gets the words too** (`publish/scores.py`): with `write_words`, captions go into empty descriptions, so that Immich's search finds them. A photo
  gets its own caption; what is written about an occasion goes to its best photo only. With `write_back`, what was done becomes a tag as well
  (`Almanac/Activity/Paragliding`), from the lists everybody has and never from a tag somebody made up. Switched off, all of it is taken away again.
- **And what people do in Immich counts here** (`almanac.heard`). Looked at every minute, only for albums made here:

  | In Immich | Here |
  |---|---|
  | a photo is taken out of the album, or put in | it stays out, or in |
  | the name or text of the album is changed | the trip has it too |
  | the owner gives stars | they are the photo's score (5 stars: 9) |
  | the owner makes it a favourite | it goes into the album |
  | the owner writes a description | these words stand before all others |
  | the owner adds or removes `Almanac/Print` | it is a print, or none |
  | somebody likes a photo in the album, or comments | told, and a like can make it a print |

  What owners do with their own counts at once. Immich does not say who changed an album that several people may change, so there it is a suggestion, unless an admin lets
  it count (`take_changes`). The first look only remembers how things are, and what Almanac wrote itself is no news. Undo changes it here, never in Immich.
  Immich needs a while to take in what is written, and sometimes loses a tag. So a photo Almanac has just written to is looked at again after 15 minutes, tags, stars and captions that
  never arrived are put back (twice at most), and only what was seen there before and is gone now counts as somebody's choice.
- **Costs**: spending by day and step, by person (managers), one's own credits, by model, how the photos scored, and what a whole library would cost.
- **Rate photos**: a slider for the quality, one for what it expresses, and one for each detail. A small mark shows what the server said, so that one
  corrects only where one disagrees. Keys 0 to 9, T for ten, N for next.
- A colour belongs to a step (scoring, labels, texts) wherever it appears, and is never the only sign.

The image builds the pages itself. By hand: `cd web && npm ci && npm run build`; `ALMANAC_WEB` says where they are, if not in `web/out`.

## Before others can reach it

1. **An address with HTTPS**, since people type their Immich password. By itself the page listens on this machine only, where a secret address works as the
   first person's login (`ALMANAC_PAGE_SECRET` keeps it the same). With `--host` it listens elsewhere, and then there is no such address.
2. **Answers by tomorrow** at half the price where a provider offers it: see [costs](costs.md). The page already shows what it would save.
3. **Proposals in each person's own Immich**, and best-of sets: these need one key per person.
