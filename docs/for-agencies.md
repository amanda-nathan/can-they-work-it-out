# A step-by-step guide for data owners

This is a short walkthrough for anyone who publishes a data release with suppressed small groups (school
test results, health counts, anything where small categories are held back to protect people) and wants to
check, before or after publishing, whether those small groups can be reconstructed from the numbers that
*were* published.

**What it does:** it reads your release and reports whether a suppressed small group can be recovered by
subtracting the numbers you published. It reports **counts and locations only — never a recovered value — and
it runs entirely on your own machine, so your data never leaves it.**

## Before you start

You need Python 3.10 or newer:

```
python3 --version
```

## Step 1 — Install it

```
pip install can-they-work-it-out
```

## Step 2 — See it work on the built-in example

```
canworkitout demo
```

```
Checked: demo release (made-up numbers)
  VERDICT: EXPOSED  -- 2 small group(s) the release meant to protect can be recovered from what you published.
  of those, small groups the release meant to protect: 2
      a single student: 1
      how they leak: {'subtraction': 2}
  to close every one of these, hide about 2 more cells
```

## Step 3 — Point it at your own file

Let it read your CSV and write a starting profile (which columns are the groups, the counts, the total):

```
canworkitout inspect your_file.csv --out your.json
```

It auto-detects the common case where a whole splits into a named pair (for example
`All Students = Low Income + Non-Low Income`) and writes that into `your.json`. Open the file and confirm the
`splits` it found; if your release has a split it could not verify, you can add it there by hand.

## Step 4 — Get the verdict, one example, and the full list

```
canworkitout report your_file.csv --profile your.json --locations-csv leaks.csv
```

Example output:

```
VERDICT: EXPOSED
1 small group(s) the release meant to protect can be recovered from what you published.

A worked example (location only; the recovered values are deliberately not shown):
  school=School 03, grade=4, group=Low Income
  This group comes to a single student. That one person's full breakdown is then
  determined by the same subtraction.

The fix (secondary suppression): whenever you omit one side of a pair because it is too
small, also omit the whole (or the side you did publish) for that same table ...
```

`leaks.csv` is the full list — **location and size only, no scores:**

```
school,grade,group,group_size,recoverable_by
School 03,4,Low Income,1,subtraction
```

## Reading the verdict

- **EXPOSED** — at least one small group can be recovered. See the report and `leaks.csv`, then apply the fix.
- **CLEAN** — the file has suppression and nothing small is recoverable on this check.
- **DOESN'T FIT** — the checker can't analyze this file (no additive count structure, or nothing is
  suppressed), so it says so rather than guess. Not every file has this vulnerability.

## How a group leaks, and the fix

A leak is labeled `subtraction` (plain all-minus-one arithmetic) or `system` (recoverable only when several
overlapping breakdowns of the same total are solved together — this is the case that defeats ordinary
pairwise or complementary suppression). Either way the fix is the same: when you omit one side of a pair
because it is too small, also omit the whole (or the side you did publish) for that same table, so the
omitted group can no longer be recovered by subtraction.

Questions or issues: https://github.com/amanda-nathan/can-they-work-it-out/issues
