---
status: current
updated: 2026-11-30
---

# Implementations

**How the design gets built, one PR at a time.** Each document here is the
implementation detail for a single pull request: what that PR touches, the
order the pieces land in, the modules and tests it adds, and the decisions that
are small enough to make inside a PR rather than in an ADR.

`../design/` says what the system should be. These say how one slice of it gets
written. **Where the two disagree, `../design/` wins** — it is the target, and
an implementation doc that contradicts it is describing a mistake, not a
change. If the code genuinely needs to diverge, the design doc is what is
wrong, and fixing it is part of the same commit (`CLAUDE.md` rule 2).

## The plan

**This table is the order.** The filenames carry no number, so resequencing the
plan or splitting one PR into two is an edit here rather than a rename and a
hunt for inbound links.

| # | Doc | Depends on | PR | Status |
|---|---|---|---|---|
| 1 | [`schemas.md`](./schemas.md) | — | 19 | `current` |
| 2 | [`contract-probes.md`](./contract-probes.md) | — | 20 | `current` |
| 3 | [`web-search-tool.md`](./web-search-tool.md) | 1 | 21 | `current` |
| 4 | [`rendering.md`](./rendering.md) | 1 | 23 | `current` |
| 5 | [`tribunal-construction.md`](./tribunal-construction.md) | 1, 4 | 24 | `current` |
| 6 | [`ledgering-toolset.md`](./ledgering-toolset.md) | 1, 4 | 25 | `current` |
| 7 | [`proceeding-core.md`](./proceeding-core.md) | 5, 6 | 26 | `current` |
| 8 | [`round-loop.md`](./round-loop.md) | 7 | 28 | `current` |
| 9 | [`failures.md`](./failures.md) | 7, 8 | 29 | `current` |
| 10 | [`stream-ordering.md`](./stream-ordering.md) | 7, 9 | 30 | `current` |
| 11 | [`ledger-names-the-call.md`](./ledger-names-the-call.md) | 6 | 32 | `current` |
| 12 | [`guides.md`](./guides.md) | 9, 10, 11 | 31 | `current` |
| 13 | [`content-moderation-guide.md`](./content-moderation-guide.md) | 12 | 33 | `current` |
| 14 | [`confidence.md`](./confidence.md) | 12, 13 | 34 | `current` |
| 15 | [`zero-one-zero.md`](./zero-one-zero.md) | all | 35 | `current` |
| 16 | [`round-one-advocate.md`](./round-one-advocate.md) | — | — | `draft` |
| 17 | [`docs-site.md`](./docs-site.md) | — | — | `draft` |
| 18 | [`excerpt-check.md`](./excerpt-check.md) | — | — | `draft` |
| 19 | [`benchmark.md`](./benchmark.md) | 18 | — | `draft` |
| 20 | [`ruling-cites-evidence.md`](./ruling-cites-evidence.md) | 16 | — | `draft` |
| 21 | [`local-file-tool.md`](./local-file-tool.md) | — | — | `draft` |
| 22 | [`web-search-images.md`](./web-search-images.md) | — | — | `draft` |
| 23 | [`sql-tool.md`](./sql-tool.md) | 21 | — | `draft` |
| 24 | [`tool-cost.md`](./tool-cost.md) | — | 40 | `current` |
| 25 | [`web-search-cost.md`](./web-search-cost.md) | 24 | 41 | `current` |

Rows 16 onward are the plan past `0.1.0`: 16 ships alone as `0.1.1`, and 18
and 20–22 make up `0.2.0`. Row 23 follows, in a release not yet chosen. Rows 24 and 25 add cost tracking
([`../design/cost.md`](../design/cost.md)); they add public API, so they ship in
a minor release, also not yet chosen. Why it is in this order, and what was left out, is
in [the 2026-10-18 journal entry](../journal/2026-10-18-planning-past-zero-one-zero.md).

## Naming

