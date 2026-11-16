"""Remove text M11 does not allow above a section's subheadings, once the subheadings are written."""

from converter.generate.fill import populated_subsections, walk_keyed_sections
from converter.generate.guidance import section_format, text_only_without_subheadings
from converter.model import JsonObject, now_iso

SCRIPT_ACTOR: JsonObject = {"kind": "script", "name": "converter.heading_text", "version": "1"}


def blank_by_spec(section: JsonObject) -> bool:
    """True when M11 puts no text in this section: it is heading-only, or its subheadings replace its own text."""
    number = str(section.get("number") or "")
    return section_format(number).heading_only or (
        number in text_only_without_subheadings() and bool(populated_subsections(section)))


def drop_text_above_subsections(protocol: JsonObject) -> list[str]:
    """Empty the content of sections whose text M11 forbids; return their numbers.

    Two kinds: heading-only sections (M11 "No text is intended here"), and sections whose own text applies only
    "if not using the optional subheadings" (4.2, 5.5, 11.2) once any subsection is populated. Subsections were
    drafted from that text first, so the section's own text is not repeated above them.
    """
    sections = protocol["sections"]
    assert isinstance(sections, dict)
    dropped = []
    for key, section in walk_keyed_sections(sections):
        number = key.split("#")[0]
        if not section.get("content"):
            continue
        if blank_by_spec(section):
            section["content"] = []
            section.pop("suggested_insertions", None)  # they point into the removed blocks
            dropped.append(number)
    log = protocol.setdefault("processing_log", [])
    assert isinstance(log, list)
    log.append({
        "step": "drop_text_above_subsections", "actor": dict(SCRIPT_ACTOR), "at": now_iso(),
        "summary": f"removed own text of {len(dropped)} section(s): {', '.join(dropped) or 'none'}",
    })
    return dropped
