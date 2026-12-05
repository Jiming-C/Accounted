# Accounted: the plan

One trustworthy list of who's still missing after a disaster.

IBM AI Builders Challenge, North America, AI for Good track. Submission is due **Thu Dec 10, 5:00 PM ET**. We submit **Wed Dec 9**.

Every task below is an issue in its week's [milestone](https://github.com/Jiming-C/Accounted/milestones). Every Sunday at 6 PM ET a checkpoint issue checks us against it (see [Weekly checkpoints](#weekly-checkpoints)).

## The pitch

After a flood or hurricane, the same missing person gets reported again and again: a hotline call, a row in a volunteer's spreadsheet, a Facebook post, a 211 callback. Every list counts them again. Volunteers get sent to the same house twice. Nobody can say how many people are actually still missing.

Accounted reads reports from every channel, works out which ones are about the same person, and keeps one list of cases. Every fact on a case links back to the report it came from. When it isn't sure two reports match, it asks a person instead of guessing, because merging two different people makes one of them disappear from the list.

**The 30-second version:** we turn 1,500 messy reports into one list of real people, with a source for every fact, and we never merge two people unless we're sure.

## Why this problem

- **Texas Hill Country floods, July 2025.** More than 160 people were believed missing along the Guadalupe River. About two weeks later the list was down to 3, and most of the others had been safe. Earlier that month, officials in Kerr County found some people had been counted twice. ([AP via KSAT](https://www.ksat.com/news/national/2025/07/10/texas-officials-are-trying-to-figure-out-whos-really-missing-from-the-floods/), [AP via NBC DFW](https://www.nbcdfw.com/news/local/texas-news/hundreds-were-reported-missing-after-texas-floods-most-were-found-safe/3890862/))
- **Hurricane Helene, 2024.** Volunteers in western North Carolina ran help lists in spreadsheets ([WVLT](https://www.wvlt.tv/2024/11/26/spreadsheets-spreading-hope-western-north-carolina/)). People called the state's 211 line with names they had only read on social media and couldn't confirm ([Spectrum News](https://spectrumlocalnews.com/nc/mountain/news/2024/09/30/hundreds-of-people-are-missing-after-flooding-from-helene--here-s-how-to-request-help)).
- **Hurricane Harvey, 2017.** CrowdSource Rescue connected volunteers to tens of thousands of people, and its team checked each request by hand ([Route Fifty](https://www.route-fifty.com/public-safety/2018/09/crowdsourced-rescue-hurricane-rescue/151448/)).

## What already exists

| Tool | What it does | What it doesn't do |
|---|---|---|
| Red Cross Safe and Well | People register themselves as safe | Doesn't reconcile reports other people file across channels |
| Google Person Finder | Turned on per disaster, data deleted afterward | A registry, no matching across sources |
| Juvare WebEOC + JAI | Standard emergency operations software with an AI assistant for its own data | Built for managing incidents, not merging duplicate person reports |
| CrowdSource Rescue | Matches rescue requests to volunteers | Requests were checked by hand |
| Hackathon rescue apps (SOSnow, AidAtlas AI, ResQra, AeroRescue and others) | Sort requests by urgency and pin them on a map | Treat each report as a different person |
| Research (QCRI) | LLMs that spot requests for help in social posts | Sorts posts, doesn't merge them |

Two tools come close to what we do:

| Tool | What it does | What's different about ours |
|---|---|---|
| [NYC's victim system, UVIS](https://www.nyc.gov/html/ocme/downloads/pdf/Special%20Operations/UVIS%20Information%20Guide_20090917.pdf) | Shows "like" reports together so they can be combined into one missing person | We start from raw hotline notes and posts, and we publish how often we get a merge wrong |
| [Nepal Disaster Missing Persons Hub](https://github.com/utshabkharel-hash/Missing-person-List-), started in August 2026 | Suggests duplicates by name, place, age and phone. A person makes every merge | We join the clear matches automatically, send the rest to a person, and test it against an answer key |

So don't say nobody else does this. Our opening is doing all of it together: read raw reports from four channels, join the clear matches, ask a person about the rest, and publish the error rate. Sources are in `docs/story/problem-size.md`.

## How it works

1. **Import.** Hotline notes, volunteer spreadsheet rows, social posts and 211 callback logs, all in our own report file (`reports.jsonl`). Importing a county's own spreadsheets isn't built yet.
2. **Extract.** An LLM turns each report into the report record in `contracts/`. Each record is checked against the schema. Anything that fails goes to a fallback parser and gets flagged.
3. **Normalize.** Nicknames (Bobby to Robert), accents (Ramírez to Ramirez), phone formats, age ranges, addresses.
4. **Find candidates.** Only compare reports that share a sound-alike name key, a phone number or a nearby address.
5. **Score and decide.** Plain code scores each pair. Clear matches merge, clear non-matches stay apart, and the uncertain middle goes to the LLM, which has to give a reason. Hard conflicts block a merge no matter what the model says.
6. **Build cases.** Matched reports become one case with a source for every field. "Found safe" moves a case to pending confirmation, and a person confirms it.

**Ground rules:** a wrong merge is the worst error. Unsure means ask a person. Every merge can be undone. Fictional people only. The full list is in AGENTS.md section 7.

**Example (fictional people).** Four reports about one man: a hotline note ("her dad Bobby Ramirez 70ish, 412 oak st, heart condition"), a volunteer sheet row ("Roberto Ramírez, 72, 412 Oak Street"), a neighbor's post ("anyone seen mr ramirez on oak?") and a 211 log from a stranger who read the name on Facebook. They become one case: Roberto "Bobby" Ramírez, 72, 412 Oak St, every field citing its reports. Two Maria Garcias on the same street, ages 34 and 71, stay apart and go to review.

## How we prove it works

**Test data.** Sida's generator makes about 500 fictional people and 1,500+ reports about them. Each person gets 1 to 6 reports from different channels and reporters, with the mistakes real reports have: nicknames, dropped accents, typos, guessed ages, partial addresses, wrong phone digits, Spanish-language posts, one call naming a whole family, and "found safe" updates. It also plants hard cases: two people with the same name on one street, Sr. and Jr., several people at one address.

**Keeping it honest.** The generator lives in Sida's private repo, and only datasets come here. We tune on the dev set. The blind test set and its answer key stay out of this repo until Dec 5, and our final numbers come from that set, scored once. Yan reviews generator changes and Sida reviews every change to `eval/` (AGENTS.md section 6).

| Metric | What it tells the judges | Goal |
|---|---|---|
| Wrong merges | Two different people in one case. The safety number | 0 among automatic merges |
| Missed duplicates | Reports about the same person we failed to join | As few as possible without adding wrong merges |
| Pairwise and B-cubed F1 | Overall matching quality | Beat every baseline |
| "Still missing" count error | How far our count is from the truth | Within a few people |
| Review load | Share of pairs sent to a person | Small enough for one volunteer |
| Extraction accuracy | Per-field accuracy for name, age, place, phone, status | Reported per field |

**Baselines:** exact name match and fuzzy name match. Everything runs at three noise levels: clean, messy, very messy.

**Two ways to score:** end to end (the matcher and the baselines read the records our extractor made, like the real product) and oracle (they read the answer key's stated fields, so extraction can't be at fault). We lead with end to end.

## The five weeks

| Milestone | Due | Owner: task |
|---|---|---|
| Setup | Sun Nov 8 | Everyone: SkillsBuild certificates (#14). Jiming: register the team (#15), contracts v1 (#16). Wie111: claim a role (#17). Anyone: book practitioner calls (#18) |
| Week 1: Data and extraction | Sun Nov 15 | Sida: generator v1 (#19), LLM extraction (#20). Jiming and Sida: pick the model (#21). Jiming: scoreboard and baselines (#22). Yan: dashboard scaffold (#23) |
| Week 2: Matching and first scoreboard | Sun Nov 22 | Jiming: matcher v1 (#24), scoreboard gate (#26). Sida: noise levels and the blind set (#25) |
| Week 3: Dashboard (Thanksgiving) | Sun Nov 29 | Jiming: case output for the dashboard (#27). Yan: full demo flow (#28) |
| Week 4: Tune and record | Sun Dec 6 | Jiming: tune and freeze the scoreboard (#29). Story owner: practitioner review (#30), slides and draft video (#31) |
| Ship | Wed Dec 9 | Jiming and the story owner: final video, project page, submission (#32) |

Each milestone's description says what "done" means for that week.

## Weekly checkpoints

Every Sunday at 6 PM ET the checkpoint bot opens a **checkpoint** issue, tags the team, lists the week's milestone progress, and closes last week's checkpoint. Reply by **Monday noon** with:

- **Done:** what merged this week (link the PRs)
- **Next:** what you're doing this week
- **Blocked:** what you need, and from whom
- **Scoreboard:** the latest numbers, once `eval/` has them

Bob can draft your reply from your merged PRs. You post it. If a milestone is behind on Sunday, the lead decides what moves or gets cut on Monday.

## The 3-minute video

| Time | What's on screen |
|---|---|
| 0:00 to 0:20 | The Texas count: more than 160 believed missing, down to 3, some people counted twice. Calm tone, no flood footage |
| 0:20 to 0:45 | The problem: four channels, one man reported four times |
| 0:45 to 1:45 | Live run: 1,500 reports in, the counter drops to the real number. Open Helen Weaver's case (6 reports) and click a fact to see its source. Show the two Maria Eatons, 12 and 72, kept apart. Clear one review item. A "found safe" post moves a case to pending |
| 1:45 to 2:20 | The scoreboard on the blind test set against the two baselines, end to end first |
| 2:20 to 2:45 | How we built it with IBM Bob, from the Bob logs |
| 2:45 to 3:00 | What a county needs. Works today: any model it trusts (hosted, or local when the internet is down), and a person settles every unsure pair and confirms every "found safe". Still to build: importing a county's own spreadsheets, a shorter review queue, a trial with real responders |

## How we line up with judging

| Criterion | What we show |
|---|---|
| Technical Execution | Rules plus an LLM with hard blocks, a blind-set scoreboard against two baselines, and Bob logs |
| Innovation | Reads raw reports from four channels, joins the clear matches itself, asks a person about the rest, and publishes how often it gets one wrong |
| Challenge Fit and Real-World Impact | Documented failures in Texas, North Carolina and Houston, plus a practitioner's review |
| Feasibility and Implementation | A pluggable model (hosted now, local supported for outages), a person settles every unsure pair and confirms every "found safe", and a plain list of what's still to build |

Prizes: Grand Prize $10,000, Runner-up $3,000, Best AI for Good $1,000.

## Risks

- **"It's only made-up data."** The generator copies documented failure patterns, a practitioner reviews samples, and we report results at three noise levels on a blind set.
- **Wrong merges.** Precision first, hard blocks, human review, undo.
- **A sensitive subject.** Fictional people only, a calm video, no real victims' names or photos.
- **Time.** Thanksgiving and finals both land in this window. First numbers by Nov 22, and we submit a day early.
- **The Bob requirement.** Bob is everyone's main development tool, and we log as we go.

**Out of scope:** scraping live social media, texting or calling anyone, dispatching rescues, predicting who is in danger, real personal data, a mobile app.
