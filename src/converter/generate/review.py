"""Ask an LLM whether v10-copied sections lack content the M11 format requires; keep its proposals as suggestions."""

import copy
import json
from collections.abc import Callable

import re

from converter.model import JsonObject
from converter.generate.client import LlmClient, LlmError
from converter.generate.context import SourceIndex, block_lines, section_context
from converter.generate.fill import (
    MAX_ATTEMPTS, count_and_names, llm_custody, log_llm_step, section_label, walk_keyed_sections,
)
from converter.generate.guidance import format_lines, section_format
from converter.generate.prompts import MAX_DRAFT_WORDS, build_review_prompt, parse_response
from converter.progress import ProgressCallback, no_progress, report_step
from converter.protocol_fields import AI_ORIGINS, LEAD_INS, LOW_CONFIDENCE
from converter.render.docx import CLOSING_TEXT, LABEL_PARAGRAPHS, OVERALL_DESIGN_INTRO

SCRIPT_NAME = "converter.generate.review"
DUPLICATE_PHRASE_WORDS = 6
DUPLICATE_SHARE = 0.5  # a suggestion with at least this share of phrases already written is a repeat


def reviewable_sections(protocol: JsonObject) -> list[JsonObject]:
    """Populated sections holding at least one block that did not come from an LLM."""
    sections = protocol["sections"]
    assert isinstance(sections, dict)
    return [
        section for _, section in walk_keyed_sections(sections)
        if section.get("status") == "populated"
        and any(block["custody"]["origin"] not in AI_ORIGINS for block in section.get("content", []))
    ]


def block_text(block: JsonObject) -> str:
    return " ".join(block_lines([block]))


def strings_in(node: object) -> list[str]:
    """Every text value under `node`, skipping custody records."""
    if isinstance(node, str):
        return [node]
    if isinstance(node, list):
        return [text for item in node for text in strings_in(item)]
    if isinstance(node, dict):
        return [text for key, value in node.items() if key not in ("custody", "v10_sources") for text in strings_in(value)]
    return []


def written_elsewhere(section: JsonObject) -> list[str]:
    """Text the docx holds for this section besides its own content blocks: subsections, fields, fixed M11 text."""
    number = str(section.get("number") or "")
    fixed = [LEAD_INS.get(number, ""), CLOSING_TEXT.get(number, ""), *LABEL_PARAGRAPHS.get(number, [])]
    if number == "1.1.2":
        fixed.append(OVERALL_DESIGN_INTRO)
    parts = [section.get("fields"), section.get("objectives"), section.get("additional_subsections")]
    parts.extend((section.get("subsections") or {}).values())
    return [text for text in [*fixed, *strings_in(parts)] if text.strip()]


def phrases(text: str) -> list[str]:
    found = re.findall(r"[a-z0-9]+", text.lower())
    return [" ".join(found[start:start + DUPLICATE_PHRASE_WORDS])
            for start in range(max(1, len(found) - DUPLICATE_PHRASE_WORDS + 1))]


def is_repeat(text: str, existing: set[str]) -> bool:
    suggested = phrases(text)
    return sum(phrase in existing for phrase in suggested) / len(suggested) >= DUPLICATE_SHARE


def parse_suggestions(reply: str, block_count: int, client: LlmClient, existing_text: list[str] = ()) -> list[JsonObject]:
    answer = parse_response(reply)
    existing = {phrase for text in existing_text for phrase in phrases(text)}
    suggestions = answer.get("suggestions", [])
    if answer.get("status") not in ("complete", "gaps") or not isinstance(suggestions, list):
        raise ValueError("bad review response")
    valid = []
    for suggestion in suggestions:
        text, requirement = suggestion.get("text"), suggestion.get("requirement")
        position = suggestion.get("after_block")
        if not (isinstance(text, str) and text.strip() and isinstance(requirement, str) and requirement.strip()):
            continue
        if not (isinstance(position, int) and 0 <= position < block_count):
            continue
        if len(text.split()) > MAX_DRAFT_WORDS or is_repeat(text, existing):
            continue
        valid.append({
            "after_block": position, "text": text.strip(), "requirement": requirement.strip(),
            "custody": llm_custody(client, LOW_CONFIDENCE),
        })
    return valid


def review_copied_sections(
    protocol: JsonObject, client: LlmClient, validate: Callable[[JsonObject], list[str]] | None = None,
    progress: ProgressCallback = no_progress,
) -> JsonObject:
    """Return a copy of `protocol` whose reviewed sections carry `suggested_insertions`. Failures are logged and skipped."""
    result = copy.deepcopy(protocol)
    index = SourceIndex.build(result)
    suggested, failed = [], []
    sections = reviewable_sections(result)
    for position, section in enumerate(sections, start=1):
        number, title = str(section["number"] or section["title"]), str(section["title"])
        report_step(progress, "review", position, len(sections), section_label(section))
        blocks = section["content"]
        elsewhere = written_elsewhere(section)
        own_text = [block_text(block) for block in blocks]
        prompt = build_review_prompt(
            number, title, format_lines(section_format(number)), own_text, elsewhere,
            section_context(index, number, title).text,
        )
        suggestions = ask_for_suggestions(prompt, len(blocks), client, [*own_text, *elsewhere])
        if suggestions is None:
            failed.append(number)
            continue
        if suggestions:
            section["suggested_insertions"] = suggestions
            if validate and validate(result):
                del section["suggested_insertions"]
                failed.append(number)
                continue
            suggested.append(number)
    log_llm_step(result, "review_copied_sections", SCRIPT_NAME, client.model,
                 f"suggested insertions in {count_and_names(suggested)}; failed {count_and_names(failed)}")
    return result


def ask_for_suggestions(prompt: str, block_count: int, client: LlmClient, existing_text: list[str]) -> list[JsonObject] | None:
    for _ in range(MAX_ATTEMPTS):
        try:
            return parse_suggestions(client.complete(prompt), block_count, client, existing_text)
        except (LlmError, ValueError, json.JSONDecodeError):
            continue
    return None
