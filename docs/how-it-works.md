# How it works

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
        prompts["Section prompts"] --> llm["LLM<br/><i>claude · codex · api</i>"]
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

## Section mapping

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

## LLM drafting

Each draft prompt carries the ICH M11 specification's user guidance for that section (`resources/research/m11_user_guidance.json`) and, for a few rationale sections, a short style excerpt from a published v011 protocol. The LLM step only drafts sections the source gives a basis for. Sections it can't support stay red `[NOT EXTRACTED]`. The report lists which sections were drafted, which had no basis, and which failed.

LLM calls then read structured fields from the protocol text: the 1.1.2 Overall Design values, the section 6 interventions table, the 9.2 safety event reporting table, 12.2 country requirements (only when 12.2 is empty), 12.3 amendment history and the section 3 objectives with their estimands. Each value is highlighted and flagged for review, and answers that don't fit the schema are dropped. Where objectives are extracted, the source text they replace is removed from section 3. Dose form and route stay as the source's own words because the schema wants EDQM codes the converter can't look up.

In 5.2 and 5.3, numbered criteria are renumbered as one flat list and sponsor category subheadings are dropped (the report lists them). Sections the M11 specification marks optional or conditional that are still empty after drafting are left out of `<name>.docx` and listed in the report.
