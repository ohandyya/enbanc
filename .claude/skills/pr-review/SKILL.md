---
name: pr-review
description: Review the current branch (or a PR number, or uncommitted work) against this repo's rules — correctness bugs with concrete failure scenarios, drift from docs/design/, the tribunal's constraints and design commitments, the transcript invariant, procedure versions, the export surface, the docs/implementations/ plan, test-tier placement, and the docs and secrets rules — verify every finding, and write the verified findings to pr_review.md. Use when the user asks to review this PR or branch, review before merging, check the branch against the design, or says "pr review".
argument-hint: "[PR number | branch | uncommitted]"
---

# Review a PR

Finds what is wrong with a change and writes it to `pr_review.md` at the repo root. Each
finding is checked before it is written down: the bar is **"this breaks, and here is the
input that breaks it"**, not "this might be worth a look".

**Read-only, except for `pr_review.md`.** Do not fix, edit, stage, commit, push or comment
on GitHub. Fixing is a separate request after the user has read the review. `pr_review.md`
is gitignored and stays uncommitted.

**This repo can say what correct means.** Most codebases leave a reviewer guessing at
intent. Here [`docs/design/`](../../../docs/design/) is the spec, the
[`docs/implementations/`](../../../docs/implementations/README.md) doc for the PR says
what this slice was meant to build, and [`docs/decisions/`](../../../docs/decisions/)
says why each path was chosen. A review that reads them catches the bugs that matter most
here: code that does something different from what the design promises, and a record
that no longer accounts for what ruled.

**`0.1.0` is released.** A change to the public API reaches users, and a change to the
prompting surface is a new procedure version. Both are reviewed with that weight.

## 1. Establish the scope

Use `$ARGUMENTS` if given:

| Argument | Diff | Context |
|---|---|---|
| *(none)* | `git diff main...HEAD` | `git log main..HEAD --format='%h %s%n%b'` |
| a PR number | `gh pr diff <N>` | `gh pr view <N> --json title,body,headRefName,baseRefName,state` |
| a branch | `git diff main...<branch>` | `git log main..<branch> --format='%h %s%n%b'` |
| `uncommitted` | `git diff HEAD` **plus** `git ls-files --others --exclude-standard` | |

Always use the **three-dot** form for branch diffs: it compares against the merge base,
so changes that landed on `main` after the branch started do not leak in. For
`uncommitted`, untracked files appear in no `git diff`, so read each one in full.

With no argument, stop and say so if the branch is `main` or `main..HEAD` is empty. If the
tree is dirty, carry on with the committed diff and list the uncommitted files in the
report as **not reviewed**. A PR is its commits, and a review of code nobody can see on
the PR is a review of nothing.

For a PR number, the files on disk may not match the PR. Read the PR's version of a file
with `git show <headRefName>:<path>` after `git fetch origin <headRefName>`, not from the
working tree. Never check the branch out — that changes the user's tree.

Do not ask a scope question when the answer is obvious (`CLAUDE.md`: a question is not a
checkpoint to clear). Decide, and say in one line what was reviewed.

## 2. Read the intent

Read these before reading the diff for bugs. Each answers a question the diff cannot.

