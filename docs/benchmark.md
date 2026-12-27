# Benchmark

What the first full run did, as the mark for later ones: some years of photos, for all people of one server, in December 2026.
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

Albums of long trips ran to several hundred photos. That is too many to look through, and has a limit since.

**Mind:** the judge is a model too, and catches 4 of 5 invented events and 3 of 5 wrong people (`judge.py`), so its zeros are not proof. How often the labels
and scores of this run agree with a person is not measured: hardly any
of the sheets and photos a person had judged were in it.

## Time

Most of the time went to preparing and to waiting for a person at the contact sheets, not to the models. Nothing failed for good.
