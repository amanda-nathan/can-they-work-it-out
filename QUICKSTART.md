# Quickstart: check your own file

You do **not** need any AI setup, any account, or any `agent.md` for the core tool. You only need an API key
for the optional step that cleans a messy file, and even then it's just one environment variable.

## Install

```
uv pip install -e .          # or: pip install -e .
```

## 1. If your file is already tidy (most open-data CSVs) — no key, no AI

A tidy file has one row per group, a count for each outcome, and groups that add up to a whole.

```
canworkitout inspect your_file.csv --out your.json   # writes a profile it figured out
canworkitout check  your_file.csv --profile your.json
```

That's the whole thing. Nothing leaves your computer. No API key.

## 2. If your file is messy — have an AI reshape it first

Messy = title banners, commas in numbers, `*` or blanks for hidden cells, the same group spelled two ways,
stray `TOTAL` rows. The `prep` step gets an AI to work out *how to reshape it* (never the numbers), then your
machine applies that and derives the profile. **The AI only reshapes; the math stays in the solver, so it
cannot invent or hide a leak.** `prep` prints the cleaned table — look at it before trusting the result.

Pick whichever AI fits you. Three of these are free:

**Free, and private (recommended for student data): a local model via [Ollama](https://ollama.com).**
Nothing leaves your computer.
```
# install Ollama, then:  ollama pull llama3.1
canworkitout prep your_messy_file.csv --provider ollama --model llama3.1
```

**Free, no install: paste into any chatbot.** Prints a prompt for free ChatGPT / Claude / Gemini; save its
JSON answer and feed it back.
```
canworkitout prep your_messy_file.csv --provider manual        # prints the prompt to paste
canworkitout prep your_messy_file.csv --recipe answer.json     # applies what you got back
```

**Paid, highest quality: the Claude API.** A fraction of a cent per file.
```
export ANTHROPIC_API_KEY=sk-ant-...          # a key from console.anthropic.com
uv pip install -e ".[ai]"
canworkitout prep your_messy_file.csv --model claude-haiku-5-5   # cheapest; drop --model for the default
```

Then, with any of them:
```
canworkitout check your_messy_file.tidy.csv --profile your_messy_file.tidy.profile.json
```

## What the check tells you

- how many hidden small groups a reader could reconstruct from what you published,
- which table and group they're in (never their recovered values),
- how many extra cells to hide to close the leak.

## What it needs from the data

Counts of people in groups that add up to a whole (e.g. test results by student group, cases by age band).
It does **not** work on free text, one-row-per-person records, or percentages with no counts behind them.
```
