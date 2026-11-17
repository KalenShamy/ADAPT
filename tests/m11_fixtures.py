"""Protocol JSON fixtures for the M11 requirement tests, each run through the converter steps before rendering.

- all_missing:       the skeleton with nothing found; M11-required headings, labels and fixed text must still be there.
- complete_original: an original protocol with every M11 slot filled, every section populated, and one of each
                     repeating record (objectives with estimands, analyses, criteria, interventions, safety rows).
- complete_amended:  the same protocol as a later amendment: Not Global scope, an 'Other' primary reason, a safety
                     impact, and two prior amendments.

Filled values are unique sentences, so a test can find each one in the rendered docx.
"""

import copy
import json

import paths  # noqa: F401

from converter.generate.fill import allowed_statuses, walk_keyed_sections
from converter.heading_text import drop_text_above_subsections
from converter.omit import omit_empty_optional
from converter.parts import COLLECTION_PARTS
from converter.paths import SCHEMA_DIR
from converter.place import PLACEHOLDER_TITLE, fill_placeholder_titles
from minimal_instance_builder import (
    SAMPLE_SOURCE_INDEX, MinimalInstanceBuilder, minimal_instance, v10_section_custody, v10_source,
)
from validate_protocol import section_node

CUSTODY = v10_section_custody("v10_derived", [v10_source("v10:1")])
POPULATED = "populated"
CONTAINER = "container"
SECONDARY_ANALYSIS_TITLES = {
    "statistical_analysis_method": "Statistical Analysis Method",
    "handling_of_data": "Handling of Data in Relation to Secondary Estimand(s)",
    "handling_of_missing_data": "Handling of Missing Data in Relation to Secondary Estimand(s)",
    "sensitivity_analysis": "Sensitivity Analysis",
    "supplementary_analysis": "Supplementary Analysis",
}
PRIMARY_ANALYSIS_TITLES = {
    **SECONDARY_ANALYSIS_TITLES,
    "handling_of_data": "Handling of Data in Relation to Primary Estimand(s)",
    "handling_of_missing_data": "Handling of Missing Data in Relation to Primary Estimand(s)",
}


def custody() -> dict:
    return copy.deepcopy(CUSTODY)


def filled(value) -> dict:
    return {"value": value, "status": "filled", "custody": custody()}


def paragraph(text: str) -> dict:
    return {"type": "paragraph", "text": text, "style": "Normal", "source_index": SAMPLE_SOURCE_INDEX,
            "custody": custody()}


def external(system: str, code: str, decode: str) -> dict:
    return filled({"system": system, "code": code, "decode": decode})


