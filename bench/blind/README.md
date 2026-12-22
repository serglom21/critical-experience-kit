# Blind benchmark

Supabase and MetaMask were used to tune the explorer and its gate, so their scores show the
mechanism works, not that it generalises. This benchmark measures generalisation.

## Mode: post-run review (chosen 26 Nov 2026)

Labels were not written in advance. Instead each repo is run once, then a human judges every
proposed journey with `bench/review.py` (critical / minor / wrong, and whether its steps are
right) and lists any critical journey they notice is missing. This gives precision and step
quality honestly. It does not give true recall: the reviewer sees the output first, so
`found_of_known_critical` is an upper bound. The pre-labelled protocol below is kept for a
later, stricter round; the ground-truth stubs stay empty.

## Protocol (pre-labelled; not used in this round)
1. **Freeze the kit.** All blind runs use kit commit `5510825` (discovery-v2). No changes to
   `gap/`, `bench/score.py` or the prompts until every blind repo is scored.
2. **Pin the repos.** Commits are listed in each `bench/ground_truth/blind/<repo>.yaml`.
3. **Label first.** Fill each ground-truth file before running the explorer on that repo.
   The labeller must not have seen explorer output for it. Commit the labels (with
   `labeled_at`) before the run so the order is auditable.
4. **Run once, defaults only.** `sentry-cex explore --mode openrouter` with default turns and token
   ceiling. One run per repo; a crash may be re-run, a bad score may not.
5. **Score and record.** `bench/score.py --truth bench/ground_truth/blind/<repo>.yaml ...`.
   Record results here even if they are bad. Fixes come after, and are re-measured on a
   fresh repo, not on these.

## Repos
| Repo | Lang | Sentry account | Notes |
|---|---|---|---|
| supabase/auth | Go | Supabase, $25k+ | Same company as a tuning repo, different codebase and language |
| mozilla/fx-private-relay | Python | Mozilla, $25k+ | Playwright e2e, subscriptions |
| indico/indico | Python | CERN, $25k+ | CERN also self-hosts Sentry; paid org may not cover Indico |
| chatwoot/chatwoot | Ruby | not $25k | Ruby coverage |
| killbill/killbill | Java | Prospect | No UI: tests discovery with almost no e2e seeds |
| cli/cli | Go | Microsoft - GitHub, $25k+ | Optional, CLI-shaped |

## Known issues, recorded before any run (not fixed, per the freeze)
- `gap/signals.py` E2E_DIR does not match `e2e-tests/` or a bare `integration/` segment, so
  fx-private-relay (`e2e-tests/`) and killbill (`beatrix/.../integration/`) get 0 e2e seeds
  and the coverage gate never fires on them. Found from directory listings during setup, not
  from any score. Those two runs measure discovery when a repo's test naming is not recognised.
  Fix after scoring; verify on a fresh repo.
  **Fixed 10 Dec 2026** (after the results below were recorded): `e2e-tests/` is an e2e dir;
  a test-named file under a lowercase `integration/` segment counts as e2e; Java `TestXxx`
  classes are test files. Seed check, no explore run: fx-private-relay 0 → 1 seed (6 test
  names), killbill 0 → 1 seed (40 test names, the per-group cap); supabase unchanged (28);
  metamask 392 → 401 test names (+`test/integration/confirmations`).
  **Verified live 14 Dec 2026** on go-gitea/gitea @ 0e71889 (outside every benchmark, kit
  1cb6383, defaults): `tests/integration` became seed S1 (39 test names, the per-folder cap
  of ~250 files); before the fix only `tests/e2e` (37) would have been seeded. Gate bounced
  twice (11 missing / 7 weak / 3 bad rejections, then 2 / 0 / 1), final coverage 77 of 77,
  27 journeys kept, 0 dropped, 75/75 citations verified. 541 s, 1.44M tokens in (259K
  cached), $3.27. Journeys not yet reviewed.

## Results (run 26 Nov 2026, kit frozen at 5510825, model anthropic/claude-sonnet-5.5, defaults)

| Repo | Lang | Journeys kept | E2E coverage | Wall | Tokens in (cached) | Cost | Ended |
|---|---|---|---|---|---|---|---|
| supabase/auth | Go | 18 | 9 of 9 | 87 s | 362K (55K) | $0.62 | clean |
| fx-private-relay | Python | 5 | no e2e seeds (known issue) | 141 s | 585K (140K) | $0.96 | clean |
| indico | Python | 10 (2 dropped) | no e2e seeds | 113 s | 450K (117K) | $0.85 | clean |
| chatwoot | Ruby | 9 | 10 of 10 | 124 s | 320K (99K) | $0.66 | clean |
| killbill | Java | 9 | no e2e seeds (known issue) | 112 s | 329K (106K) | $0.56 | clean |
| cli/cli | Go | 8 | 11 of 11 | 101 s | 361K (96K) | $0.95 | clean |

Total $4.59. No crashes, retries or budget caps. Gate bounced once on chatwoot and cli/cli,
resolved in one round each.

**Review (informal).** The reviewer (Sergio Lombana, 10 Dec 2026) read all six outputs and
judged every proposed journey relevant across all repos. Verdicts were not recorded per journey
in `bench/review.py` sheets, so there is no critical/minor split, no step-quality score and no
list of missed journeys. Read this as: no obviously wrong journey in 59 proposals on six unseen
repos in four languages. It is not a precision or recall number.

**What this does and does not show.**
- Shows: the explorer runs unattended on Go, Python, Ruby and Java codebases it was never tuned
  on, at under $1 a repo, and its proposals pass a human sniff test.
- Does not show: recall. fx-private-relay proposed only 5 journeys with its e2e suite unseeded;
  whether it missed flows that `e2e-tests/` covers was not checked.
- Does not show: step quality. A journey can be the right journey with the wrong steps; that is
  what the spec the customer's agent implements depends on.
