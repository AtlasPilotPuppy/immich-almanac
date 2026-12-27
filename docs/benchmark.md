# Benchmark

What the first full run did, as the mark for later ones: everything since 2022, for all people of one server, on 26 December 2026.
Any run gives the same numbers, free of charge:

```
python -m almanac benchmark RUN > run.json
python -m almanac benchmark RUN --against run.json
```

The output has counts, rates and prices only. How many photos a library has stays out of this file; keep the output in `local/`.

## Price

| Step | By | USD per 1,000 | Said before the run |
|---|---|---|---|
| Score a photo | HY4 Flash, for 75% also GLM 5.3 Flash | 0.22 | 0.22 |
| Label a contact sheet | GPT-6.1 Terra; HY4 Flash for what Terra refused or was unsure of | 0.76 | 1.1 to 1.6 |
| Write a text, the judge's check included | Terra; GPT-6.2 Sol for special trips; judge GPT-6 Luna | 1.22 | 1.5 for an occasion, 1 to 7 for the others |

The run cost 31% less than the price shown before it. Of the money 54% went to writing, 26% to scores and 20% to labels.

## Quality

| | This run |
|---|---|
| Sheets refused by the first model, labelled by the second | 14.2% |
| Sheets a second model was asked about | 7.8% |
| Sheets without any activity | 1.5% |
| Scenes per sheet | 2.7 |
| Texts with a flag | 8.9% |
| ... for a name that is not in the facts | 8.8% |
| ... for a claim the judge does not find in the facts or the picture | 0.11% |
| Given to the wrong person, or the event missed | 0 |
| Quality said by the judge, 0 to 3 | 2.11; the weakest tenth 1.78 or less |
| ... occasions, key pictures, albums | 2.14, 2.00, 2.21 |
| ... place known, nearest place told, no place | 2.10, 2.08, 2.00 |
| Tries per text | 1.04 |

Albums: the middle one has 20 photos, 17% have fewer than 8, and long trips run to several hundred. That is too many to look through.

**Mind:** the judge is a model too, and catches 4 of 5 invented events and 3 of 5 wrong people (`judge.py`), so its zeros are not proof. How often the labels
and scores of this run agree with a person is not measured: of the sheets a person labelled only 11 were in it (7 with an activity in common), and
none of the photos a person scored.

## Time

About three hours from the yes to the end, of which 41 minutes had answers coming in. The rest was preparing, waiting for a person
at the contact sheets, and two stops by errors that are mended since. Nothing failed for good.