class FixtureBuilder:
    def __init__(self, schema: dict) -> None:
        self.schema = schema
        self.builder = MinimalInstanceBuilder(schema)

    def code(self, definition: str, decode: str) -> dict:
        """The {code, decode} pair the schema lists for `decode` in Code_<definition>."""
        for option in self.schema["$defs"][f"Code_{definition}"]["oneOf"]:
            properties = option["properties"]
            if properties["decode"]["const"] == decode:
                return {"code": properties["code"]["const"], "decode": decode}
        raise KeyError(f"{decode!r} is not in Code_{definition}")

    def coded(self, definition: str, decode: str) -> dict:
        return filled(self.code(definition, decode))

    def new(self, definition: str) -> dict:
        return self.builder.build({"$ref": f"#/$defs/{definition}"})

    # ------------------------------------------------------------------ fixtures

    def all_missing(self) -> dict:
        return finish(skeleton(self.schema), self.schema)

    def complete_original(self) -> dict:
        protocol = skeleton(self.schema)
        for number, section in walk_keyed_sections(protocol["sections"]):
            if section["title"] == PLACEHOLDER_TITLE:
                section["title"] = f"Protocol-specific details for {number.split('#')[0]}"
        populate_sections(protocol["sections"], self.schema)
        self.title_page(protocol["title_page"])
        protocol["amendment_details"]["statement"] = self.coded("AmendmentDetailsStatement",
                                                                "This protocol has not been amended.")
        self.objectives(protocol)
        section_node(protocol, "9.2.2")["content"] = [
            {**paragraph(f"{part} of adverse events is described here."), "part": part} for part in COLLECTION_PARTS]
        self.overall_design(section_node(protocol, "1.1.2")["fields"])
        self.criteria(protocol)
        self.interventions(section_node(protocol, "6")["fields"])
        self.safety_reporting(section_node(protocol, "9.2")["fields"])
        self.country_regions(section_node(protocol, "12.2")["fields"])
        prior = section_node(protocol, "12.3")["fields"]
        prior["amendment_statement"] = self.coded("AmendmentDetailsStatement", "This protocol has not been amended.")
        prior["original_protocol_approval_date"] = filled("2025-01-20")
        return finish(protocol, self.schema)

    def complete_amended(self) -> dict:
        protocol = self.complete_original()
        page = protocol["title_page"]
        page["original_protocol"] = self.coded("NoYes", "No")
        page["amendment_identifier"] = filled("Amendment 3")
        page["amendment_scope"] = self.coded("AmendmentScope", "Not Global")
        page["amendment_scope_identifiers"] = [
            {"kind": "country", "country_or_region": external("ISO 3166-1", "JP", "Japan")}]
        details = protocol["amendment_details"]
        details["statement"] = self.coded(
            "AmendmentDetailsStatement", "This protocol has been amended previously. Details of prior amendments are "
            "presented in Section 12.3 Prior Protocol Amendment(s).")
        details["approximate_enrolled"] = {"quantity": filled(40), "unit": filled("percent")}
        details["enrollment_scope"] = self.coded("AmendmentScopeEnrollmentDescription", "Globally")
        details["primary_reasons"] = [self.coded("ReasonForAmendment", "Other")]
        details["primary_reason_other"] = filled("Adds a paediatric cohort")
        details["secondary_reasons"] = [self.coded("ReasonForAmendment", "Change In Strategy")]
        details["summary"] = filled("Amendment 3 adds a paediatric cohort and a futility analysis.")
        details["substantial_impact_on_safety_or_rights"] = self.coded("NoYes", "Yes")
        details["safety_or_rights_explanation"] = filled("Children are a vulnerable population.")
        details["substantial_impact_on_data_reliability"] = self.coded("NoYes", "No")
        details["changes"] = [self.change("Adds a paediatric cohort.", "Requested by the regulator.",
                                          "5.3 Exclusion Criteria")]
        prior = section_node(protocol, "12.3")["fields"]
        prior["amendment_statement"] = self.coded(
            "AmendmentDetailsStatement", "This protocol has been amended previously. The Protocol Amendment Summary "
            "of Changes for the current amendment is located directly before the Table of Contents. Prior "
            "amendment(s) to this protocol are listed in the table below, beginning with the most recent.")
        prior["original_protocol_approval_date"] = filled("2023-01-10")
        prior["prior_amendments"] = [
            self.prior_amendment("Amendment 1", "2023-06-01", "10%",
                                 [self.change("Adds a visit at week 2.", "Earlier safety follow-up.",
                                              "1.3 Schedule of Activities")]),
            self.prior_amendment("Amendment 2", "2024-02-01", "40%", []),
        ]
        return protocol

    # ------------------------------------------------------------------ parts

    def title_page(self, page: dict) -> None:
        page["sponsor_confidentiality_statement"] = filled("This document is confidential to Example Pharma.")
        page["full_title"] = filled("A Phase 2 Randomised Double-blind Trial of Examplumab in Adults with Diabetes")
        page["trial_acronym"] = filled("EXAMPLE-2")
        page["sponsor_protocol_identifier"] = filled("EXP-2025-001")
        page["original_protocol"] = self.coded("NoYes", "Yes")
        page["version_number"] = filled("2.0")
        page["version_date"] = filled("2025-01-15")
        page["investigational_product_codes"] = [filled("EXP-123")]
        page["investigational_product_names"] = [{"kind": "nonproprietary", "name": filled("examplumab")},
                                                 {"kind": "proprietary", "name": filled("Examplo")}]
        page["trial_phase"] = self.coded("TrialPhase", "Phase 2")
        page["short_title"] = filled("Examplumab in Adults with Diabetes")
        page["sponsors"] = [
            {"role": "sponsor", "name": filled("Example Pharma Ltd"), "legal_address": filled("1 Example Street, London")},
            {"role": "co_sponsor", "name": filled("Co-Example GmbH"), "legal_address": filled("2 Beispielweg, Berlin")},
            {"role": "local_sponsor", "name": filled("Example KK"), "legal_address": filled("3 Rei-dori, Tokyo")},
        ]
        page["device_manufacturers"] = [{"name": filled("Device Works Inc"), "legal_address": filled("4 Device Road, Boston")}]
        page["regulatory_identifiers"] = [
            {"type": "eu_ct_number", "label": "EU CT Number", "id": filled("2025-500001-11-00")},
            {"type": "nct_number", "label": "NCT Number", "id": filled("NCT01234567")},
            {"type": "who_utn_number", "label": "WHO/UTN Number", "id": filled("U1111-1234-5678")},
        ]
        page["sponsor_approval"] = filled({"date": "2025-01-20"})
        page["sponsor_signatories"] = [{"name": filled("Dr Ada Example"), "title": filled("Medical Director"),
                                        "date": filled("2025-01-20"),
                                        "signature": {"kind": "text", "value": filled("Signed electronically")}}]
        page["medical_expert_contact"] = filled("Dr Grace Example, +44 20 0000 0000")

    def objectives(self, protocol: dict) -> None:
        primary = section_node(protocol, "3.1")["objectives"][0]
        self.fill_objective(primary, "To compare HbA1c change from baseline with placebo.")
        secondary = self.new("Objective_Secondary")
        secondary.update(id="secondary-1", number="3.2.1", title="Secondary Objective 1")
        secondary["estimands"] = [{**self.new("Estimand_Secondary"), "id": "secondary-1-estimand-1"}]
        self.fill_objective(secondary, "To compare fasting glucose with placebo.")
        exploratory = self.new("Objective_Exploratory")
        exploratory.update(id="exploratory-1", number="3.3.1", title="Exploratory Objective 1")
        exploratory["estimands"] = [{**self.new("Estimand_Exploratory"), "id": "exploratory-1-estimand-1"}]
        self.fill_objective(exploratory, "To explore biomarkers of response.")
        for number, objective in (("3.2", secondary), ("3.3", exploratory)):
            section = section_node(protocol, number)
            section["status"] = CONTAINER
            section["objectives"] = [objective]
        rows = section_node(protocol, "1.1.1")["fields"]["summary_rows"]
        rows.extend([
            {"objective_id": "primary-1", "objective": filled("To compare HbA1c change from baseline with placebo."),
             "estimand_summary": filled("Difference in mean HbA1c change at week 12.")},
            {"objective_id": "secondary-1", "objective": filled("To compare fasting glucose with placebo."),
             "estimand_summary": filled("Difference in mean fasting glucose at week 12.")},
        ])
        self.analyses(protocol)

    def fill_objective(self, objective: dict, statement: str) -> None:
        objective["statement"] = filled(statement)
        estimand = objective["estimands"][0]
        kind = objective["title"].split()[0]
        estimand["population"] = filled(f"{kind} estimand population: adults with type 2 diabetes.")
        estimand["treatment"] = filled(f"{kind} estimand treatment: examplumab 10 mg daily.")
        estimand["endpoint"] = filled(f"{kind} estimand endpoint: change at week 12.")
        estimand["population_level_summary"] = filled(f"{kind} estimand summary: difference in means.")
        estimand["intercurrent_events"] = [{"description": filled(f"{kind} intercurrent event: rescue medication."),
                                            "strategy": filled(f"{kind} strategy: treatment policy.")}]

    def analyses(self, protocol: dict) -> None:
        primary = section_node(protocol, "10.4")["objective_analyses"][0]
        populate_analysis(primary, PRIMARY_ANALYSIS_TITLES)
        secondary = self.new("ObjectiveAnalysis_10_5")
        secondary.update(objective_id="secondary-1", number="10.5.1", title="Secondary Objective 1")
        for position, key in enumerate(SECONDARY_ANALYSIS_TITLES, 1):
            secondary["subsections"][key]["number"] = f"10.5.1.{position}"
        populate_analysis(secondary, SECONDARY_ANALYSIS_TITLES)
        section = section_node(protocol, "10.5")
        section["status"] = CONTAINER
        section["objective_analyses"] = [secondary]

    def overall_design(self, fields: dict) -> None:
        fields["intervention_codes"] = [filled("EXP-123")]
        fields["intervention_nonproprietary_names"] = [filled("examplumab")]
        fields["intervention_model"] = self.coded("InterventionModel", "Parallel Group")
        fields["population_type"] = self.coded("PopulationType", "With Disease")
        fields["population_diagnosis_or_condition"] = [external("MedDRA", "10067585", "Type 2 diabetes mellitus")]
        fields["control_type"] = self.coded("ControlType", "Placebo")
        fields["control_description"] = filled("Matching placebo tablets")
        age = fields["population_age"]
        age["minimum"] = filled(18)
        age["minimum_unit"] = self.coded("UnitOfMeasure", "Years")
        age["maximum"] = filled(75)
        age["maximum_unit"] = self.coded("UnitOfMeasure", "Years")
        fields["intervention_assignment_method"] = self.coded("TrialInterventionAssignmentMethod", "Randomisation")
        fields["randomisation_type"] = filled("Stratified block randomisation")
        fields["stratification"] = self.coded("NoYes", "Yes")
        fields["site_distribution"] = self.coded("TrialSiteDistribution", "Multicentre")
        fields["site_geographic_scope"] = self.coded("TrialSiteGeographicScope", "Multiple Countries")
        fields["master_protocol"] = self.coded("NoYes", "No")
        fields["drug_device_combination_product"] = self.coded("NoYes", "No")
        fields["adaptive_trial_design"] = self.coded("NoYes", "No")
        fields["number_of_arms"] = filled(2)
        fields["trial_blind_schema"] = self.coded("TrialBlindingSchema", "Double Blind")
        fields["blinded_roles"] = [self.coded("TrialBlindingRole", "Participant"),
                                   self.coded("TrialBlindingRole", "Investigator")]
        fields["participant_number_qualifier"] = filled("Target")
        fields["number_of_participants"] = filled(120)
        fields["participant_number_basis"] = filled("randomly assigned to trial intervention")
        fields["intervention_duration"] = filled({"quantity": 12, "unit": self.code("UnitOfMeasure", "Weeks")})
        fields["participation_duration"] = filled({"quantity": 16, "unit": self.code("UnitOfMeasure", "Weeks")})
        fields["additional_duration_description"] = filled("Follow-up lasts four weeks after the last dose.")
        fields["independent_committees"] = [self.coded("IndependentCommitteeName",
                                                       "Independent Data Monitoring Committee")]
        fields["other_committees"] = filled("Trial Steering Committee")

    def criteria(self, protocol: dict) -> None:
        for number, text in (("5.2", "Aged 18 to 75 years at screening."), ("5.3", "Type 1 diabetes.")):
            section = section_node(protocol, number)
            section["status"] = POPULATED
            section["content"] = []
            section["fields"]["criteria"] = [{"number": 1, "text": filled(text)}]

    def interventions(self, fields: dict) -> None:
        fields["interventions"] = [{
            "arm_name": filled("Examplumab 10 mg"), "arm_type": self.coded("TrialArmType", "Experimental Arm"),
            "intervention_name": filled("examplumab"), "intervention_type": self.coded("InterventionType", "Drug"),
            "dose_form": external("EDQM", "10221000", "Film-coated tablet"), "dosage_strengths": filled("10 mg"),
            "dosage_levels": filled("10 mg once daily"), "route": external("EDQM", "20053000", "Oral use"),
            "regimen": filled("Once daily for 12 weeks"),
            "use": self.coded("InterventionUse", "Experimental Intervention"),
            "imp_or_nimp": self.coded("InvestigationalMedicinalProductIndicator", "IMP"),
            "sourcing": [self.coded("InvestigationalInterventionSourcing", "Centrally Sourced")],
        }]

    def safety_reporting(self, fields: dict) -> None:
        record = self.builder.build(self.schema["$defs"]["Fields_9_2"]["properties"]["safety_event_reporting"]["items"])
        record.update(
            event_type=self.coded("TrialRelatedSafetyEventType", "Serious Adverse Event"),
            situational_scope=filled("All participants"), reportable_period_start=filled("Signing of informed consent"),
            reportable_period_end=filled("30 days after the last dose"), timing_for_reporting=filled("Within 24 hours"),
            reporting_method=filled("Electronic data capture"), backup_reporting_method=filled("Paper SAE form"))
        fields["safety_event_reporting"] = [record]

    def country_regions(self, fields: dict) -> None:
        fields["country_regions"] = [{
            "identifier": external("ISO 3166-1", "JP", "Japan"),
            "requirements": [paragraph("Japan requires a local safety report within 15 days.")],
            "clarifications": [paragraph("In Japan the local sponsor holds the trial master file.")],
            "custody": custody(),
        }]

    def change(self, description: str, rationale: str, section: str) -> dict:
        return {"description": filled(description), "rationale": filled(rationale),
                "section": self.coded("ProtocolSectionNameAndNumber", section)}

    def prior_amendment(self, identifier: str, date: str, enrollment: str, changes: list[dict]) -> dict:
        return {"amendment_identifier": filled(identifier), "sponsor_approval_date": filled(date),
                "approximate_enrollment": filled(enrollment),
                "enrollment_scope": self.coded("AmendmentScopeEnrollmentDescription", "Globally"), "changes": changes}


