import copy
import json
import tempfile
import unittest
from pathlib import Path

import paths  # noqa: F401

import docx
from docx.enum.text import WD_COLOR_INDEX

from converter.cli import DEFAULT_TEMPLATE
from converter.render.writer import BRACKET_COLOR
from converter.generate.review import parse_suggestions, review_copied_sections, reviewable_sections
from converter.render.docx import DocxRenderer
from converter.validate import load_schema, validate_document
from helpers import FakeClient
from minimal_instance_builder import minimal_instance  # noqa: E402

SOURCE = {"section_id": "v10:4.2.4", "found_number": "4.2.4", "found_heading": None, "match": "renumbered",
          "source_indices": [0], "portion": "all"}
COPIED_CUSTODY = {"origin": "v10_derived", "v10_sources": [SOURCE], "actor": {"kind": "script", "name": "test"},
                  "confidence": "high", "needs_review": False}
AI_CUSTODY = {**COPIED_CUSTODY, "origin": "ai_generated", "actor": {"kind": "llm", "name": "x", "model": "m"},
              "confidence": "low", "needs_review": True}


def paragraph(text, custody=COPIED_CUSTODY):
    return {"type": "paragraph", "text": text, "style": "Normal", "custody": copy.deepcopy(custody)}


def protocol_with_duration(blocks):
    protocol = minimal_instance(load_schema())
    section = protocol["sections"]["4"]["subsections"]["4.2"]["subsections"]["4.2.4"]
    section["status"] = "populated"
    section["custody"] = copy.deepcopy(COPIED_CUSTODY)
    section["content"] = blocks
    return protocol, section


ANSWER = {"status": "gaps", "suggestions": [
    {"after_block": 0, "text": "The end of trial is defined as [date].", "requirement": "End of trial definition"}]}


class ReviewTests(unittest.TestCase):
    def test_only_populated_sections_with_copied_blocks_are_reviewed(self):
        protocol, section = protocol_with_duration([paragraph("Duration is 12 weeks.")])
        self.assertIn(section, reviewable_sections(protocol))
        section["content"] = [paragraph("Drafted.", AI_CUSTODY)]
        self.assertNotIn(section, reviewable_sections(protocol))
        section["status"] = "missing"
        section["content"] = []
        self.assertNotIn(section, reviewable_sections(protocol))

    def test_parse_drops_suggestions_with_a_bad_position_or_empty_text(self):
        reply = json.dumps({"status": "gaps", "suggestions": [
            ANSWER["suggestions"][0], {**ANSWER["suggestions"][0], "after_block": 5},
            {**ANSWER["suggestions"][0], "text": " "}]})
        suggestions = parse_suggestions(reply, 1, FakeClient(None))
        self.assertEqual([item["after_block"] for item in suggestions], [0])
        self.assertTrue(suggestions[0]["custody"]["needs_review"])

    def test_suggestions_that_repeat_text_written_elsewhere_in_the_section_are_dropped(self):
        repeated = "Participants must be 18 years of age or the legal age of consent in the jurisdiction."
        reply = json.dumps({"status": "gaps", "suggestions": [
            {"after_block": 0, "text": "1. " + repeated, "requirement": "Age criterion"},
            ANSWER["suggestions"][0]]})
        kept = parse_suggestions(reply, 1, FakeClient(None), [repeated])
        self.assertEqual([item["requirement"] for item in kept], ["End of trial definition"])

    def test_text_in_subsections_and_fields_is_shown_to_the_model_and_not_re_suggested(self):
        protocol, section = protocol_with_duration([paragraph("Duration is 12 weeks.")])
        section["additional_subsections"] = [{"title": "Age", "content": [paragraph("Participants must be 18 years of age.")],
                                              "subsections": [], "custody": COPIED_CUSTODY}]
        client = FakeClient({"status": "complete", "suggestions": []})
        prompts = []
        client.complete = lambda prompt: prompts.append(prompt) or json.dumps(client.answer)
        review_copied_sections(protocol, client)
        self.assertIn("Participants must be 18 years of age.", prompts[0])
        self.assertNotIn(COPIED_CUSTODY["actor"]["name"], prompts[0].split("ALREADY WRITTEN")[1].split("SOURCE PROTOCOL")[0])

    def test_review_stores_valid_suggestions_and_leaves_copied_text_alone(self):
        protocol, section = protocol_with_duration([paragraph("Duration is 12 weeks.")])
        reviewed = review_copied_sections(protocol, FakeClient(ANSWER), lambda doc: validate_document(doc)[0])
        reviewed_section = reviewed["sections"]["4"]["subsections"]["4.2"]["subsections"]["4.2.4"]
        self.assertEqual(reviewed_section["content"], section["content"])
        self.assertEqual(reviewed_section["suggested_insertions"][0]["text"], ANSWER["suggestions"][0]["text"])
        self.assertEqual(validate_document(reviewed)[0], [])
        self.assertNotIn("suggested_insertions", section)

    def test_a_reply_that_is_not_json_is_logged_as_failed(self):
        protocol, _ = protocol_with_duration([paragraph("Duration is 12 weeks.")])
        reviewed = review_copied_sections(protocol, FakeClient("not json"))
        self.assertIn("failed 1: ", reviewed["processing_log"][-1]["summary"])


class HighlightedSuggestionTests(unittest.TestCase):
    def test_suggestion_is_a_highlighted_paragraph_after_its_block(self):
        protocol, section = protocol_with_duration([paragraph("Duration is 12 weeks."), paragraph("Second.")])
        reviewed = review_copied_sections(protocol, FakeClient(ANSWER))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.docx"
            DocxRenderer(DEFAULT_TEMPLATE, {}, Path("."), "").render(reviewed, path)
            paragraphs = docx.Document(str(path)).paragraphs
        texts = [item.text for item in paragraphs]
        position = texts.index("The end of trial is defined as [date].")
        self.assertEqual(texts[position - 1], "Duration is 12 weeks.")
        runs = paragraphs[position].runs
        self.assertTrue(all(run.font.highlight_color == WD_COLOR_INDEX.YELLOW for run in runs))
        self.assertEqual([run.text for run in runs if run.font.color.rgb is not None], ["[date]"])


class BracketColorTests(unittest.TestCase):
    def red_texts(self, blocks):
        protocol, _ = protocol_with_duration(blocks)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.docx"
            DocxRenderer(DEFAULT_TEMPLATE, {}, Path("."), "").render(protocol, path)
            runs = [run for item in docx.Document(str(path)).paragraphs for run in item.runs]
        return [run.text for run in runs if run.font.color.rgb == BRACKET_COLOR]

    def test_placeholders_in_ai_text_are_red_but_brackets_in_source_text_are_not(self):
        red = self.red_texts([paragraph("See reference [1] for details."), paragraph("Dose is [dose] mg.", AI_CUSTODY)])
        self.assertIn("[dose]", red)
        self.assertNotIn("[1]", red)


if __name__ == "__main__":
    unittest.main()