| Read | Tells you | Trust |
|---|---|---|
| `CLAUDE.md` | The rules lens D checks against | Rules |
| [`docs/glossary.md`](../../../docs/glossary.md) | What *filing*, *exhibit*, *ledger*, *continuance*, *envelope* mean here | Current |
| The `docs/implementations/` doc for this PR | What the slice was *meant* to build (`Scope`), what it lists under `Files` and tests, what it deliberately left out | A **plan** |
| The `docs/design/` sections that doc lists under `## Implements` | How the system must behave | **Current truth** |
| [`tribunal.md` → *Constraints that define the design*](../../../docs/design/tribunal.md#constraints-that-define-the-design) | The load-bearing constraints. A change that breaks one is the most serious finding there is | **Current truth** |
| [`api.md` → *Design commitments*](../../../docs/design/api.md#design-commitments) | The public-API commitments, and `__all__`'s list | **Current truth** |
| [`outcomes.md`](../../../docs/design/outcomes.md) | Every ending, as concrete values — when the change touches how a proceeding ends, fails or serializes | **Current truth** |
| [`testing.md`](../../../docs/design/testing.md) | Tiers, the transcript invariant helper, prompt goldens, what must not be asserted | **Current truth** |
| [`packaging.md`](../../../docs/design/packaging.md) | Module map, what imports what, what `import enbanc` may do | **Current truth** |
| The ADRs the touched design sections link | Why the current shape was chosen, and what was rejected | Immutable |

Find the implementation doc by branch name, `pr:` or `Scope`:

```bash
head -6 docs/implementations/*.md        # status:, pr:
```

Many PRs have none — a release, a guide, a docs fix. That is normal; review against
`docs/design/` alone and say so in the report.

**Where the plan and the design disagree, the design wins** (`CLAUDE.md` rule 8). Where
the code and the design disagree, the code is wrong **or** the design doc is missing an
edit that rule 2 puts in the same change. Both are findings.

Then read the full diff, and **read the changed files in full, not only the hunks**. A
hunk shows what moved, not what the module now does. Grep for callers of anything whose
signature or behaviour changed — including `docs/guides/*.py`, which pyright checks and
which are public examples.

Never read `notes/`, `local/` or `.env`. All three are denied in `.claude/settings.json`;
`.env.example` says what `.env` holds.

## 3. Look for problems

Go through each lens below and keep notes of **candidate findings**. A candidate is a
hypothesis. It is not written into `pr_review.md` until [§4](#4-verify-every-candidate)
has checked it.

### A — Correctness

Bugs in the changed code: wrong results, crashes, broken invariants. For each, write down
the concrete input or state that triggers it. If no such input can be named, it is not a
correctness finding.

What tends to go wrong in this codebase:

- **The round's task group.** A failure must cancel the advocates still in flight and
  surface as a participant failure naming who failed
  ([`0012`](../../../docs/decisions/0012-a-failure-cancels-the-round.md),
  [`0040`](../../../docs/decisions/0040-a-participant-failure-is-an-exception.md)); an
  `ExceptionGroup` leaking out, a `CancelledError` swallowed, or the wrong participant
  named. Exhaustion is a `Hearing`, failure is an exception
  ([`0011`](../../../docs/decisions/0011-exhaustion-is-an-outcome-failure-is-an-error.md)) —
  a path that returns where it should raise, or the reverse, is a bug.
- **History and `since`.** A wrong `since`, a snapshot sliced rather than constructed, or
  `since` advanced per round instead of per run
  ([`execution.md` → Piece 1](../../../docs/design/execution.md#piece-1--message-history-and-the-transcript)).
  Run 7 in the `since` table is the case that constrains everything.
- **Stamping and ids.** Interrogatory ids stamped somewhere other than on filing
  ([`0015`](../../../docs/decisions/0015-interrogatory-ids-are-stamped-on-filing.md)); an
  exhibit whose reference was not stamped by the tribunal
  ([`0016`](../../../docs/decisions/0016-exhibits-are-stamped-citations.md)); an
  unresolvable id that does not fail validation
  ([`0038`](../../../docs/decisions/0038-the-citation-check-rides-on-the-output-type.md)).
- **Usage and cost.** Usage is a floor after a failure, accumulated per participant
  ([`0028`](../../../docs/decisions/0028-usage-accumulates-per-participant.md)). A tool
  cost that is not a valid `Decimal` per [`cost.md` → *What a cost must
  be*](../../../docs/design/cost.md#what-a-cost-must-be); a reported cost and a declared
  price both counted; a failed call not charged its declared price
  ([`0047`](../../../docs/decisions/0047-a-failed-tool-call-is-charged-its-declared-price.md));
  `float` arithmetic on money.
- **The budget.** Checked between rounds, never mid-round
  ([`0024`](../../../docs/decisions/0024-a-budget-stops-the-proceeding-between-rounds.md)),
  counting tool spend ([`0046`](../../../docs/decisions/0046-a-budget-counts-tool-spend.md)),
  and an inherited `request_limit` rejected
  ([`0029`](../../../docs/decisions/0029-a-budgets-request-limit-must-be-chosen.md)).
- **Pydantic and generics.** Lax-mode coercion that accepts the wrong type; a
  `VerdictT` that stops flowing through a filing, `Transcript`, `Outcome` or `Hearing`; a
  `Hearing` that does not round-trip through JSON to an equal object (`outcomes.md` §7);
  `Ruling | Continuance` losing its discriminator.
- **Streaming.** `hear_stream()` yielding something the transcript does not hold, or the
  transcript holding something it never yielded
  ([`0010`](../../../docs/decisions/0010-streaming-yields-the-record.md)).

### B — The constraints

For each constraint in `tribunal.md` and commitment in `api.md` that the change touches,
ask: **can the code now produce a proceeding that breaks it?** Try to construct one. A
broken constraint is always Important. The ones most often at risk:

- **The transcript invariant.** *Nothing enters an agent's context that is not also in
  the transcript*, except the four escapes [`testing.md` → *The transcript
  invariant*](../../../docs/design/testing.md#the-transcript-invariant) enumerates. A new
  instruction part, framing turn or reminder that reaches an agent and not the record; an
  agent view that emits a line the `ReviewerView` does not; a view that leaks the ledger,
  the failures, or another advocate's retrievals.
- **The judge has no tools**, and the set of judge implementations is closed.
- **Guidance augments, never replaces** the procedural prompt, and is recorded on
  `Transcript.guidance`.
- **Model settings ride on the model** — no `settings=` on `Tribunal`, `Judge` or
  `Advocate`, nothing passed at request time.
- **Agents are reusable; a proceeding's state is not** — state parked on a `Judge`,
  `Advocate` or `Tribunal` that survives `hear()`.
- **The record is complete as to the search** — a tool call, including one that returned
  nothing or failed, missing from the ledger.

### C — Design conformance

- Code doing something `docs/design/` does not say, or contradicts. Behaviour the design
  describes but the change claims to implement and does not.
- A behaviour change with no matching design-doc edit in the same diff (`CLAUDE.md`
  rule 2). Quote the design sentence that is now false.
- A change to how a proceeding ends, fails, or serializes without the matching edit to
  `outcomes.md` and its mirror module under `tests/unit/outcomes/`
  ([`0032`](../../../docs/decisions/0032-a-design-doc-is-mirrored-by-tests.md)).
- A change that contradicts an ADR without a new ADR superseding it. ADRs are immutable;
  the design can move past one only by recording why.
- The implementation doc's `Scope` and `Files`: an item the PR claims and does not
  deliver, or a listed test with no test behind it. Drift from the plan that the *design*
  accepts is a Nit. Drift the design does not accept is lens C proper.
- A public-behaviour change with no matching update in `docs/guides/` or `README.md`.

### D — Repo rules

Each finding quotes the `CLAUDE.md` rule, ADR, or design sentence it breaks.

- **The prompting surface.** Any change to the text `Transcript.procedure` covers — both
  procedural prompts, the four turn templates, the tool-result format, the render format
  — must be three moves in one commit: the text in `prompting.md`, a new row in its
  [version table](../../../docs/design/prompting.md#procedure-versions), and the constant
  `enbanc` stamps. A prompt edited without a bump makes every transcript claiming the old
  version a false record. Always Important.
- **The export surface** ([`0034`](../../../docs/decisions/0034-the-export-surface-is-the-package.md)).
  A new module under `src/enbanc/` without an underscore; a name added to or removed
  from `__all__` without the matching edit to `api.md` and
  `tests/unit/test_export_surface.py`; a removed or renamed public name with no
  deprecation story (it is released). An import that breaks the direction in
  [`packaging.md` → *What imports what*](../../../docs/design/packaging.md#what-imports-what),
  or that makes `import enbanc` do something
  [*What `import enbanc` may do*](../../../docs/design/packaging.md#what-import-enbanc-may-do)
  forbids.
- **Docs conventions.** Frontmatter present (`status:`, `updated:`), and `updated:`
  bumped on a content change. An "update:" section appended to a design doc (rule 1). A
  superseded design deleted instead of moved to `docs/design/_superseded/` (rule 4). An
  open question deleted without its answer in the prose **and** an ADR indexed in
  `docs/README.md`, or left behind struck through (rule 7). An edit to an existing ADR's
  substance. A journal entry treated as spec, or an implementation doc read as spec.
  Naming: ADRs numbered `NNNN-short-title.md`, journal entries `YYYY-MM-DD-slug.md`,
  implementation docs unnumbered and listed in the `docs/implementations/README.md` table.
- **Secrets.** A real key or value in code, a fixture, a doc, or `.env.example`. A new
  variable used but missing from `.env.example`. A provider name hard-wired into the test
  harness (`CLAUDE.md` → *The harness names no provider*).
- **The release allowlist.** A `[tool.uv.build-backend]` section, or anything else in
  `pyproject.toml`, that widens what ships. A new runtime dependency below or outside the
  [dependency floor](../../../docs/design/packaging.md#the-dependency-floor).

### E — Tests

- **Tier placement** (`CLAUDE.md` → *Tests*, [`0031`](../../../docs/decisions/0031-tests-are-tiered.md)).
  A test under `tests/unit/` or `tests/contract/` that needs the network, a real provider
  or real Tavily; a hand-applied tier marker; a socket-guard exemption; an edge-case test
  in `integration/` or `e2e/`; a test of `enbanc`'s own behaviour filed in `contract/`,
  whose subject is `pydantic-ai`.
- **What must not be asserted** ([`testing.md`](../../../docs/design/testing.md#what-must-not-be-asserted)):
  that tools are read-only; how many entries survive a cancelled round; exact (`==`) usage
  after a failure; that `procedure` reproduces the prompt text. Each is a test asserting
  something the design rejects.
- **A seam added for the tests.** A public parameter that exists only so a test can
  inject something (a `client=` on `web_search`) — `testing.md` says monkeypatch instead.
- **Prompt text with no golden.** New or changed prompting-surface text not pinned by
  `inline-snapshot`, or the `prompting.md` copy not checked against the constant.
- **A proceeding-level test that could call `assert_invariant_held` and does not**, when
  the change touches what reaches an agent.
- **A test that cannot fail.** It asserts on its own fixture, `pytest.raises` wraps more
  than the line that should raise, a parametrized case does not hit the branch its id
  names, or a `FunctionModel` returns the very value asserted.
- **Missing coverage for a constraint the change enforces.** Name the constraint and the
  case that is not tested. "Could use more tests" is not a finding.

### Not findings

Leave these out. They waste the reader's time and erode trust in the rest:

- What ruff or pyright already reports. Run `make check-all` instead (see
  [§4](#4-verify-every-candidate)) and report a failure as a single finding.
- Style, naming and taste, unless `CLAUDE.md` or a design doc has a rule about it.
- Problems in code the diff does not touch. Report one only when the change makes it
  worse or newly reachable, and then label it **Pre-existing**.
- Something deliberately out of scope that the implementation doc says lands in a later
  PR, or that a design doc lists under *What this does not do* or *Open questions*.
- Something the code explicitly silences or the design explicitly accepts (a
  `# pyright: ignore` with a reason; the weakenings `prompting.md` calls deliberate).

## 4. Verify every candidate

This is what separates a review from a list of guesses. For each candidate, do one of:

- **Probe it.** Write a short script to the session scratchpad, never the repo, and run it
  offline with `uv run python <scratchpad>/probe_<n>.py`. Fake every model with
  `TestModel` or `FunctionModel`, and Tavily by monkeypatching the client as
  [`testing.md` → *Faking Tavily*](../../../docs/design/testing.md#faking-tavily) does.
  Construct the failing input and show the wrong output, the missing error, or the
  crash. Keep the probe's one-line result for the finding.
- **Trace it.** For a finding a probe cannot reach, such as a doc contradiction or a
  missing edit, quote both sides: the code line and the design sentence it contradicts.
- **Drop it.** The probe passed, the trace showed the code was right, or you cannot name
  a concrete failure.

Then run the gates once:

```bash
make check-all
```

A failure is one Important finding with the failing output.

**Never run anything that calls a real model provider or real Tavily**, including `make
integration-tests` and `make e2e-tests`, a guide in `docs/guides/`, or a probe that
sources `.env`. It costs the user money, and nothing in a review justifies that. If a
finding can only be shown live, mark it PLAUSIBLE and say so.

Mark each surviving finding:

- **CONFIRMED.** A probe or a trace demonstrated it.
- **PLAUSIBLE.** The reasoning holds but could not be demonstrated offline. Say why.
  Keep these few; if most findings are PLAUSIBLE, the verification was not done.

## 5. Rank by severity

| Severity | Meaning |
|---|---|
| 🔴 **Important** | A bug this change adds or makes worse; a broken constraint or commitment; a prompt change without a procedure bump; a public-API change that breaks a caller; a design contradiction; a `CLAUDE.md` rule broken; a failing gate. Should be fixed before merge. |
| 🟠 **Pre-existing** | A real bug the change did not add but now relies on or exposes. |
| 🟡 **Nit** | Real but minor: a sharper error message, a missing edge-case test, a stale `updated:`, plan drift the design accepts. |

Order the findings Important first, then by how much damage each would do.
Do not inflate: a Nit labelled Important teaches the reader to skim the reds.

## 6. Write `pr_review.md`

Overwrite the file completely. Never append to or preserve a previous run: a stale finding
from another branch is a real hazard.

```markdown
# PR review: <PR title, or branch name>

<One line: what was reviewed — `main...<branch>` at <short sha>, N commits, M files —
and which implementation doc it was checked against, or that none applies.>

**Verdict:** <one sentence: ready to merge / merge after the Important findings / needs
rework, and the one reason that drives it.>

| | Count |
|---|---|
| 🔴 Important | N |
| 🟠 Pre-existing | N |
| 🟡 Nit | N |

## Findings

### 1. 🔴 <short claim, ≤ 60 characters>

`path/to/file.py:LINE` · <lens: correctness | constraint | design | repo rule | tests> ·
CONFIRMED

<What is wrong, in two to four sentences. Name the design section, ADR or CLAUDE.md rule
when one applies, and link it.>

**Failure scenario:** <the concrete input or state, and the wrong result. Quote the
probe's output.>

**Recommended fix:** <the change that resolves it, in a sentence or a few lines of code.
When more than one fix is reasonable, name the one you recommend and why. When the fix
changes behaviour, name the design doc it must edit in the same commit.>

### 2. …

## Checked and clean

<One line per lens that produced no finding, saying what was checked: "Transcript
invariant: ran a two-round proceeding under FunctionModel and checked every captured
part with assert_invariant_held; held." This is what lets the reader trust an empty
section.>

## Not reviewed

<Uncommitted files, generated files skimmed (`uv.lock`), anything skipped and why. Omit
the section if nothing was skipped.>
```

Rules for the body:

- **Reference code as `path:line`** in inline code, repo-relative, because the file may be
  pasted into GitHub, where chat-style links do not resolve. Use a line in the current file,
  not a diff hunk offset.
- **Each finding stands alone.** A reader who jumps to finding 5 must not need finding 2 to
  follow it.
- **No findings is a valid review.** Write the verdict, the empty table, and a full
  *Checked and clean* section. Do not pad with Nits to look thorough.
- Describe the code, not the process: "`_render_turn` emits the ledger into
  `AdvocateView`", not "I noticed that…".

## 7. Report

In chat, in a few lines:

- that `pr_review.md` was written, with a link to it;
- the verdict and the counts;
- the Important findings' one-line claims, so the user need not open the file to know
  whether to;
- anything not reviewed.

Then stop. Do not start fixing. If the user asks for fixes, that is a new request: fix in
the working tree, leave it unstaged, and update the design doc in the same change where a
fix changes behaviour (`CLAUDE.md` rule 2).

## Rules

- Read-only, except `pr_review.md`. Probes live in the scratchpad, never the repo.
- Overwrite `pr_review.md` entirely. Never commit it.
- Never stage, commit, push, check out a branch, or post to GitHub.
- Every finding has a concrete failure scenario, and was probed or traced. Drop what cannot
  be shown.
- Never run a live tier, a guide, or anything else that calls a real provider or Tavily.
- Never read `notes/`, `local/` or `.env`, and never print a secret.
- `docs/design/` is the measure of correct; a `docs/implementations/` doc is the measure of
  *complete*. Never read either the other way around, and never read `docs/journal/` as
  either.
- Never report what ruff or pyright report, style, or untouched code (except as
  Pre-existing).