Named for the subject, no numbers: `package-skeleton.md`,
`transcript-types.md`, `round-loop.md` — the same convention as
[`../design/`](../design/), for the same reason. `../decisions/` numbers its
files because an ADR is immutable and never reorders; a build plan reorders,
which is exactly what a number in a filename cannot survive.

**The GitHub PR number is not knowable when the document is written** — the doc
is authored before the PR exists and lands inside it. It goes into the
frontmatter as `pr:` once the PR is open, and into the table above:

```yaml
---
status: current
updated: 2026-09-20
pr: 17
---
```

## What one contains

Enough that the PR could be written by someone who has read `../design/` and
nothing else about the work in flight:

- **Scope** — what lands in this PR, and explicitly what does not.
- **Which design documents it implements**, by section. A PR that implements
  nothing in `../design/` is a PR with no spec.
- **The files it adds or changes**, and what goes in each.
- **The tests it brings**, and the tier each lives in — a PR whose behaviour is
  untested in `tests/` has not landed (`CLAUDE.md` → Tests).
- **What it depends on** — the documents that must land first, by name. The
  table above orders the plan; each document states its own dependencies, so a
  reader who opens one in the middle is not required to read the index first.
- **Open questions** for that PR, resolved before it merges.

**Three of those six are written later.** `Scope`, `Implements`, and
`Depends on` are drawn from [`../design/`](../design/), which is settled: they
are as knowable the day the plan is written as they will ever be, and every
document here carries them from the start. The files, the tests, and the open
questions are drawn from code that does not exist yet. Written before the PR
begins they are guesses, and a guess in this directory does not sit quietly —
it reads as authority to whoever builds the eighth PR, and steers the work it
was only meant to describe. So those three sections stand as *Filled in when
this PR starts.* until the PR opens. **The empty section is the plan working,
not a gap to close.**

## Status, and what it means

The standard frontmatter carries the state of the work:

- `draft` — planned. No PR is open, and the document is a proposal that may
  change.
- `current` — built. A PR is open and expected to merge as it stands, and the
  document records what that PR contains.
- `superseded` — the approach was abandoned or replaced. Leave the file in
  place with a line naming the document that replaced it.

**`current` is stamped when the PR opens, not when it merges**, and that is a
deliberate trade. The number and the built-or-planned fact become knowable at
the same moment — the moment the PR is opened — and that is the one session
holding both. Waiting for the merge splits the edit across two sessions, and
the second one never happens: nothing fires on a merge, which is how a plan
directory ends up full of `draft` documents describing shipped code.

What it costs is an assumption: that the PR merges essentially as it stands. It
is stated out loud whenever the stamp is applied, and it is wrong sometimes. A
PR that changes shape under review is a document that needs correcting before
it lands — the same obligation `CLAUDE.md` rule 2 puts on a design doc, and the
review is where it gets caught.

**Opening a PR edits three things besides the code.** The document's `status`
becomes `current` and its frontmatter gains the `pr:` number; the table above
gains that number too; and the `Scope` of every document listing this one under
`Depends on` is re-read and corrected wherever the build has invalidated it.
That third edit is what earns the deferral above: deciding the files and tests
late only pays if what the build taught is carried into the documents still
ahead. Skipping it leaves the rest of the plan derived from the design alone —
which is where it already was.

The [`create-pr-summary`](../../.claude/skills/create-pr-summary/SKILL.md)
skill makes the first two edits and asks about the third, which keeps all three
in one place rather than in three habits.

A `current` implementation doc is **history, not spec**. Once the PR is written
the code is the truth about the code and `../design/` is the truth about the
intent; the implementation doc is kept as the record of how that slice was cut.
Do not read one to learn how the system currently behaves.

## What does not belong here

- **A decision that binds future work** — that is an ADR in
  [`../decisions/`](../decisions/), even if it was made while writing the PR.
- **A change to how the system behaves** — that edits [`../design/`](../design/)
  in the same commit.
- **How an episode of work actually went** — the constraint found only by
  building, the dead end worth not repeating — that is
  [`../journal/`](../journal/).
- **Session state** — where the work stands overall is
  [`../progress.md`](../progress.md).
