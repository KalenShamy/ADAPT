import json
import re
import unittest
from collections import Counter
from pathlib import Path

import paths  # noqa: F401
from extract_m11_template import spec_records, template_sections, universal_text_by_section
from m11_requirements import load_catalog

ROOT = Path(__file__).resolve().parents[1]

REFERENCE = ROOT / "resources" / "reference" / "ich-m11"
TEMPLATE_HTML = REFERENCE / "m11_final_template_5.20.26.html"
SPEC_HTML = REFERENCE / "ICH_Step4_M11_Final_TechnicalSpecification_2025_1119.html"
GENERATED = ROOT / "resources" / "research" / "m11_template_sections.json"
ELEMENTS = ROOT / "resources" / "research" / "schema-inputs" / "m11_elements.json"
ANNOTATED_SCHEMA = ROOT / "schema" / "protocol.schema.annotated.json"
ANALYSIS_PARTS = ("statistical_analysis_method", "handling_of_data", "handling_of_missing_data",
                  "sensitivity_analysis", "supplementary_analysis")
# These elements share schema structures or are generated from them instead of having their own slot.
DERIVED_ELEMENTS = {
    23: ("TitlePage/properties/investigational_product_names", "kind selects the proprietary name"),
    30: ("TitlePage/properties/sponsors/items/properties/legal_address", "the schema corrects the PDF's duplicated sponsor-name code"),
    32: ("TitlePage/properties/sponsors", "role selects the co-sponsor name"),
    33: ("TitlePage/properties/sponsors", "role selects the co-sponsor address"),
    35: ("TitlePage/properties/sponsors", "role selects the local sponsor name"),
    36: ("TitlePage/properties/sponsors", "role selects the local sponsor address"),
    **{element_id: ("TitlePage/properties/regulatory_identifiers", "type selects the identifier")
       for element_id in range(41, 49)},
    87: ("Section_1", "the renderer generates the table of contents from section headings"),
    106: ("Fields_1_1_2/properties/control_nonproprietary_names", "control-name alternatives share a line"),
    109: ("Fields_1_1_2/properties/control_description_not_applicable", "explicit not-applicable control description"),
    193: ("Estimand_Secondary", "the renderer builds the estimand table from its fields"),
    211: ("Estimand_Exploratory", "the renderer builds the estimand table from its fields"),
    264: ("Fields_5_2/properties/criteria", "criterion numbers belong to list items"),
    268: ("Fields_5_3/properties/criteria", "criterion numbers belong to list items"),
    545: ("Section_12_2/properties/status", "not-applicable status supplies the statement"),
    558: ("Fields_12_3/properties/overview_location", "the renderer wraps the overview location in fixed text"),
    570: ("Section_12/properties/additional_subsections", "additional appendices are repeatable subsections"),
    **{element_id: (f"ObjectiveAnalysis_{section}/properties/subsections/properties/{part}",
                    "analysis text belongs to a repeating objective's subsection")
       for section, element_ids in (("10_4", (468, 470, 472, 474, 476)),
                                   ("10_5", (480, 482, 484, 486, 488)))
       for element_id, part in zip(element_ids, ANALYSIS_PARTS)},
}
# the D/V/H markers of data elements; the spec's own key table and heading records have other values
DATA_RECORD = re.compile(r"D|V|D, V|V or D|Universal text and V, D")
REPEATING_SECTION_NOTE = re.compile(r"\s+where X.*")
NCIT_CODE = re.compile(r"C\d{5,6}")


def items_of(sections, number, kind):
    return [item for item in sections[number]["items"] if item["kind"] == kind]


class TemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = spec_records(SPEC_HTML.read_text())
        sections = template_sections(TEMPLATE_HTML.read_text(), universal_text_by_section(cls.records))
        cls.sections = {number: section.as_json() for number, section in sections.items()}

    def test_generated_file_is_current(self):
        self.assertEqual(json.loads(GENERATED.read_text()), self.sections)

    def test_heading_only_sections(self):
        for number in ("2", "7", "7.1", "9"):
            self.assertTrue(self.sections[number]["heading_only"], number)
        self.assertFalse(self.sections["6"]["heading_only"])

    def test_interventions_table_sits_under_6_and_points_to_6_1_and_6_9(self):
        table, = items_of(self.sections, "6", "table")
        self.assertEqual(table["header"][:3], ["Arm Name", "Arm Type", "Intervention Name"])
        self.assertEqual(table["header"][-1], "Sourcing")
        self.assertLessEqual({"6.1", "6.9"}, set(self.sections["6"]["cross_refs"]))
        self.assertEqual(items_of(self.sections, "6.1", "table"), [])

    def test_collection_procedures_labels_in_order(self):
        labels = [item["text"] for item in items_of(self.sections, "9.2.2", "label")]
        self.assertEqual(labels, ["Identification", "Severity", "Causality", "Recording", "Follow-up"])

    def test_prior_amendments_statements_and_tables(self):
        statements = [item["text"] for item in items_of(self.sections, "12.3", "optional_text")]
        self.assertIn("{This protocol has not been amended}.", statements)
        self.assertIn("{This is the first protocol amendment}.", statements)
        self.assertEqual(len(items_of(self.sections, "12.3", "table")), 2)

    def test_overall_design_fields_in_template_order(self):
        grid_labels = [label for table in items_of(self.sections, "1.1.2", "table") for label in table["labels"]]
        self.assertEqual(grid_labels[:4], ["Intervention:", "Population Type:", "Intervention Model:",
                                           "Population Diagnosis or Condition:"])
        self.assertIn("Stratification:", grid_labels)
        labels = [item["text"] for item in items_of(self.sections, "1.1.2", "label")]
        self.assertEqual(labels[:2], ["Number of Arms:", "Trial Blind Schema:"])
        self.assertEqual(labels[-1], "Committees")

    def test_fixed_text_comes_from_the_spec_universal_text(self):
        fixed = [item["text"] for item in items_of(self.sections, "5.2", "fixed")]
        self.assertEqual(fixed, ["To be eligible to participate in this trial, an individual must meet all the "
                                 "following criteria:"])

    def test_repeating_sections_use_x(self):
        self.assertIn("3.1.X", self.sections)
        self.assertIn("10.4.X.2", self.sections)
        self.assertIn("12.X", self.sections)
        self.assertNotIn("3.1.1", self.sections)

    def test_no_page_numbers_toc_lines_or_broken_lines(self):
        texts = [str(item.get("text", "")) for section in self.sections.values() for item in section["items"]]
        self.assertFalse([text for text in texts if re.fullmatch(r"\d+", text)])
        self.assertFalse([text for text in texts if "....." in text])
        broken = [text for text in texts if text[:1].islower() and not text.startswith(("o ", "or"))]
        self.assertEqual(broken, [])


