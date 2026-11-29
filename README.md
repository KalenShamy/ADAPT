# Automated Document Assembly for Protocol Transformation (ADAPT)

Convert TransCelerate CPT v010 protocol PDFs or Word files into CPT v011 Word documents. Sections that v011 requires but v010 has no source for are drafted by an LLM from the protocol's own text and highlighted for review. Mapping uses `resources/research/crosswalk.tsv`.

## How it works

```mermaid
---
config:
  theme: base
  themeVariables:
    primaryColor: "#ffffff"
    primaryBorderColor: "#94a3b8"
    lineColor: "#64748b"
    clusterBkg: "#f8fafc"
    clusterBorder: "#cbd5e1"
    edgeLabelBackground: "#ffffff"
---
flowchart TB
    subgraph IN["Input"]
        pdf["TransCelerate v010 protocol<br/><i>PDF or Word .docx</i>"]
    end
    subgraph REF["Reference material"]
        direction TB
        cw["Crosswalk mapping"]
        m11["ICH M11<br/>template + spec"]
        term["Terminology<br/><i>NCIt · CDISC</i>"]
        ig["HL7 FHIR IG<br/><i>M11 → FHIR</i>"]
    end
    subgraph S1["Step 1 · Extract, no AI"]
        direction LR
        ext["Extract<br/>text · tables · figures"] --> place["Place into<br/>v011 structure"]
        place --> json[("Protocol JSON<br/><i>each value tracks its source</i>")]
        json --> draft["v011 draft .docx<br/><i>gaps stay placeholders</i>"]
    end
    subgraph S2["Step 2 · AI drafting"]
        direction LR
        prompts["Section prompts"] --> llm["LLM<br/><i>codex · claude · api</i>"]
        llm --> json2[("Updated JSON<br/><i>marked ai_generated</i>")]
    end
    subgraph S3["Step 3 · Outputs"]
        direction TB
        docx["v011 protocol .docx<br/><i>AI text highlighted</i>"]
        fhir["FHIR Bundle<br/><i>rule-based, no AI</i>"]
        report["Report<br/><i>unmapped · drafted · failed</i>"]
    end
    subgraph CHK["Checks"]
        direction TB
        schema["JSON Schema"]
        m11val["M11 docx validator"]
        fhirval["HL7 FHIR validator"]
        human{{"Human review"}}
    end

    pdf --> S1
    S1 ==> S2
    S2 --> S3
    S3 --> CHK
    REF -.-> S1
    REF -.-> S2

    classDef input fill:#eff6ff,stroke:#3b82f6,color:#1e3a8a,stroke-width:1.5px
    classDef ref fill:#f1f5f9,stroke:#64748b,color:#1e293b,stroke-width:1.5px
    classDef step fill:#eff6ff,stroke:#3b82f6,color:#1e3a8a,stroke-width:1.5px
    classDef data fill:#ecfdf5,stroke:#10b981,color:#064e3b,stroke-width:1.5px
    classDef ai fill:#fef3c7,stroke:#d97706,color:#78350f,stroke-width:1.5px
    classDef out fill:#fee2e2,stroke:#dc2626,color:#7f1d1d,stroke-width:1.5px
    classDef check fill:#ecfdf5,stroke:#10b981,color:#064e3b,stroke-width:1.5px
    classDef review fill:#d1fae5,stroke:#047857,color:#064e3b,stroke-width:2.5px

    class pdf input
    class cw,m11,term,ig ref
    class ext,place,draft,prompts step
    class json,json2 data
    class llm ai
    class docx,fhir,report out
    class schema,m11val,fhirval check
    class human review

    linkStyle 0,1,2,3,4,5,6,7,8 stroke:#475569,stroke-width:2px
    linkStyle 9,10 stroke:#64748b,stroke-width:1.5px,stroke-dasharray:4 3
```

`resources/research/crosswalk.tsv` maps each v010 section to its v011 destination. Sections with no v010 source go to the LLM step.

