import copy
import unittest

import paths  # noqa: F401

from converter.generate.context import SourceIndex
from converter.generate.fill import missing_sections
from converter.generate.guidance import text_only_without_subheadings
from test_m11_render import Rendered
from converter.protocol_fields import MISSING_TEXT
from converter.heading_text import drop_text_above_subsections
from converter.validate import load_schema, validate_document
from minimal_instance_builder import minimal_instance  # noqa: E402

CUSTODY = {"origin": "v10_derived", "v10_sources": [], "actor": {"kind": "script", "name": "test"},
           "confidence": "high", "needs_review": False}


SOURCE = {"section_id": "v10:4.2", "found_number": "4.2", "found_heading": None, "match": "exact",
          "source_indices": [0], "portion": "all"}
CUSTODY["v10_sources"] = [SOURCE]
AI_CUSTODY = {"origin": "ai_generated", "v10_sources": [], "actor": {"kind": "llm", "name": "x", "model": "m"},
              "confidence": "low", "needs_review": True}


def text_block(text, custody=CUSTODY):
    return {"type": "paragraph", "text": text, "style": "Normal", "custody": copy.deepcopy(custody)}


class DropTextAboveSubsectionsTests(unittest.TestCase):
    schema = load_schema()

    def protocol(self, subsection_status):
        protocol = minimal_instance(self.schema)
        rationale = protocol["sections"]["4"]["subsections"]["4.2"]
        rationale["status"] = "populated"
        rationale["custody"] = copy.deepcopy(CUSTODY)
        rationale["content"] = [text_block("Overall rationale.")]
        for child in rationale["subsections"].values():
            child["status"] = subsection_status
        return protocol, rationale

    def test_the_sections_come_from_the_m11_conformance_conditions(self):
        self.assertEqual(text_only_without_subheadings(), {"4.2", "5.5", "11.2"})

    def test_own_text_goes_when_a_subsection_is_populated(self):
        protocol, rationale = self.protocol("missing")
        child = rationale["subsections"]["4.2.1"]
        child["status"] = "populated"
        child["custody"] = copy.deepcopy(AI_CUSTODY)
        child["content"] = [text_block("Why this design.", AI_CUSTODY)]
        self.assertIn("4.2", drop_text_above_subsections(protocol))
        self.assertEqual(rationale["content"], [])
        self.assertEqual(validate_document(protocol)[0], [])

    def test_own_text_stays_when_no_subsection_is_populated(self):
        protocol, rationale = self.protocol("missing")
        self.assertNotIn("4.2", drop_text_above_subsections(protocol))
        self.assertEqual(len(rationale["content"]), 1)

    def test_no_intro_is_drafted_for_such_a_section(self):
        protocol, rationale = self.protocol("missing")
        rationale["status"] = "missing"
        rationale["content"] = []
        child = rationale["subsections"]["4.2.1"]
        child["status"] = "populated"
        child["custody"] = copy.deepcopy(AI_CUSTODY)
        child["content"] = [text_block("Why this design.", AI_CUSTODY)]
        numbers = [section["number"] for section in missing_sections(protocol, self.schema, frozenset({"4.2"}))]
        self.assertNotIn("4.2", numbers)

    def test_a_section_m11_leaves_without_text_gets_no_placeholder(self):
        protocol, rationale = self.protocol("missing")
        rationale["status"] = "missing"
        rationale["content"] = []
        child = rationale["subsections"]["4.2.1"]
        child["status"] = "populated"
        child["custody"] = copy.deepcopy(AI_CUSTODY)
        child["content"] = [text_block("Why this design.", AI_CUSTODY)]
        with_subheading = Rendered(protocol).texts.count(MISSING_TEXT)
        child["status"] = "missing"
        child["content"] = []
        # the empty subheading and now 4.2 itself both show the placeholder
        self.assertEqual(Rendered(protocol).texts.count(MISSING_TEXT), with_subheading + 2)


if __name__ == "__main__":
    unittest.main()
