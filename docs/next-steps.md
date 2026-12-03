# Next steps

## Pass the M11 check

The [M11 checker](../README.md#check-a-document-against-ich-m11) is the measure of how close ADAPT's output is to ICH M11. On the Demo-01234 example it fails 27 of 575 requirements, and most of them are output ADAPT could produce correctly:

- Order: some title-page and 1.1.2 Overall Design labels, and the section 6 interventions table columns, come in a different order than M11 gives.
- Codes and formats: section 6 table values use the source's words ("Experimental", "Provided centrally by the sponsor") where M11 wants its coded terms ("Experimental Arm", "Centrally Sourced"), and the version date is "14-Nov-2026" instead of ISO 8601 (2026-11-14).
- Missing parts: no Estimand Characteristics under each secondary objective, no 9.2.5 heading, and no Back-up Method for Reporting in 9.2.

Run the checker on a converted protocol to see the full list:

```sh
.venv/bin/python tools/m11_requirements.py <protocol>.docx
```

The checker's own tests (`tests/test_m11_spec.py`) also fail in 233 cases. They need to be gone through one by one to tell checker bugs from gaps in the test fixtures.

## Standard terminology codes

Dose form and route are coded from the CDISC SDTM subsets, and drug names and conditions from NCI Thesaurus concepts, all via `src/converter/terminology/`. M11 asks for MedDRA, WHO INN and EDQM codes in some of those slots, but they aren't free downloads, so the slots carry NCIt codes until a source is added to `registry.py`.

## Known issues

Each of these changes output when fixed, so they are listed here until then.

- Word input: a table cell that holds only "—" or "[REDACTED]" comes out empty.
- Trial phase on the title page is misread for some wordings, and still marked high confidence: "Phase 1b/2" becomes Phase 2, "Phase 2b/3" becomes Phase 3, and "A Phase 2 study of drug I" becomes Phase 2/Phase 1.
- Notes from reading the title page are not written to `<name>.report.txt`.
- PDF input: a wrapped line that starts with a short abbreviation ("vs. placebo", "etc. were", "no. 5") starts a new paragraph mid-sentence.
- PDF input: control characters in the PDF text (e.g. form feed) make the conversion crash. Not yet seen in a real PDF.
- `--llm api`: one API error stops the whole LLM step instead of failing only that section. `--llm codex` can mis-read replies containing non-ASCII characters (e.g. "≥") on systems whose default encoding isn't UTF-8.
- `--llm api` caps replies at 4096 tokens, which may cut off long objectives or analyses replies. Not checked against real protocols.
- If the model returns a single string where a list is expected, country requirements and analyses split it into one-character paragraphs, and an objective's estimands become one empty estimand per character.
- `--crosswalk` is not used when building the LLM prompts' section context; those always use `resources/research/crosswalk.tsv`.
- Renumbering (`converter/render/renumber.py`) does not count objectives or added subsections, while the docx renderer does. A section with both objectives and numbered subsections would get wrong TOC and cross-reference numbers. No current section has both.
- The negative cases in `schema/test_protocol_schema.py` only check that validation fails, not which error it fails with, so a case can pass for the wrong reason.