```mermaid
---
config:
  theme: base
  themeVariables:
    primaryColor: "#ffffff"
    primaryBorderColor: "#94a3b8"
    lineColor: "#64748b"
    clusterBkg: "#f8fafc"
    clusterBorder: "#cbd5e1"
    edgeLabelBackground: "#ffffff"
---
flowchart LR
    subgraph V10["CPT v010"]
        direction TB
        a0["Title page &<br/>Abbreviations"]
        a1["1 Protocol Summary"]
        a2["2 Introduction"]
        a3["3 Objectives & Endpoints"]
        a4["4 Study Design"]
        a5["5 Study Population"]
        a6["6 Study Intervention"]
        a7["7 Discontinuation"]
        a8["8 Assessments & Procedures"]
        a9["9 Statistical Considerations"]
        a10["10 Supporting Documentation<br/>(Appendices 1-9)"]
        a11["11 References"]
    end
    subgraph V11["CPT v011"]
        direction TB
        b0["Title page<br/><i>no v010 source: confidentiality,<br/>version, local sponsor</i>"]
        b1["1 Protocol Summary"]
        b2["2 Introduction"]
        b3["3 Objectives & Estimands"]
        b4["4 Trial Design<br/><i>also 6.7 continued access<br/>no v010 source: 4.2.2, 4.2.4-4.2.7 rationales</i>"]
        b5["5 Trial Population<br/><i>also 10.1.4 recruitment, 10.4 contraception</i>"]
        b6["6 Trial Intervention<br/><i>also 4.3 dose justification<br/>no v010 source: 6.3 administration, 6.9.3 other NIMP</i>"]
        b7["7 Discontinuation<br/><i>also 10.6 liver stopping criteria</i>"]
        b8["8 Assessments & Procedures<br/><i>also 10.5 genetics</i>"]
        b9["9 Adverse Events & Safety (new)<br/><i>from 8.4, 10.3, 10.7<br/>no v010 source: 9.1.3 product complaints</i>"]
        b10["10 Statistical Considerations<br/><i>no v010 source: 10.3 demographics & baseline</i>"]
        b11["11 Trial Oversight<br/><i>no v010 source: 11.2.2 sponsor, 11.5 insurance,<br/>11.6 RBQM, 11.10 deviations</i>"]
        b12["12 Appendix: Supporting Details"]
        b13["13 Appendix: Glossary<br/><i>from the v010 abbreviations</i>"]
        b14["14 Appendix: References"]
    end

    a0 --> b0
    a1 --> b1
    a2 --> b2
    a3 --> b3
    a4 --> b4
    a5 --> b5
    a6 --> b6
    a7 --> b7
    a8 --> b8
    a9 --> b10
    a10 --> b11
    a10 --> b12
    a11 --> b14
    a8 -.-> b9
    a10 -.-> b9

    classDef old fill:#eff6ff,stroke:#3b82f6,color:#1e3a8a,stroke-width:1.5px
    classDef new fill:#ecfdf5,stroke:#10b981,color:#064e3b,stroke-width:1.5px
    classDef added fill:#d1fae5,stroke:#047857,color:#064e3b,stroke-width:2.5px
    class a0,a1,a2,a3,a4,a5,a6,a7,a8,a9,a10,a11 old
    class b0,b1,b2,b3,b4,b5,b6,b7,b8,b10,b11,b12,b14 new
    class b9,b13 added

    linkStyle 0,1,2,3,4,5,6,7,8,9,10,11,12 stroke:#475569,stroke-width:2px
    linkStyle 13,14 stroke:#3b82f6,stroke-width:1.5px,stroke-dasharray:4 3
```

## Example output

`examples/Demo-01234/` holds every output for a simulated Phase 3 lung cancer protocol (`Demo-01234_Protocol_CPT-v010-3-1`, a CPT v010 document). Open `Demo-01234_Protocol_CPT-v010-3-1.docx` for the v011 result.

| Title page | AI-drafted table (page 45) |
|---|---|
| ![Title page of the converted v011 document](examples/Demo-01234/preview-title-page.png) | ![Section 6 interventions table drafted by the LLM, highlighted yellow](examples/Demo-01234/preview-ai-drafted-table.png) |

Yellow highlight marks content the LLM drafted or extracted. Red text is a note for the author.

## Install

```sh
uv venv --python 3.12
uv pip install --python .venv/bin/python -r requirements.txt
```

The default LLM backend runs the local `codex` CLI, so it needs Codex installed and signed in. `--llm cli` runs the local `claude` CLI instead (Claude Code installed and signed in). For the API backend, also run `uv pip install anthropic` and set `ANTHROPIC_API_KEY`.

## Convert

```sh
cd src
../.venv/bin/python -m converter ../resources/example-protocols/v010/<name>.pdf --out-dir ../output
```

Options:

