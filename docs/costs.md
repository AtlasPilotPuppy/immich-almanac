# What it costs

The settings page shows this table for the libraries on this server, with their own numbers (`almanac/costs.py`). Two figures are easily
mixed up: the price of a million photos **sent**, and of a million images **in the library**. Most images are never sent.

## How many are left at each step

| Of 100 images since the start date | |
|---|---|
| all | 100 |
| after received pictures, papers, private ones and repeated frames are out | 37 |
| on a trip | 15 |
| scored: the best frame of each view, if the server thinks it worth a look | 12 |
| contact sheets for labels and captions: one for an occasion of four pictures or more | 1 |

Measured on two libraries with 54,000 images. Another library will differ, above all in how much of it is trips.

## What each step sends

| Step | Who | What is sent | USD per 1,000 sent | USD per million images in the library |
|---|---|---|---|---|
| Read, hold back, stack, occasions, trips, places, weather, knowledge graph | this server | nothing | 0 | 0 |
| Score | HY4 Flash; GLM 5.3 Flash only near the line of the album | one copy of 512 pixels | 0.22 | 25 |
| Label | GPT-6.1 Terra; HY4 Flash only where it was unsure | one contact sheet of up to 12 thumbnails | 1.1 to 1.6 | 12 to 18 |
| Caption the occasions | Terra | the same sheet and the facts | about 1.5 | 17 |
| Key pictures and album texts of ordinary trips | Terra | one copy of 512 pixels; text only | about 1 | 3 |
| The same for special trips | GPT-6.2 Sol | the same | 4 and 7 | about 25 |

Together about **$100 for a million images**, once. After that only new photos cost anything. Before these rules scoring alone was
$1.04 per 1,000 photos.

## What keeps it low

- **Stacks first.** Of frames that show the same, only the best is sent. Photos alike at 0.93 on one occasion count as the same: of 696 photos scored
  under the old rule, 86 were such doubles. The others inherit the score, a little lower, so that they never take its place.
- **Not worth a look.** Below 5.0 by the server's own guess nothing is sent. One in 25 photos that were chosen later lay below that, and none of the best.
- **A short question.** Only what an album is chosen by: score, feeling, kind. 1,200 tokens instead of 3,900, and no names. On 42 photos it led to
  the choice of a person 38 times, the long one 41 times; that one is flattered, since the person had corrected its drafts.
- **A second opinion only where it counts:** within 0.6 of the line of the album, or nearly priceless. That was 6 in 10 photos, and gave the same
  choices as asking both every time.
- **The start of the question is kept by the provider.** Everything that is the same for each request comes first, and is marked (`marks_cache`). Without
  the mark OpenAI kept the whole request, photo and all, at 1.25 times the price: $3.73 for 1,000 sheets. With it 80% of the tokens cost a twentieth: $1.08.
- **Enough at a time.** A run that starts by itself waits until enough new photos of all people together have come (`least`: automatic, or chosen on
  the page), or until the first has waited for so many days (`longest`). Every run has a limit of its own: see [the console](console.md).
- **The dearest model writes for special trips only,** and as many key pictures as the trip is special: the root of its days, 2 for each big day and each
  occasion with a birthday, feast or ceremony, up to 6 for standout moments and up to 3 for occasions with one's own people (`compose.rank`). A quiet weekend gets one or
  two, by Terra; a great journey up to 30, by Sol. A person can change the number for each trip, and an admin for everybody.
- **Never twice.** Answers are kept by the hash of the request, so a rerun is free. The budget is checked before every call.

## Batch and other ways to wait for a lower price

Checked on 2026-12-26 in OpenAI's documentation.

| Way | Price | Models | Mind |
|---|---|---|---|
| Flex (used for Terra) | half | Terra, Luna; **not Sol** | answers in seconds so far; OpenAI is winding it down, without a date, and will not add new models |
| Batch | half | all three | up to 24 hours. The requests, with the pictures, are stored as files until they are deleted; results expire after 1 hour at the earliest. Not eligible for zero data retention |
| Background, 2 or 8 hours | 30% or 40% less | all three, Responses API only, beta | no files; allowed with zero data retention |
| Fireworks Batch | - | - | paused when last checked |

So Batch would save nothing on Terra today, and half of what Sol costs: about $12 per million images. It becomes important when Flex ends.
**Plan:** a choice for the whole server, "How long may it take?": now, or by tomorrow at half the price. The page says what that means: the pictures lie in
files at the provider for up to a day, and are deleted as soon as the answers are here. In detail:
1. A job kind `batch`: collect what is waiting for one model, reserve the price of each request in the ledger, upload, create, note the ids.
2. Look every ten minutes. Answers go through the same checks and the same storing as today. Unfinished ones go back into the queue.
3. The checks before sending (still shared, not held back, not refused) are made when the file is written. What is taken back later can only be ignored
   when the answer comes, not unsent: that is new, and the page has to say so.
4. Delete input and output files at once, and note in the ledger that they are gone. A file that could not be deleted is tried again and shown.

What a whole run cost in the end is in [benchmark](benchmark.md).
