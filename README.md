# Automated Document Assembly for Protocol Transformation (ADAPT)

ADAPT converts a clinical trial protocol written in the TransCelerate CPT v010 template (PDF or Word) into the newer CPT v011 template, which follows ICH M11. Content that has a home in v011 is moved there without AI. Sections v011 requires but v010 has no source for are drafted by an LLM from the protocol's own text and highlighted for review.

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
    pdf["CPT v010 protocol<br/><i>PDF or Word .docx</i>"] --> ext["Extract and map<br/>to v011 sections<br/><i>no AI</i>"]
    ext --> llm["Draft sections<br/>v010 has no source for<br/><i>LLM</i>"]
    llm --> docx["CPT v011 .docx<br/><i>AI text highlighted</i>"]
    llm --> fhir["FHIR Bundle"]

    classDef input fill:#eff6ff,stroke:#3b82f6,color:#1e3a8a,stroke-width:1.5px
    classDef ai fill:#fef3c7,stroke:#d97706,color:#78350f,stroke-width:1.5px
    classDef out fill:#ecfdf5,stroke:#10b981,color:#064e3b,stroke-width:1.5px

    class pdf,ext input
    class llm ai
    class docx,fhir out

    linkStyle 0,1,2,3 stroke:#475569,stroke-width:2px
```

## Example

`examples/Demo-01234/` holds every output for a simulated Phase 3 lung cancer protocol. Open `Demo-01234_Protocol_CPT-v010-3-1.docx` for the v011 result.

| Title page | AI-drafted table (page 45) |
|---|---|
| ![Title page of the converted v011 document](examples/Demo-01234/preview-title-page.png) | ![Section 6 interventions table drafted by the LLM, highlighted yellow](examples/Demo-01234/preview-ai-drafted-table.png) |

Yellow highlight marks content the LLM drafted or extracted. Red text is a note for the author.

## Install

```sh
uv venv --python 3.12
uv pip install --python .venv/bin/python -r requirements.txt
```

The default LLM backend runs the local `claude` CLI, so it needs Claude Code installed and signed in. `--llm codex` runs the local `codex` CLI instead (Codex installed and signed in). For the API backend, also run `uv pip install anthropic` and set `ANTHROPIC_API_KEY`.

## Convert

```sh
cd src
../.venv/bin/python -m converter <protocol>.pdf --out-dir ../output
```

The v011 document is written to `output/<protocol>.docx`, with a report of how each section was placed and what the LLM drafted in `output/<protocol>.report.txt`.

## Check a document against ICH M11

`tools/m11_requirements.py` checks a v011 .docx against every discrete requirement in the ICH M11 Technical Specification, 575 in all. It reads them from the specification itself (`resources/reference/ich-m11/`) and checks:

- each numbered heading's title and number, and that it is listed in the table of contents
- fixed labels: title-page rows, table headings and fixed sentences
- values: present when required, absent when their condition doesn't hold (for example, amendment fields on an original protocol), and in the coded values or format the specification gives

It works on any .docx that uses the CPT v011 template's styles, not only ADAPT's output.

```sh
.venv/bin/python tools/m11_requirements.py <protocol>.docx
```

It prints each failed requirement with the reason, and exits 1 if any failed.

## Web frontend

[clinical-document-converter](https://github.com/PoorviS123/clinical-document-converter) is a local Flask app that runs this converter from the browser: upload a protocol, download the outputs, and review AI-drafted sections. It expects this repo at `../ADAPT` (or set `ADAPT_DIR`). See its README for setup.

## More

- [How it works](docs/how-it-works.md): the full pipeline, the v010 to v011 section mapping, and what the LLM drafts
- [Usage](docs/usage.md): all options, output files, and re-rendering edited JSON
- [FHIR export](docs/fhir.md): the HL7 FHIR Bundle and how to validate it
- [Next steps](docs/next-steps.md): what's left to reach full M11 conformance, and known issues

## Test

```sh
.venv/bin/python -m unittest discover -s tests -v
cd schema && ../.venv/bin/python test_protocol_schema.py
```