- `--llm cli|codex|api` picks the backend (default `codex`); `--model` overrides its model.
- `--skip-generate` stops after the pre-LLM document and makes no LLM calls.
- `--skip-review` skips the LLM check of sections copied from v010. That check compares each one to what ICH M11 requires and adds missing content to `<name>.docx` as yellow-highlighted paragraphs after the block they follow. Keep a suggestion by removing the highlight, or delete it; copied text is never changed. `--skip-generate` also skips it.
- `--no-fhir` skips `<name>.fhir.json`, which is otherwise written from the generated JSON next to the docx (never written with `--skip-generate`).
- `--dump-context` writes `<name>.context.json`: each section's M11 format and the source content chosen for it.
- `--validate-cesharp` checks the final docx's CeSHarP structure by importing it to USDM and running the usdm4 rules (`tools/validate_cesharp.py`, Python 3.12). The full report goes to `<name>.cesharp.txt` and a summary to `<name>.report.txt`. With `--skip-generate` it checks `<name>.pre-llm.docx`.
- `--quiet` hides the progress messages (stage names, `[review] 12/87 <section>` counts and elapsed time) that go to stderr. The report lines on stdout are unchanged.
- `--template` and `--crosswalk` override the defaults.

Per input, in `--out-dir`:

| File | What it is |
|---|---|
| `<name>.json` | Protocol JSON (`schema/protocol.schema.json`), validated before anything else is written |
| `<name>.layout.json`, `<name>.assets/` | Layout sidecar: formatting, merged-cell tables, figures. Keep them with the JSON |
| `<name>.pre-llm.docx` | v011 document before any LLM content |
| `<name>.generated.json` | Protocol JSON after LLM drafting; drafted blocks have origin `ai_generated` |
| `<name>.docx` | v011 document with LLM-drafted sections highlighted yellow |
| `<name>.fhir.json` | Unless `--no-fhir`: FHIR document Bundle (see below) |
| `<name>.report.txt` | Unmatched sections and the LLM step's result |

To render a protocol JSON to docx again, for example after editing `<name>.generated.json` by hand, without re-running extraction or the LLM:

```sh
../.venv/bin/python -m converter.render ../output/<name>.generated.json
```

It reads `<name>.layout.json` and `<name>.assets/` from the same folder, checks the JSON against the schema, and writes `<name>.docx` (or `<name>.pre-llm.docx` from `<name>.json`). `--out` picks another path and `--template` another template.

Each draft prompt carries the ICH M11 specification's user guidance for that section (`resources/research/m11_user_guidance.json`) and, for a few rationale sections, a short style excerpt from a published v011 protocol. The LLM step only drafts sections the source gives a basis for. Sections it can't support stay red `[NOT EXTRACTED]`. The report lists which sections were drafted, which had no basis, and which failed. LLM calls then read structured fields from the protocol text: the 1.1.2 Overall Design values, the section 6 interventions table, the 9.2 safety event reporting table, 12.2 country requirements (only when 12.2 is empty), 12.3 amendment history and the section 3 objectives with their estimands. Each value is highlighted and flagged for review, and answers that don't fit the schema are dropped. Where objectives are extracted, the source text they replace is removed from section 3. Dose form and route stay as the source's own words because the schema wants EDQM codes the converter can't look up. In 5.2 and 5.3, numbered criteria are renumbered as one flat list and sponsor category subheadings are dropped (the report lists them). Sections the M11 specification marks optional or conditional that are still empty after drafting are left out of `<name>.docx` and listed in the report.

Input is a PDF or a Word (.docx) file. In a .docx, tracked insertions are kept and tracked deletions are dropped. In a PDF, scanned pages stay images; there is no OCR. In Word, update the table of contents to populate page numbers.

## Web frontend

