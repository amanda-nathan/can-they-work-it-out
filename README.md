# Can they work it out?

[![PyPI](https://img.shields.io/pypi/v/can-they-work-it-out.svg)](https://pypi.org/project/can-they-work-it-out/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**A privacy check for data you're about to publish: given every number in your release, could a reader work
out a number you meant to keep hidden?**

![How a hidden row comes back by subtracting published numbers](https://raw.githubusercontent.com/amanda-nathan/can-they-work-it-out/main/docs/leak.png)

Agencies hide results for very small groups so no one can tell how a single person did. That protection is
usually checked one table at a time — but readers don't read one table at a time. When a release publishes a
total and all-but-one of its parts, the hidden part comes back with one subtraction:

```
All students:            50 tested, 30 met the standard
Without disabilities:    46 tested, 30 met the standard
---------------------------------------------------------
With disabilities:        4 tested,  0 met the standard   ← never published, but 50−46 and 30−30 give it away
```

Four children, and now anyone who knows who they are knows none of them met the standard. This tool finds every
place a release leaks like that, so you can close it before you publish — not after.

It reports **counts only**: how many hidden groups are reconstructable, and where (which table and group), never
the recovered values. It runs on your own machine; your data never leaves it.

## Try it in ten seconds

```
pip install can-they-work-it-out
canworkitout demo
```

```
Checked: demo release (made-up numbers)
  hidden groups: 2
  fully worked out from what you published: 2
  of those, small groups the release meant to protect: 2
      a single student: 1
  to close every one of these, hide about 2 more cells
```

## Use it on your own file

**Tidy file** (one row per group, a count per outcome, groups that sum to a total — most open-data CSVs):

```
canworkitout inspect your_file.csv --out your.json    # works out the columns and writes a profile
canworkitout check   your_file.csv --profile your.json
```

**Messy file** (title banners, commas in numbers, `*` for hidden, two spellings of one group): clean it first
with `canworkitout prep`, which has a **free local** option (Ollama, nothing leaves your machine), a **free
paste-into-any-chatbot** option, and a paid Claude-API option. The AI only reshapes the file; every number is
moved by code and the leak-finding is done by the solver — so the AI can't invent or hide a leak. Steps for all
three are in [QUICKSTART.md](QUICKSTART.md).

## What it needs

Counts of people in groups that add up to a whole — test results by student group, cases by age band, and the
like. It does **not** work on free text, one-row-per-person records, percentages with no counts behind them, or
a wide layout with groups as columns (reshape that first). If it can't find counts that sum to a total, it says
so and stops.

## How it works

1. Each hidden value is an unknown whole number with a known range.
2. Each published total is an equation over those unknowns.
3. It tightens the ranges one equation at a time (plain subtraction), then a linear solver checks each remaining
   unknown across all the equations at once. If an unknown can take only one value, a reader can work it out.

Anything it reports as reconstructable really is. It can miss some (it reasons in whole numbers only when
rounding), so its counts are a floor, not a ceiling. It only trusts a group total when the published parts
reconcile exactly, so it won't act on numbers that contradict each other.

## A smaller example, and an AI guardrail

The same idea beyond big tables — and the same check used to warn an AI assistant before it approves a draft
answer that would leak one group's result to another:

```
python3 examples/partner_network.py
python3 examples/assistant_draft.py
```

## Tests

```
python3 -m pytest -q
```

Needs Python 3.10+, `numpy`, and `scipy`.
