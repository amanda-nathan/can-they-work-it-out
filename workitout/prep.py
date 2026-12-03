"""Turn a messy file into the tidy shape the checker needs, with an AI doing only the reshaping.

The AI never sees its job as "find the leak" and never writes a single count. It returns a recipe: where the
real header is, which columns are what, how a hidden cell is written, which labels are the same group under
different spellings, and which rows are junk to drop. This module applies that recipe to the file in plain
Python, so every number is moved by code, not by the model. The verified splits then come from inspect.py,
which checks the arithmetic. If the AI gets the reshaping wrong, you see it in the tidy table before any check
runs.

Needs the `anthropic` package (pip/uv install 'can-they-work-it-out[ai]') and API credentials
(ANTHROPIC_API_KEY, or `ant auth login`).
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from .inspect import inspect_csv

RECIPE_SYSTEM = """You prepare messy public-data spreadsheets so a privacy tool can read them. You never \
compute, change, or output any count. You only describe how to reshape the file. Respond with a single JSON \
object and nothing else."""

RECIPE_PROMPT = """Here are the first lines of a CSV someone wants to check for a privacy problem. It holds \
counts of students (or people) broken into groups that add up to a whole, but it may be dressed up with title \
rows, commas in numbers, odd suppression marks, and the same group written more than one way.

Return a JSON object with exactly these keys:
- "header_row": 0-based index of the line that holds the real column headers.
- "key_columns": columns that identify one table (e.g. a school, a subject). List of header names.
- "group_column": the header name of the column holding the student groups (the one with a value like "All Students").
- "grade_column": the header name of the grade column, or null if there isn't one.
- "level_columns": the header names of the outcome counts that add up to the total (e.g. exceeded, met, ...).
- "total_column": the header name of the tested/total count, or null.
- "suppression_markers": the exact strings used to mean "hidden here" (e.g. ["*", "", "N/A", "s"]).
- "group_renames": an object mapping each messy group label to ONE clean canonical label, so the same group \
written two ways (e.g. "Students w/ Disabilities" and "SWD") maps to the same value. Use "All Students" for the \
overall row and "All Grades" for a grade total if present. Include only labels that need changing.
- "drop_rows": a list of {"column": name, "equals": value} for junk/duplicate rows to remove (e.g. a repeated \
"TOTAL" row that duplicates "All Students").

Do not include any counts or any other keys. Here is the file:

```
%s
```"""


def _parse_recipe(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise SystemExit("the model did not return a recipe I could read; try again or clean the file by hand.")
    return json.loads(m.group(0))


def _recipe_via_anthropic(raw_text: str, model: str) -> dict:
    """Paid, highest quality. Uses the Claude API (key or `ant auth`)."""
    try:
        from anthropic import Anthropic
    except ImportError:
        raise SystemExit("this path needs the anthropic package. Install with:  uv pip install 'can-they-work-it-out[ai]'")
    client = Anthropic()
    try:
        msg = client.messages.create(
            model=model, max_tokens=2000, system=RECIPE_SYSTEM,
            messages=[{"role": "user", "content": RECIPE_PROMPT % raw_text}],
        )
    except Exception as e:  # noqa: BLE001 - surface a friendly auth/network message
        raise SystemExit(f"could not reach the Claude API ({e}).\n"
                         "Set ANTHROPIC_API_KEY, or use --provider ollama (free, local) or --provider manual.")
    return _parse_recipe("".join(getattr(b, "text", "") for b in msg.content))


def _recipe_via_ollama(raw_text: str, model: str, base_url: str) -> dict:
    """Free and local. Runs on the user's own machine via Ollama; the data never leaves the computer.
    Install Ollama (ollama.com), then e.g. `ollama pull llama3.1`. Small models are less reliable, so
    the tidy table it produces is worth checking closely."""
    import urllib.request
    body = json.dumps({
        "model": model,
        "messages": [{"role": "system", "content": RECIPE_SYSTEM},
                     {"role": "user", "content": RECIPE_PROMPT % raw_text}],
        "stream": False, "format": "json",
    }).encode()
    req = urllib.request.Request(base_url.rstrip("/") + "/api/chat", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            data = json.load(r)
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"could not reach a local Ollama at {base_url} ({e}).\n"
                         "Install from ollama.com and `ollama pull <model>`, or use --provider manual.")
    return _parse_recipe(data.get("message", {}).get("content", ""))


def print_manual_prompt(raw_text: str) -> None:
    """Free, no install. Print a prompt the user pastes into any chatbot; they save the JSON answer and
    re-run with --recipe."""
    print("\n" + "=" * 70)
    print("Copy everything below into any chatbot (free ChatGPT, Claude, Gemini, a local model).")
    print("Save its JSON answer to a file, then run:")
    print("    canworkitout prep <your.csv> --recipe <that-file.json>")
    print("=" * 70 + "\n")
    print(RECIPE_SYSTEM + "\n")
    print(RECIPE_PROMPT % raw_text)


def _clean_number(v: str) -> str:
    return v.replace(",", "").replace('"', "").strip()


def apply_recipe(raw_path: str, recipe: dict, tidy_path: str) -> dict:
    """Apply the AI's reshaping recipe to the file in plain Python. Returns a small summary (no counts)."""
    lines = Path(raw_path).read_text().splitlines()
    header_row = recipe.get("header_row", 0)
    reader = csv.DictReader(lines[header_row:])

    grp = recipe["group_column"]
    grade = recipe.get("grade_column")
    levels = recipe["level_columns"]
    total = recipe.get("total_column")
    keys = recipe["key_columns"]
    markers = set(recipe.get("suppression_markers", []))
    renames = recipe.get("group_renames", {})
    drops = recipe.get("drop_rows", [])

    out_cols = keys + ([grade] if grade else []) + [grp] + levels + ([total] if total else [])
    count_cols = levels + ([total] if total else [])

    seen, rows_out, merged, dropped = set(), [], 0, 0
    for r in reader:
        if any(r.get(d["column"]) == d["equals"] for d in drops):
            dropped += 1
            continue
        r = dict(r)
        r[grp] = renames.get(r.get(grp, ""), r.get(grp, ""))
        for c in count_cols:
            val = _clean_number(r.get(c, "") or "")
            r[c] = "s" if (val in markers or r.get(c, "") in markers) else val
        ident = tuple(r.get(c, "") for c in keys) + ((r.get(grade, ""),) if grade else ()) + (r[grp],)
        if ident in seen:
            merged += 1  # same group appeared twice (two spellings) -> keep the first
            continue
        seen.add(ident)
        rows_out.append({c: r.get(c, "") for c in out_cols})

    with open(tidy_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=out_cols)
        w.writeheader()
        w.writerows(rows_out)
    return {"rows": len(rows_out), "merged": merged, "dropped": dropped,
            "header_row": header_row, "renames": len(renames), "markers": sorted(markers)}