[clinical-document-converter](https://github.com/PoorviS123/clinical-document-converter) is a local Flask app that runs this converter from the browser: upload a protocol, download the outputs, preview the documents, and review AI-drafted sections and values that need human input. It calls this repo's CLI through `.venv`, so install this repo first. It looks for this repo at `../ADAPT`; set `ADAPT_DIR` if it is somewhere else. It starts in demo mode with saved outputs; set `DEMO=0` to run real conversions. See its README for setup.

## FHIR export

`src/converter/export/fhir.py` turns protocol JSON into a FHIR `document` Bundle for the HL7 Clinical Study Protocol IG 1.0.0-ballot2 (FHIR 6.0.0-ballot3, package in `resources/reference/hl7-fhir/package.tgz`). It follows the IG's mapping sheet, `resources/M11 to FHIR Mapping 02.xlsx`:

- The title page and amendment details go to a `ResearchStudy` (M11 profile) and its M11 extensions, plus `Organization`, `Practitioner` and `MedicinalProductDefinition` resources.
- All section text goes into one `Composition`, with one section per heading, coded from the IG section value set. Formatting, tables and figures come from the layout sidecar; figures are embedded as `data:` images.
- Each section with AI-drafted content gets a `Provenance` that points at the section (`targetElement`) and names the model as a `Device`.
- The protocol JSON is taken as fact; its validity is checked upstream. Every value it holds is exported, including `unsure` slots and content flagged for review. The export step itself uses no AI.
- The exception is any slot or content block with `custody.confidence` of `low`, `very_low` or `none`. Its value is left out of the export and a visible `[Needs human input: …]` marker takes its place. A required element gets `data-absent-reason: temp-unknown` instead. A `Task` (status `requested`) names what to enter and points at the section, or at the ResearchStudy for title-page and amendment values. While any Task exists, the Composition is `preliminary` and the ResearchStudy `draft`; otherwise they are `final` and `active`.
- Values the profile requires but the JSON lacks carry `data-absent-reason`, and the report lists them. That is valid for a date, a string or an identifier value. It is not valid for a required code (the original-protocol indicator, the enrollment scope of an amendment's scope impact, the section of an amendment change): the profile's binding needs a code, so the bundle fails validation until the value is entered. The report marks these lines `NOT CONFORMANT`.

Identifier systems come from `resources/fhir/identifier-systems.json`; types set to null export without a system. To export an existing JSON:

```sh
cd src
../.venv/bin/python -m converter.export.fhir ../output/<name>.generated.json
```

To validate against the IG with the HL7 validator (Java 11+, [validator_cli.jar](https://github.com/hapifhir/org.hl7.fhir.core/releases)), run it offline from terminology servers:

```sh
java -jar validator_cli.jar output/<name>.fhir.json -version 6.0.0-ballot3 -ig resources/reference/hl7-fhir/package.tgz -tx n/a
```

Reading the result (validator 7.0.6, checked 2026-11-14):

- The validator has no 6.0.0-ballot3 core. It loads `hl7.fhir.r6.core#6.0.0-snapshot1`, a later R6 build, and says so in its `Loading FHIR` line. The IG and this export target ballot3, so the validator reports errors where the two builds differ: `Task.focus` (one Reference in ballot3, a repeating element in snapshot1), the Tasks then counting as unreachable from the Composition, and the `task-code` and `device-nametype` code systems (`http://hl7.org/fhir/...` in ballot3, `terminology.hl7.org` in snapshot1). These only appear when the bundle has a Task or a Device.
- "The extension ... is not allowed to be used at this point" on the ResearchStudy extensions also appears on the IG's own examples (`package/example/ResearchStudy-*.json`). It comes from how the IG declares the extension context.
- "No code provided, and a code is required" is a real gap in the data: see `NOT CONFORMANT` above.
- `-tx n/a` means no code is checked against a terminology server, so every NCIt code gets a "could not be validated" warning.

## Known issues

Each of these changes output when fixed, so they are listed here until then.

- Word input: a table cell that holds only "—" or "[REDACTED]" comes out empty.
- Trial phase on the title page is misread for some wordings, and still marked high confidence: "Phase 1b/2" becomes Phase 2, "Phase 2b/3" becomes Phase 3, and "A Phase 2 study of drug I" becomes Phase 2/Phase 1.
- Notes from reading the title page are not written to `<name>.report.txt`.
- PDF input: a wrapped line that starts with a short abbreviation ("vs. placebo", "etc. were", "no. 5") starts a new paragraph mid-sentence.
- PDF input: control characters in the PDF text (e.g. form feed) make the conversion crash. Not yet seen in a real PDF.
- `--llm api`: one API error stops the whole LLM step instead of failing only that section. `--llm codex` can mis-read replies containing non-ASCII characters (e.g. "≥") on systems whose default encoding isn't UTF-8.
- `--llm api` caps replies at 4096 tokens, which may cut off long objectives or analyses replies. Not checked against real protocols.
- If the model returns a single string where a list is expected (country requirements, objectives, analyses), the text is split into one-character paragraphs.
- `--crosswalk` is not used when building the LLM prompts' section context; those always use `resources/research/crosswalk.tsv`.
- Renumbering (`converter/render/renumber.py`) does not count objectives or added subsections, while the docx renderer does. A section with both objectives and numbered subsections would get wrong TOC and cross-reference numbers. No current section has both.
- The negative cases in `schema/test_protocol_schema.py` only check that validation fails, not which error it fails with, so a case can pass for the wrong reason.

## Test

```sh
.venv/bin/python -m unittest discover -s tests -v
cd schema && ../.venv/bin/python test_protocol_schema.py
```
