"""Every discrete ICH M11 requirement (tools/m11_requirements.py), checked against rendered fixture protocols.

Each fixture is rendered once; each spec record is a subtest named by its requirement id (M11-<record>), so a run
lists exactly which requirements the renderer breaks. Unmet requirements fail: they are the to-do list.
"""

import tempfile
import unittest
from pathlib import Path

import paths  # noqa: F401

from converter.cli import DEFAULT_TEMPLATE
from converter.render.docx import DocxRenderer
from converter.validate import load_schema, validate_document
from converter.generate.fill import walk_keyed_sections
from m11_fixtures import FixtureBuilder
from m11_placement import (
    annotated_slots, displayed_parts, linked_elements, narrative_placements, occurrences, placement_units, unique_text_fixture,
)
from m11_requirements import Checker, Document, TOC_STYLE, load_catalog
import docx

CATALOG = load_catalog()


class M11RequirementChecks:
    fixture: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.protocol = getattr(FixtureBuilder(load_schema()), cls.fixture)()
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.path = Path(cls.folder.name) / f"{cls.fixture}.docx"
        DocxRenderer(DEFAULT_TEMPLATE, {}, Path("."), "").render(cls.protocol, cls.path)
        cls.document = Document(cls.path)
        cls.results = Checker(cls.document, CATALOG).check_all()

    def test_fixture_is_valid_protocol_json(self) -> None:
        self.assertEqual(validate_document(self.protocol)[0], [])

    def test_fixture_condition_facts(self) -> None:
        if self.fixture == "all_missing":
            return
        facts = Checker(self.document, CATALOG).facts
        amended = self.fixture == "complete_amended"
        expected = {"amended": amended, "not_global": amended, "prior_amendment": amended,
                    "safety_impact_yes": amended, "data_impact_yes": False,
                    "other_primary_reason": amended, "other_secondary_reason": False,
                    "randomised": True, "blinded": True, "has_secondary": True, "has_exploratory": True}
        for name, value in expected.items():
            with self.subTest(fact=name):
                self.assertIs(getattr(facts, name), value)

    def test_every_m11_requirement(self) -> None:
        for result in self.results:
            with self.subTest(requirement=result.requirement.id):
                if result.problems:
                    self.fail("\n".join([result.requirement.describe(), *result.problems]))

    def test_section_text_placement(self) -> None:
        checker = Checker(self.document, CATALOG)
        for number, section in walk_keyed_sections(self.protocol["sections"]):
            for block in section.get("content", []):
                text = block.get("text", "")
                if block.get("part") or not text.startswith("Text of section "):
                    continue
                with self.subTest(section=number):
                    units = [unit for instance in checker.instances(number) for unit in checker.section_units(instance)]
                    self.assertEqual(sum(unit.count(text) for unit in units), 1)

    def test_annotated_slot_placement(self) -> None:
        checker = Checker(self.document, CATALOG)
        for placement in annotated_slots(self.protocol):
            with self.subTest(path="/".join(placement.path)):
                units = placement_units(checker, placement)
                for part in displayed_parts(placement.value):
                    if placement.path == ("amendment_details", "approximate_enrolled", "unit"):
                        part = "%" if part == "percent" else part
                    self.assertGreater(sum(occurrences(unit, part) for unit in units), 0,
                                       f"{part!r} missing from its M11 label or section")

    def test_narrative_part_placement(self) -> None:
        checker = Checker(self.document, CATALOG)
        for placement in narrative_placements(self.protocol):
            with self.subTest(path="/".join(placement.path)):
                units = placement_units(checker, placement)
                self.assertEqual(sum(occurrences(unit, str(placement.value)) for unit in units), 1,
                                 f"Narrative for {placement.annotation['element']} is misplaced or duplicated")

    def test_unique_text_values_appear_once_in_their_place(self) -> None:
        if self.fixture == "all_missing":
            return
        protocol, marked_paths = unique_text_fixture(self.protocol)
        self.assertEqual(validate_document(protocol)[0], [])
        path = Path(self.folder.name) / "placement.docx"
        DocxRenderer(DEFAULT_TEMPLATE, {}, Path("."), "").render(protocol, path)
        document = Document(path)
        checker = Checker(document, CATALOG)
        all_text = "\n".join(cell for block in document.blocks
                             if not TOC_STYLE.match(block.style) and not block.is_caption
                             for cell in ([block.text] if block.rows is None else
                                          [cell for row in block.rows for cell in row]))
        for placement in annotated_slots(protocol):
            if placement.path not in marked_paths:
                continue
            with self.subTest(path="/".join(placement.path)):
                value = str(placement.value)
                units = placement_units(checker, placement)
                self.assertEqual(sum(occurrences(unit, value) for unit in units), 1,
                                 f"{value} must appear once under its own label")
                expected_occurrences = 1
                if "prior_amendments" in placement.path and placement.path[-1] == "amendment_identifier":
                    record = protocol
                    for component in placement.path[:-1]:
                        record = record[int(component)] if isinstance(record, list) else record[component]
                    # M11 repeats the identifier in the overview-of-changes heading when that overview exists.
                    expected_occurrences += bool(record["changes"])
                self.assertEqual(occurrences(all_text, value), expected_occurrences,
                                 f"{value} must not appear elsewhere in the document")