def prep(raw_path: str, model: str, tidy_out: str | None, profile_out: str | None, small_max: int,
         provider: str = "anthropic", base_url: str = "http://localhost:11434", recipe_path: str | None = None) -> None:
    raw_text = "\n".join(Path(raw_path).read_text().splitlines()[:60])

    if recipe_path:                                   # a recipe already produced (e.g. pasted from a free chatbot)
        print(f"Using the recipe in {recipe_path} (no AI call).")
        recipe = json.loads(Path(recipe_path).read_text())
    elif provider == "manual":
        print_manual_prompt(raw_text)
        return
    elif provider == "ollama":
        print(f"Asking a local Ollama model ({model}) how to reshape {raw_path} — free, nothing leaves this machine...")
        recipe = _recipe_via_ollama(raw_text, model, base_url)
    else:
        print(f"Asking {model} how to reshape {raw_path} (structure only, never the numbers)...")
        recipe = _recipe_via_anthropic(raw_text, model)

    tidy_out = tidy_out or str(Path(raw_path).with_suffix("")) + ".tidy.csv"
    summary = apply_recipe(raw_path, recipe, tidy_out)

    print(f"\n  header found on line {summary['header_row'] + 1}")
    print(f"  group column: {recipe['group_column']}   grade: {recipe.get('grade_column')}")
    print(f"  counts: {recipe['level_columns']}  total: {recipe.get('total_column')}")
    if summary["markers"]:
        print(f"  treated as hidden: {summary['markers']}")
    if summary["renames"]:
        print(f"  group labels cleaned up: {summary['renames']}")
    if summary["merged"]:
        print(f"  merged {summary['merged']} duplicate group rows (same group, different spelling)")
    if summary["dropped"]:
        print(f"  dropped {summary['dropped']} junk rows")
    print(f"  wrote tidy file: {tidy_out}  ({summary['rows']} rows)")
    print("\n  >>> look at the tidy file above before trusting the result. The AI reshaped it; it never"
          "\n      touched a number, but check that the groups and counts landed in the right columns. <<<")

    # the profile (and its splits) come from the arithmetic-checking detector, not from the AI
    print("\n  Now deriving a profile from the CLEAN file (splits are verified by arithmetic, not by the AI):")
    profile_out = profile_out or str(Path(tidy_out).with_suffix("")) + ".profile.json"
    inspect_csv(tidy_out, emit=profile_out, small_max=small_max)
