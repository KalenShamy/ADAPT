# Usage

Run the converter from `src/`:

```sh
cd src
../.venv/bin/python -m converter <protocol>.pdf --out-dir ../output
```

Input is a PDF or a Word (.docx) file. In a .docx, tracked insertions are kept and tracked deletions are dropped. In a PDF, scanned pages stay images; there is no OCR. In Word, update the table of contents to populate page numbers.

## Options

- `--llm cli|codex|api` picks the backend (default `cli`, the local `claude` CLI); `--model` overrides its model.
- `--skip-generate` stops after the pre-LLM document and makes no LLM calls.
- `--skip-review` skips the LLM check of sections copied from v010. That check compares each one to what ICH M11 requires and adds missing content to `<name>.docx` as yellow-highlighted paragraphs after the block they follow. Keep a suggestion by removing the highlight, or delete it; copied text is never changed. `--skip-generate` also skips it.
- `--no-fhir` skips `<name>.fhir.json`, which is otherwise written from the generated JSON next to the docx (never written with `--skip-generate`).
- `--dump-context` writes `<name>.context.json`: each section's M11 format and the source content chosen for it.
- `--validate-cesharp` checks the final docx's CeSHarP structure by importing it to USDM and running the usdm4 rules (`tools/validate_cesharp.py`, Python 3.12). The full report goes to `<name>.cesharp.txt` and a summary to `<name>.report.txt`. With `--skip-generate` it checks `<name>.pre-llm.docx`.
- `--quiet` hides the progress messages (stage names, `[review] 12/87 <section>` counts and elapsed time) that go to stderr. The report lines on stdout are unchanged.
- `--template` and `--crosswalk` override the defaults.

## Output files

Per input, in `--out-dir`:

| File | What it is |
|---|---|
| `<name>.json` | Protocol JSON (`schema/protocol.schema.json`), validated before anything else is written |
| `<name>.layout.json`, `<name>.assets/` | Layout sidecar: formatting, merged-cell tables, figures. Keep them with the JSON |
| `<name>.pre-llm.docx` | v011 document before any LLM content |
| `<name>.generated.json` | Protocol JSON after LLM drafting; drafted blocks have origin `ai_generated` |
| `<name>.docx` | v011 document with LLM-drafted sections highlighted yellow |
| `<name>.fhir.json` | Unless `--no-fhir`: FHIR document Bundle (see [fhir.md](fhir.md)) |
| `<name>.report.txt` | Unmatched sections and the LLM step's result |

## Render JSON again

To render a protocol JSON to docx again, for example after editing `<name>.generated.json` by hand, without re-running extraction or the LLM:

```sh
../.venv/bin/python -m converter.render ../output/<name>.generated.json
```

It reads `<name>.layout.json` and `<name>.assets/` from the same folder, checks the JSON against the schema, and writes `<name>.docx` (or `<name>.pre-llm.docx` from `<name>.json`). `--out` picks another path and `--template` another template.
