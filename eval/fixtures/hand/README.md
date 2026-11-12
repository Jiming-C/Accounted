# Hand-checked scoreboard fixture

A small dataset where every right answer was checked by hand. Use it to build and test the scoreboard (#22): the scoreboard has to reproduce `expected_scores.json` exactly for every file in `predictions/`.

Fictional people in a fictional town (Riverbend). Every file follows `contracts/` v1.

## What's here

| File | What it is |
|---|---|
| `reports.jsonl` | 20 raw reports: 6 hotline, 6 sheet, 5 social, 3 from 211 |
| `answer_key.json` | 11 people, 21 mentions, the reporter for each report, and what each report states |
| `predictions/*.cases.json` | Five case lists a matcher could produce, from perfect to nothing merged |
| `expected_scores.json` | The score each prediction should get |

One report (`r-000012`) names two people, so there are 21 mentions from 20 reports.

## The people

| Person | Reports | What makes it hard |
|---|---|---|
| p-01 Roberto "Bobby" Ramírez, 72, 412 Oak St | 4 | Nickname, dropped accent, "mr ramirez on oak", a secondhand 211 call |
| p-08 Robert Ramirez Jr, 40, 412 Oak St | 1 | **Same address and almost the same name as p-01.** Ages 32 years apart, different phones |
| p-02 Maria Garcia, 34, 18 Elm Ct | 2 | Age stated as 34 and 33. The caller's phone is in the report, not hers |
| p-03 María García, 71, 22 Elm Ct | 1 | **Same name and street as p-02.** Spanish-language post, ages 37 years apart |
| p-04 Daniel "Danny" Okafor, 45 | 2 | The second report says he's safe, so his case goes to pending confirmation |
| p-05 Linh Tran, teen | 1 | Age "teen" (13..19), needs rescue, insulin |
| p-06 Susan "Sue" Park, 68 | 2 | Named in a family report together with p-07 |
| p-07 James "Jim" Park, 70s | 2 | "70s" (70..79) and "about 75" (72..78) |
| p-09 Thomas "Tom"/"Tommy" Reed, 81 | 3 | "elderly" (65..null), three name forms |
| p-10 Aisha Bello, 29 | 1 | Wheelchair, needs rescue |
| p-11 Kevin "K." Liu, 52 | 2 | Same phone written two ways: `(555) 555-0177` and `555-0177` |

Ten people are still missing at the end. Only p-04 was found safe.

The dev datasets don't have same-name people or a Jr. yet (`generator/data/README.md`, #25). Those are the cases where wrong merges happen, which is why they're here.

## The predictions

| File | What it does | Wrong merges | Missed pairs | Pairwise F1 | Count error |
|---|---|---|---|---|---|
| `perfect` | Everything right | 0 | 0 | 1.0 | 0 |
| `one_wrong_merge` | The two Maria Garcias in one case | 1 | 0 | 0.9333 | -1 |
| `jr_wrong_merge` | Roberto and Robert Jr in one case | 1 | 0 | 0.875 | -1 |
| `one_missed_duplicate` | Tom Reed's hotline report left on its own | 0 | 2 | 0.9231 | +1 |
| `all_singletons` | Nothing merged | 0 | 14 | 0.0 | +10 |

Full numbers, including B-cubed, are in `expected_scores.json`.

## How the numbers are defined

These follow `contracts/scoreboard.schema.json` and the spec on #16.

- **Wrong merges:** cases holding mentions of two or more different people.
- **Wrong-merge pairs:** pairs of mentions put in the same case that belong to different people.
- **Missed-duplicate pairs:** pairs of mentions of the same person left in different cases. There are 14 true pairs in total.
- **Pairwise:** precision and recall over mention pairs. With no predicted pairs at all, precision is 1.0, since nothing was merged wrongly, and recall is 0.
- **B-cubed:** for each mention, precision is the share of its case that is the same person, and recall is the share of that person's mentions in its case. Both are averaged over all 21 mentions.
- **Still missing:** predicted counts cases whose status is `missing` or `needs_rescue`. A `pending_confirmation` case doesn't count. True counts people whose `final_status` is `missing`.
- Scores are rounded to 4 decimals.
