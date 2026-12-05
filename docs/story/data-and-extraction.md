# Data and extraction: notes for the slides, video and project page

Source material for #31 and #32. Pick the parts that fit the slot. Numbers are from the dev sets on main, the full local extraction run (#103) and the first watsonx run, both on #21. Final numbers come from the blind set after Dec 5.

## The one-line version

We can't use real missing-person reports, so we built a generator that writes fictional ones the way real ones look: terse hotline notes, volunteer spreadsheets, "PLEASE SHARE" posts and 211 logs, with the mess real reports have. Then we built an extractor that turns that mess into structured records and refuses to make anything up.

## Why fictional data, and why it's still believable

Real reports are private, and they don't come with the truth attached. To score a system we need to know who each report is really about. So the data is fictional, and every pattern in it comes from documented disasters:

- **Requests far outnumber missing people.** After Helene, Buncombe County got 11,000 requests from people trying to reach loved ones, and picked out 150 people with serious medical needs for a door knock ([Public Radio East](https://www.publicradioeast.org/2024-10-01/family-assistance-center-helping-find-people-unaccounted-for-in-the-aftermath-of-helene)). In Kerr County the missing list fell from nearly 100 to 3 ([NPR](https://www.npr.org/2025/07/20/nx-s1-5473878/missing-floods-drops-3-kerr-county)). On Maui, more than 1,000 people were reported unaccounted for, and only 388 of those names had enough detail to publish at first ([Hawaii News Now](https://www.hawaiinewsnow.com/2023/08/25/maui-releases-list-hundreds-people-unaccounted-after-lahaina-fire/)). Our dev set reflects that: 1,590 reports about 500 people, 85 still missing at the end.
- **Visitors are the hardest to account for.** In the 2025 Kerr County floods, officials said holiday visitors in RVs or not checked into hotels may have gone unaccounted for ([NBC DFW](https://www.nbcdfw.com/news/local/texas-news/hundreds-were-reported-missing-after-texas-floods-most-were-found-safe/3890862/?amp=1)). About 6% of our households are visitors from outside the area, staying at a local RV park, camp or motel.
- **People aren't always at home.** During Helene, 11 workers at a plastics plant in Erwin, Tennessee were swept away at work ([PBS](https://www.pbs.org/newshour/nation/tennessee-authorities-investigating-impact-plastics-after-flooding-swept-away-11-of-its-factory-workers)). Some of our people were last seen at work or school, often in another town. That's why "where they live" and "where they were last seen" are separate fields.
- **Each channel has its own shape.** Hotline shorthand ("RP", "LKA", "cb" plus a callback number), spreadsheet rows with stale status cells, social posts edited with "UPDATE: SAFE!!", 211 contact records. Harvey rescue tweets often had no usable location or victim details ([Zou et al.](https://arxiv.org/pdf/2111.07187)). Kerrville families searched through local Facebook groups, in English and Spanish ([TPR](https://www.tpr.org/news/2025-07-05/texas-flooding-kerrville-facebook)).
- **A practitioner checks it.** UMD's Office of Emergency Management is reviewing 20 of our generated reports for realism (#30).

## What makes the data hard (on purpose)

At three noise levels (clean, messy, very messy):
- nicknames ("Bobby" for Roberto), dropped accents, typos, only a family name ("the Weaver girl")
- ages as "70ish", "elderly", "teen"
- partial or abbreviated addresses, landmarks ("near the Community Church"), former addresses
- wrong-digit phones, and the reporter's phone given instead of the person's
- one report naming a whole family, secondhand 211 calls, stale "missing" status after someone is found
- **two different people with the same name** (10 groups, 2 in the same town, 2 less than 15 years apart)
- **a father and son with the same name** (Sr./Jr.), where messy reports drop the suffix about half the time

These are the cases where systems merge two different people, which is the worst error a reunification list can make.

## Keeping ourselves honest

The person who writes the generator also writes the extractor, so we added rules that stop us from quietly overfitting:
- **The generator is private.** Only datasets go into the team repo, so the matcher can't be tuned to the generator's code.
- **There's a blind test set** with its own seed and size. It stays on one machine until Dec 5, and the final numbers come from it, scored once.
- **The answer key only holds what the text says.** Twice this month a teammate's audit found the answer key stating something the report never said: a reporter's relationship, and medical needs on spreadsheet rows. Both were fixed the next day and the data was regenerated. An extractor that correctly says "not stated" is no longer marked wrong.
- **The fallback parser uses generic rules**, never the generator's templates, so its score says something about real text.

## How extraction works

1. **An LLM reads the report** (IBM Granite on watsonx.ai, or locally through Ollama) and fills a strict JSON schema: name, age, phone, address, last seen, needs, status, plus who reported it.
2. **Code checks every value.** Each extracted value must appear in the original text, or it's cleared and flagged. This is the main guard against the model inventing names or phone numbers. Needs with no supporting word in the text are dropped too.
3. **Code decides whose a phone is.** Reports often give the caller's number, not the missing person's. A wrong person phone can wrongly block or force a merge, so when one phone is given to both, the words before it decide ("her number" vs "call me"). When unsure, it's left out.
4. **Nothing is dropped silently.** On a failure the extractor retries once, then falls back to rules and flags the record. If the provider's quota runs out, the run stops and says so, rather than handing back useless output.

## Results so far (all 1,590 dev-messy reports, Granite 3.3 2B on a laptop)

The full run used a 2-billion-parameter Granite model through Ollama, on a laptop with no network calls: 7.2 s per report, about 3 hours for the whole set. Every report went through the model; none needed the fallback parser. Of 1,772 people mentioned, 2 were missed and 37 extra mentions were produced.

| Field | Exact match | Contained match | Granite 4 small on watsonx, first 100 |
|---|---|---|---|
| Name | 0.91 | 0.99 | 0.99 (contained) |
| Age range | 0.90 | | 0.95 |
| Person phone | 0.94 | | 0.98 |
| Address | 0.71 | 0.85 | 0.95 (contained) |
| Last seen | 0.63 | 0.84 | 0.86 (contained) |
| Needs | 0.98 | | 1.00 |
| Status (missing / needs rescue / safe) | 0.93 | | 0.93 |

"Contained" means one answer contains the other. The model often writes "the Weaver girl" where the key has "Weaver"; that isn't wrong. We report both, the usual strict vs partial split in extraction scoring.

The small local model is close to the larger hosted one on name, needs and status, and a few points lower on age and phone. Address is the clearest gap. The watsonx column covers only 100 reports (the free trial ran out), so the comparison is rough.

**The checks earn their keep.** On the full run the grounding check cleared 390 values the report never said, mostly needs (181) and reporter names (127): the model inventing things, stopped before matching sees them. The phone guard settled 274 phones given to both the person and the reporter; in 243 the words before it ("her number", "Phone:") said it was the person's.

**The one real extraction problem we found and fixed:** on watsonx the model put the reporter's phone in the missing person's field in 10 of 107 mentions. After a prompt change and a code guard it's 3, with no correct phones lost. Needs read 0.60 until we found the answer-key bug above; against the corrected key it's 1.00.

## Checking the matcher against the answer key

Because the answer key says who each report is really about, every matcher change can be traced back to the cases it gets wrong. Two examples where that changed a decision:

- **Short names one letter apart.** A rule that treated "Alan" / "Aoan" as a typo also treated Mark / Mary, Eric / Erin and Jon / Joan as one person. With the same family name, the same address and a similar age (a married couple, or siblings) they merged. The dev sets happened to have no such household, so the scoreboard didn't show it; a probe did. The rule was dropped, and those pairs are now tests.
- **An LLM tie-break for undecided pairs.** A local 2B model was asked about pairs the rules couldn't decide. Checked against the key, its "same" was right 37 times out of 70, and all 9 wrong merges were a family name alone ("Edwards") plus a full name at the same house: another member of the household. Its "different" also took 48 real matches out of the review queue, where nobody would see them. So the model is now advisory only: it suggests Merge or Keep apart on the review card, and a person decides.

The common thread: households. Same family name and same address is the strongest-looking evidence there is, and it's exactly what two different people in one family share.

## How we used IBM Bob here

Bob wrote all of the generator and extractor code, in small, test-first steps: 34 logged steps in `docs/bob-log/sidalicharles.md`. A typical loop:
- we wrote a precise prompt with exact function signatures and line numbers
- Bob wrote code and tests
- we checked the output against the contracts and the answer key, and fed any problem back as the next prompt.

Lessons:
- Bob does best with exact signatures in the prompt; one early run spent its whole budget reading large files.
- Rules tuned on one model don't transfer automatically: a phone guard that helped on watsonx misfired on a small local model, and a teammate's audit caught it.

## Talking points

- "Real reports are private and have no answer key, so we generate fictional ones that copy documented failure patterns, and a practitioner checks them."
- "The extractor isn't allowed to invent anything: every value must appear in the report."
- "Our worst error is merging two different people, so the data deliberately includes same-name people and Sr./Jr. pairs."
- "The final numbers come from a blind set nobody tuned on."
- "It runs on a laptop: a 2B Granite model reads every report, offline, in about 7 seconds."
- "The AI suggests, a person decides: the model never merges two reports on its own."