def skeleton(schema: dict) -> dict:
    protocol = minimal_instance(schema)
    fill_placeholder_titles(protocol["sections"])
    return protocol


def finish(protocol: dict, schema: dict) -> dict:
    """The converter steps that run between drafting and rendering."""
    drop_text_above_subsections(protocol)
    omit_empty_optional(protocol, schema)
    return protocol


def populate_sections(sections: dict, schema: dict) -> None:
    """Give every M11 section the schema lets hold text one paragraph of its own."""
    annotated = json.loads((SCHEMA_DIR / "protocol.schema.annotated.json").read_text())
    for key, section in walk_keyed_sections(sections):
        if POPULATED in allowed_statuses(schema, key) and section["title"] != PLACEHOLDER_TITLE:
            section["status"] = POPULATED
            definition = "Section_" + key.replace(".", "_").replace("#", "__")
            parts = [] if "fields" in section else annotated["$defs"][definition].get("x-parts", [])
            section["content"] = [
                {**paragraph(f"Text of section {key}: {part['element']} fixture value."), "part": part["element"]}
                for part in parts
            ] or [paragraph(f"Text of section {key} {section['title']}.")]
            section["custody"] = custody()


def populate_analysis(analysis: dict, titles: dict[str, str]) -> None:
    analysis["status"] = POPULATED
    analysis["content"] = [paragraph(f"Analyses for {analysis['title']}.")]
    analysis["custody"] = custody()
    for key, subsection in analysis["subsections"].items():
        subsection["title"] = titles[key]
        subsection["status"] = POPULATED
        subsection["content"] = [paragraph(f"{titles[key]} for {analysis['title']}.")]
        subsection["custody"] = custody()