class AllMissingTest(M11RequirementChecks, unittest.TestCase):
    fixture = "all_missing"


class CompleteOriginalTest(M11RequirementChecks, unittest.TestCase):
    fixture = "complete_original"


class CompleteAmendedTest(M11RequirementChecks, unittest.TestCase):
    fixture = "complete_amended"


class CatalogTests(unittest.TestCase):
    def test_one_requirement_per_spec_record(self) -> None:
        self.assertEqual(len(CATALOG.requirements), 575)

    def test_every_condition_maps_to_a_fact(self) -> None:
        unmapped = [requirement.describe() for requirement in CATALOG.requirements
                    if requirement.conformance.fact == "unmapped"]
        self.assertEqual(unmapped, [])

    def test_every_value_has_an_anchor(self) -> None:
        orphans = [requirement.describe() for requirement in CATALOG.requirements
                   if requirement.kind == "value" and requirement.anchor is None]
        self.assertEqual(orphans, [])

    def test_every_filled_fixture_slot_has_placement_coverage(self) -> None:
        def filled_paths(value, path=()):
            if isinstance(value, dict):
                if "value" in value and "status" in value:
                    return {path} if value["status"] == "filled" else set()
                return set().union(*(filled_paths(child, (*path, key)) for key, child in value.items()))
            if isinstance(value, list):
                return set().union(*(filled_paths(child, (*path, str(index))) for index, child in enumerate(value)))
            return set()

        builder = FixtureBuilder(load_schema())
        for fixture in ("complete_original", "complete_amended"):
            with self.subTest(fixture=fixture):
                protocol = getattr(builder, fixture)()
                placements = annotated_slots(protocol)
                self.assertEqual(filled_paths(protocol), {placement.path for placement in placements})
                for placement in placements:
                    self.assertTrue(linked_elements(placement), placement.path)


