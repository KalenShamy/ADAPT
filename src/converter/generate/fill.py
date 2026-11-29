"""Fill `missing` sections of a protocol JSON by asking an LLM to draft them from the source text."""

import copy
import json
from collections.abc import Callable, Iterator

from converter.model import JsonObject, now_iso
from converter.generate.client import LlmClient, LlmError
from converter.generate.context import SourceIndex, section_context
from converter.generate.guidance import format_lines, section_format, style_example, text_only_without_subheadings
from converter.generate.prompts import MAX_DRAFT_WORDS, build_prompt, parse_response
from converter.progress import ProgressCallback, no_progress, report_step
from converter.protocol_fields import CONFIDENCE_LEVELS, LOW_CONFIDENCE, NO_BASIS_CONFIDENCE

type DocumentValidator = Callable[[JsonObject], list[str]]

MAX_ATTEMPTS = 2
NO_BASIS = "no_basis"  # the model found nothing in the source to infer the section from
GENERATED_STATUSES = ("populated", "not_applicable", NO_BASIS)
SCRIPT_NAME = "converter.generate.fill"


def walk_keyed_sections(sections: dict[str, JsonObject]) -> Iterator[tuple[str, JsonObject]]:
    for key, section in sections.items():
        yield key, section
        children = section.get("subsections")
        if isinstance(children, dict):
            yield from walk_keyed_sections(children)


def allowed_statuses(schema: JsonObject, key: str) -> list[str]:
    definition_name = "Section_" + key.replace(".", "_").replace("#", "__")
    definition = schema["$defs"].get(definition_name, {})
    return definition.get("properties", {}).get("status", {}).get("enum", [])


def missing_sections(
    protocol: JsonObject, schema: JsonObject | None = None, has_v10_source: frozenset[str] = frozenset()
) -> list[JsonObject]:
    """Missing sections; with a schema, only those whose status may become `populated`.

    Sections in `has_v10_source` (v011 numbers the crosswalk fills from v010) are skipped: a gap there is a
    placement miss, and drafting it would duplicate source content that exists elsewhere in the protocol.
    The exception is a section whose source had only subsections: those were placed under it, and the intro
    above them still needs drafting.
    """
    sections = protocol["sections"]
    assert isinstance(sections, dict)
    return [
        section for key, section in walk_keyed_sections(sections)
        if section.get("status") == "missing"
        and (key.split("#")[0] not in has_v10_source or populated_subsections(section))
        and not (populated_subsections(section) and key in text_only_without_subheadings())
        and (schema is None or "populated" in allowed_statuses(schema, key))
    ]


def populated_subsections(section: JsonObject) -> list[JsonObject]:
    children = [*section.get("additional_subsections", []), *(section.get("subsections") or {}).values()]
    return [child for child in children if child.get("status") == "populated"]


def count_and_names(names: list[str]) -> str:
    return f"{len(names)}: {', '.join(names) or 'none'}"


def log_llm_step(protocol: JsonObject, step: str, script_name: str, model: str, summary: str) -> None:
    log = protocol.setdefault("processing_log", [])
    assert isinstance(log, list)
    log.append({"step": step, "actor": {"kind": "llm", "name": script_name, "model": model},
                "at": now_iso(), "summary": summary})


def llm_custody(client: LlmClient, confidence: str) -> JsonObject:
    return {
        "origin": "ai_generated",
        "v10_sources": [],
        "actor": {"kind": "llm", "name": client.name, "model": client.model},
        "confidence": confidence,
        "needs_review": True,
    }


def apply_draft(section: JsonObject, draft: JsonObject, client: LlmClient) -> None:
    status = draft.get("status")
    if status not in GENERATED_STATUSES:
        raise ValueError(f"bad status {status!r}")
    confidence = draft.get("confidence", LOW_CONFIDENCE)
    if confidence not in CONFIDENCE_LEVELS:
        confidence = LOW_CONFIDENCE
    paragraphs = draft.get("paragraphs", [])
    if status == "populated" and not (isinstance(paragraphs, list) and paragraphs and all(isinstance(p, str) and p.strip() for p in paragraphs)):
        raise ValueError("populated draft has no paragraphs")
    if status == "populated" and sum(len(text.split()) for text in paragraphs) > MAX_DRAFT_WORDS:
        raise ValueError(f"draft is longer than {MAX_DRAFT_WORDS} words")
    if status == NO_BASIS:
        # left for a person to write: empty, but recorded as the model's decision so the renderer can say so
        section["status"] = "missing"
        section["custody"] = llm_custody(client, NO_BASIS_CONFIDENCE)
        section["content"] = []
        return
    custody = llm_custody(client, str(confidence))
    section["status"] = status
    section["custody"] = custody
    section["content"] = [
        {"type": "paragraph", "text": text.strip(), "style": "Normal", "custody": copy.deepcopy(custody)}
        for text in (paragraphs if status == "populated" else [])
    ]


def section_label(section: JsonObject) -> str:
    """"<number> <title>" for progress messages, or just the title for an unnumbered section."""
    title = str(section["title"])
    return f"{section['number']} {title}" if section["number"] else title


def generate_missing(
    protocol: JsonObject, client: LlmClient, validate: DocumentValidator | None = None,
    schema: JsonObject | None = None, has_v10_source: frozenset[str] = frozenset(),
    progress: ProgressCallback = no_progress,
) -> JsonObject:
    """Return a copy of `protocol` with missing sections drafted. Failures leave the section missing and are logged."""
    result = copy.deepcopy(protocol)
    index = SourceIndex.build(result)
    filled, no_basis, failed = [], [], []
    sections = missing_sections(result, schema, has_v10_source)
    for position, section in enumerate(sections, start=1):
        number, title = str(section["number"] or section["title"]), str(section["title"])
        report_step(progress, "generate", position, len(sections), section_label(section))
        guidance = format_lines(section_format(number)) or [str(line) for line in section.get("x-guidance", [])]
        context = section_context(index, number, title)
        prompt = build_prompt(number, title, guidance, context.text, style_example(number),
                              [str(child["title"]) for child in populated_subsections(section)])
        drafted = try_fill(section, prompt, client, (lambda: validate(result)) if validate else None)
        if not drafted:
            leave_for_author(section, client)
            failed.append(number)
        elif section["custody"]["confidence"] == NO_BASIS_CONFIDENCE:
            no_basis.append(number)
        else:
            filled.append(number)
    log_llm_step(result, "generate_missing_sections", SCRIPT_NAME, client.model,
                 f"drafted {len(filled)} section(s): {', '.join(filled) or 'none'}; "
                 f"no basis {count_and_names(no_basis)}; failed {count_and_names(failed)}")
    return result


def leave_for_author(section: JsonObject, client: LlmClient) -> None:
    """A section the model could not draft is marked like a no_basis one, so it reads "human authorship required"."""
    section["content"] = []
    section["custody"] = llm_custody(client, NO_BASIS_CONFIDENCE)


def try_fill(section: JsonObject, prompt: str, client: LlmClient, validate: Callable[[], list[str]] | None) -> bool:
    """True when a draft was applied; False after a call, parse or validation error (or a reply with no output) on
    every attempt."""
    for _ in range(MAX_ATTEMPTS):
        snapshot = copy.deepcopy(section)
        try:
            apply_draft(section, parse_response(client.complete(prompt)), client)
        except (LlmError, ValueError, json.JSONDecodeError):
            restore(section, snapshot)
            continue
        if validate is None or not validate():
            return True
        restore(section, snapshot)
    return False


def restore(section: JsonObject, snapshot: JsonObject) -> None:
    section.clear()
    section.update(snapshot)