class SpecElementsTests(unittest.TestCase):
    """m11_elements.json was parsed from the spec PDF; it must agree with the spec HTML the formats are read from."""

    @classmethod
    def setUpClass(cls):
        records = spec_records(SPEC_HTML.read_text())
        cls.data = [record for record in records if DATA_RECORD.fullmatch(record.get("dvh", ""))]
        cls.elements = json.loads(ELEMENTS.read_text())

    def section(self, text):
        return REPEATING_SECTION_NOTE.sub("", text.split(";")[0].strip()).lower()

    def test_same_number_of_data_elements(self):
        # the PDF marks two data elements as headings; m11_elements.json flags them as anomalies
        expected = [element for element in self.elements if not element["pdf_dvh_anomaly"]]
        self.assertEqual(len(self.data), len(expected))

    def test_same_sections(self):
        self.assertEqual({self.section(record.get("section", "")) for record in self.data},
                         {self.section(element["m11_section"]) for element in self.elements})

    def test_same_codes(self):
        html_codes = {code for record in self.data for code in NCIT_CODE.findall(record.get("definition", ""))}
        element_codes = {code for element in self.elements if not element["pdf_dvh_anomaly"]
                         for code in element["ncit_codes"]}
        self.assertEqual(element_codes - html_codes, set())


class CatalogCompletenessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog()
        cls.schema = json.loads(ANNOTATED_SCHEMA.read_text())

    def test_record_kind_counts(self):
        self.assertEqual(Counter(record.kind for record in self.catalog.requirements),
                         {"heading": 159, "label": 122, "value": 294})

    def test_every_heading_has_template_guidance(self):
        sections = json.loads(GENERATED.read_text())
        self.assertEqual(set(self.catalog.heading_by_number) - set(sections), set())

    def test_conformance_is_recognised(self):
        for record in self.catalog.requirements:
            with self.subTest(requirement=record.id):
                self.assertIn(record.conformance.level, {"Required", "Optional", "Conditional", "Unspecified"})
                self.assertNotEqual(record.conformance.fact, "unmapped")

    def test_coded_values_have_choices(self):
        coded = [record for record in self.catalog.requirements if record.value_form == "decode"]
        self.assertTrue(coded)
        for record in coded:
            with self.subTest(requirement=record.id):
                self.assertTrue(record.allowed)

    def test_every_heading_has_a_schema_structure(self):
        definitions = self.schema["$defs"]
        repeating = {"3.1.X": "Objective_Primary", "3.2.X": "Objective_Secondary",
                     "3.3.X": "Objective_Exploratory", "10.4.X": "ObjectiveAnalysis_10_4",
                     "10.5.X": "ObjectiveAnalysis_10_5", "12.X": "AdditionalSubsection"}
        for heading in self.catalog.headings:
            with self.subTest(section=heading.number):
                if heading.number.startswith(("10.4.X.", "10.5.X.")):
                    parent, _, index = heading.number.rpartition(".")
                    properties = definitions[repeating[parent]]["properties"]["subsections"]["properties"]
                    self.assertIn(ANALYSIS_PARTS[int(index) - 1], properties)
                else:
                    self.assertIn(repeating.get(heading.number, "Section_" + heading.number.replace(".", "_")), definitions)

    def test_every_element_has_a_schema_link_or_derived_structure(self):
        linked_elements = set()

        def collect(node):
            if isinstance(node, dict):
                annotation = node.get("x-m11")
                if isinstance(annotation, dict) and "ncit_code" in annotation:
                    linked_elements.add((annotation["element"], annotation["ncit_code"]))
                linked_elements.update((part["element"], part["ncit_code"])
                                       for part in node.get("x-parts", []) if part.get("ncit_code"))
                for value in node.values():
                    collect(value)
            elif isinstance(node, list):
                for value in node:
                    collect(value)

        collect(self.schema)
        elements = json.loads(ELEMENTS.read_text())
        for element in elements:
            if element["pdf_dvh_anomaly"]:
                continue
            with self.subTest(element=element["id"], term=element["element_name"]):
                if element["id"] in DERIVED_ELEMENTS:
                    path, reason = DERIVED_ELEMENTS[element["id"]]
                    self.assertTrue(reason)
                    node = self.schema["$defs"]
                    for component in path.split("/"):
                        self.assertIn(component, node)
                        node = node[component]
                else:
                    self.assertIsNotNone(element["ncit_code"])
                    self.assertIn((element["ich_preferred_term"], element["ncit_code"]), linked_elements)


if __name__ == "__main__":
    unittest.main()
