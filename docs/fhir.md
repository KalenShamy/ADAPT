# FHIR export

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

## Validate

To validate against the IG with the HL7 validator (Java 11+, [validator_cli.jar](https://github.com/hapifhir/org.hl7.fhir.core/releases)), run it offline from terminology servers:

```sh
java -jar validator_cli.jar output/<name>.fhir.json -version 6.0.0-ballot3 -ig resources/reference/hl7-fhir/package.tgz -tx n/a
```

Reading the result (validator 7.0.6, checked 2026-11-14):

- The validator has no 6.0.0-ballot3 core. It loads `hl7.fhir.r6.core#6.0.0-snapshot1`, a later R6 build, and says so in its `Loading FHIR` line. The IG and this export target ballot3, so the validator reports errors where the two builds differ: `Task.focus` (one Reference in ballot3, a repeating element in snapshot1), the Tasks then counting as unreachable from the Composition, and the `task-code` and `device-nametype` code systems (`http://hl7.org/fhir/...` in ballot3, `terminology.hl7.org` in snapshot1). These only appear when the bundle has a Task or a Device.
- "The extension ... is not allowed to be used at this point" on the ResearchStudy extensions also appears on the IG's own examples (`package/example/ResearchStudy-*.json`). It comes from how the IG declares the extension context.
- "No code provided, and a code is required" is a real gap in the data: see `NOT CONFORMANT` above.
- `-tx n/a` means no code is checked against a terminology server, so every NCIt code gets a "could not be validated" warning.