class BrokenDocumentTests(unittest.TestCase):
    def test_inline_value_keeps_following_unlabelled_text(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "protocol.docx"
            document = docx.Document()
            document.add_paragraph("Full Title: Trial title first line")
            document.add_paragraph("Trial title second line")
            document.add_paragraph("Trial Acronym: EXAMPLE")
            document.save(path)
            checker = Checker(Document(path), CATALOG)
            label = CATALOG.by_index[3]
            instance = checker.instances("Title Page")[0]
            hit = checker.label_hits(label, instance)[0]
            self.assertEqual(checker.units_after(hit, label), ["Trial title first line", "Trial title second line"])

    def test_table_column_and_coded_value_checks_can_fail(self) -> None:
        protocol = FixtureBuilder(load_schema()).complete_original()
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / "original.docx"
            changed = Path(folder) / "changed.docx"
            DocxRenderer(DEFAULT_TEMPLATE, {}, Path("."), "").render(protocol, original)
            cases = ((CATALOG.label("6", "Arm Name"), "remove_header"),
                     (CATALOG.by_index[99], "invalid_code"))
            for requirement, mutation in cases:
                with self.subTest(mutation=mutation):
                    self.assertEqual(Checker(Document(original), CATALOG).check(requirement), [])
                    document = docx.Document(original)
                    if mutation == "remove_header":
                        table = next(table for table in document.tables
                                     if any(cell.text == "Arm Name" for cell in table.rows[0].cells))
                        table._tbl.remove(table.rows[0]._tr)
                    else:
                        paragraphs = [*document.paragraphs,
                                      *(paragraph for table in document.tables for row in table.rows
                                        for cell in row.cells for paragraph in cell.paragraphs)]
                        paragraph = next(item for item in paragraphs if "Parallel Group" in item.text)
                        paragraph.text = paragraph.text.replace("Parallel Group", "Invalid intervention model")
                    document.save(changed)
                    self.assertTrue(Checker(Document(changed), CATALOG).check(requirement))
            document = docx.Document(original)
            table = next(table for table in document.tables
                         if any(cell.text == "Arm Name" for cell in table.rows[0].cells))
            table._tbl.getparent().remove(table._tbl)
            document.save(changed)
            self.assertEqual(Checker(Document(changed), CATALOG).check(cases[0][0]), [])

    def test_placement_checks_reject_swapped_values(self) -> None:
        protocol, _ = unique_text_fixture(FixtureBuilder(load_schema()).complete_original())
        placements = [placement for placement in annotated_slots(protocol)
                      if placement.path in {("title_page", "trial_acronym"),
                                            ("title_page", "sponsor_protocol_identifier")}]
        self.assertEqual(len(placements), 2)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "protocol.docx"
            DocxRenderer(DEFAULT_TEMPLATE, {}, Path("."), "").render(protocol, path)
            checker = Checker(Document(path), CATALOG)
            for placement in placements:
                self.assertEqual(sum(occurrences(unit, str(placement.value))
                                     for unit in placement_units(checker, placement)), 1)
            page = protocol["title_page"]
            page["trial_acronym"]["value"], page["sponsor_protocol_identifier"]["value"] = (
                page["sponsor_protocol_identifier"]["value"], page["trial_acronym"]["value"])
            DocxRenderer(DEFAULT_TEMPLATE, {}, Path("."), "").render(protocol, path)
            checker = Checker(Document(path), CATALOG)
            for placement in placements:
                self.assertEqual(sum(occurrences(unit, str(placement.value))
                                     for unit in placement_units(checker, placement)), 0)

    def test_checks_reject_document_mutations(self) -> None:
        protocol = FixtureBuilder(load_schema()).complete_original()
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / "original.docx"
            changed = Path(folder) / "changed.docx"
            DocxRenderer(DEFAULT_TEMPLATE, {}, Path("."), "").render(protocol, original)
            baseline = Checker(Document(original), CATALOG)
            heading = CATALOG.heading_by_number["5.2"]
            label = CATALOG.label("5.2", "To be eligible to participate in this trial, an individual must meet all the following criteria:")
            for mutation in ("rename_heading", "remove_heading", "alter_sentence", "reorder_heading"):
                with self.subTest(mutation=mutation):
                    requirement = label if mutation == "alter_sentence" else heading
                    self.assertEqual(baseline.check(requirement), [])
                    document = docx.Document(original)
                    text = label.texts[0] if mutation == "alter_sentence" else heading.texts[0]
                    paragraph = next(item for item in document.paragraphs if item.text == text)
                    if mutation == "remove_heading":
                        paragraph._element.getparent().remove(paragraph._element)
                    elif mutation == "reorder_heading":
                        earlier_title = CATALOG.heading_by_number["5.1"].texts[0]
                        earlier = next(item for item in document.paragraphs if item.text == earlier_title)
                        earlier._element.addprevious(paragraph._element)
                    else:
                        paragraph.text = "Deliberately incorrect text"
                    document.save(changed)
                    self.assertTrue(Checker(Document(changed), CATALOG).check(requirement))

    def test_invalid_date_is_rejected(self) -> None:
        protocol = FixtureBuilder(load_schema()).complete_original()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "protocol.docx"
            DocxRenderer(DEFAULT_TEMPLATE, {}, Path("."), "").render(protocol, path)
            requirement = CATALOG.by_index[14]
            self.assertEqual(Checker(Document(path), CATALOG).check(requirement), [])
            for invalid_date in ("not-a-date", "2025-02-30"):
                with self.subTest(date=invalid_date):
                    protocol["title_page"]["version_date"]["value"] = invalid_date
                    DocxRenderer(DEFAULT_TEMPLATE, {}, Path("."), "").render(protocol, path)
                    self.assertTrue(Checker(Document(path), CATALOG).check(requirement))


if __name__ == "__main__":
    unittest.main()
