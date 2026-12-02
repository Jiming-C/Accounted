# Practitioner review

UMD's Office of Emergency Management offered to read our generated reports and tell us what looks unrealistic (#18, #30). We promised 20 samples by Wed Nov 18 (#39) and asked for feedback by Tue Dec 1.

They said yes to being quoted (recorded on #30, Dec 2). Use their exact words only. The quote and how to credit them go on #30 first, and the slides, video and project page copy from there. If it isn't on #30, don't use it.

## What we send

`samples-for-review.xlsx` (and the same thing as `samples-for-review.csv`): 20 reports from `generator/data/dev-messy`, sorted by time received. Each row has the channel, the time, and the report text exactly as the system would see it, plus two empty columns for their answers: "Looks realistic?" and "What looks off?"

No answer key, no hints about which reports belong together.

## Why each row was picked

For the team only. Don't send this part.

| Row | Report | What it shows |
|---|---|---|
| 1 | r-000001 | Family name only ("the Weaver girl"), reporter's phone next to the person's |
| 2 | r-000002 | Everyday spreadsheet row (age "65ish") |
| 3 | r-000006 | Spanish-language post |
| 4 | r-000008 | Everyday hotline note in call-center shorthand |
| 5 | r-000009 | Phone in the report isn't the person's own |
| 6 | r-000010 | Everyday 211 log |
| 7 | r-000012 | Everyday hotline note |
| 8 | r-000014 | Landmark instead of an address ("near Pinehollow Post Office") |
| 9, 18 | r-000020, r-000918 | The same person reported missing, then found safe |
| 10 | r-000035 | One spreadsheet row naming three people |
| 11, 17, 19, 20 | r-000048, r-000474, r-001240, r-001438 | The same person on all four channels, name written differently each time |
| 12 | r-000063 | Visitor from out of town (staying at an RV park) |
| 13, 16 | r-000064, r-000346 | Two different people named Dana Fisher |
| 14 | r-000126 | Secondhand 211 call from someone who only saw a post |
| 15 | r-000256 | Father and son, Sr. and Jr., in one row |

Mix: 7 spreadsheet rows, 6 social posts, 4 hotline notes, 3 from 211.

## When feedback comes back

Write it up in #30, one line per row they flagged, and open generator issues for anything Sida should change. The freeze for the blind test set is Dec 5, so fixes have to land before then.
