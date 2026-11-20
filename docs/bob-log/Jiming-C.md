# Bob log: Jiming-C

`YYYY-MM-DD | mode (Plan/Agent/Ask/subagents/Shell) | what you asked | what Bob made (commit or PR link) | what you changed after`


2026-11-07 | Agent | Build contracts v1 per spec in issue #16 comments | PR #37 (contracts/: 6 schemas, 12 valid examples, 3 invalid examples, test_contracts.py, requirements.txt, README.md; out/ gitignored) | none
2026-11-07 | Agent | Fix stated schema typing, mention_id pattern, em dashes on branch 16-contracts-v1 | commit ed8a56e on PR #37 | none
2026-11-11 | Agent | Address 5 review points from @color19 and @sidalicharles on PR #37: address shape, map_table schema, reporters array, needs enum, age table | commit 9c7ed4d on PR #37 | none
2026-11-12 | Agent | Build eval/scoreboard.py, baselines.py, test_scoreboard.py for issue #22 | PR #50 (scoreboard, exact-name + fuzzy-name baselines, 7 passing tests, baseline numbers table for 3 dev sets) | none
2026-11-15 | Agent | Fix PR #50 (22-scoreboard) for 3 review points from @sidalicharles: mention coverage check, review load open_items fix + candidate_pairs arg, case_status by received_at | commit 2f0d158 on PR #50 (14 tests, updated baseline table) | none
2026-11-16 | Agent | Build matcher v1 for #24 per the spec: normalize, blocking, decide_pair, cluster with hard-block check, cases, review queue, run CLI, hand-fixture tests | matching/ (uncommitted when Bob hit its 100-turn limit mid-tuning; draft PR #60 for issue #24) | Committed by hand; removed a placeholder test_hard_blocks.py so Wie111 can add it
2026-11-17 | Agent | Bounded matcher fixes for #24: reporter-phone exclusion, different first names keep apart, typo-tolerant streets and family names, two-part family names, review queue one item per case pair, tests in test_rules.py | draft PR #60 | Bob trial Bobcoins ran out before it committed. By hand: changed one test to use real evidence, and made the one-typo check catch a single wrong letter (the 0.85 ratio missed it)
