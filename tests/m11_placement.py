"""Read fixture slots with their M11 annotations, independently of the renderer."""

import json
import re
import copy
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from converter.validate import load_schema  # noqa: F401 (adds schema/ to the import path)
from converter.generate.fill import walk_keyed_sections
from minimal_instance_builder import MinimalInstanceBuilder
from m11_requirements import Checker, normalized_section

ROOT = Path(__file__).resolve().parents[1]
ANNOTATED_SCHEMA = ROOT / "schema" / "protocol.schema.annotated.json"
ELEMENTS_PATH = ROOT / "resources" / "research" / "schema-inputs" / "m11_elements.json"


@cache
def source_elements() -> list[dict]:
    return json.loads(ELEMENTS_PATH.read_text())


@dataclass(frozen=True)
class SlotPlacement:
    path: tuple[str, ...]
    scope: str
    annotation: dict
    value: object
    text_slot: bool = False


def annotated_slots(protocol: dict) -> list[SlotPlacement]:
    schema = json.loads(ANNOTATED_SCHEMA.read_text())
    builder = MinimalInstanceBuilder(schema)
    placements = []

    def walk(value, node, path, scope, inherited=None):
        node, definition = builder.resolve(node)
        annotation = node.get("x-m11") or inherited
        source_id = shared_slot_element(protocol, path)
        if source_id is not None:
            annotation = {"spec_element_id": source_id}
        if path == ("title_page",):
            scope = "Title Page"
        elif path == ("amendment_details",):
            scope = "Amendment Details"
        if isinstance(value, dict):
            scope = str(value.get("number", scope)) if "content" in value or "estimands" in value else scope
            if "value" in value and "status" in value:
                if value["status"] == "filled" and annotation and ("ncit_code" in annotation or "spec_element_id" in annotation):
                    placements.append(SlotPlacement(path, scope, annotation, value["value"],
                                                    bool(definition and definition.startswith("TextSlot"))))
                return
            for key, child in value.items():
                if key in node.get("properties", {}):
                    walk(child, node["properties"][key], (*path, key), scope)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, node.get("items", {}), (*path, str(index)), scope, annotation)

    walk(protocol, schema, (), "")
    return placements


def unique_text_fixture(protocol: dict) -> tuple[dict, set[tuple[str, ...]]]:
    marked = copy.deepcopy(protocol)
    paths = set()
    for index, placement in enumerate(annotated_slots(marked)):
        if not placement.text_slot or not isinstance(placement.value, str):
            continue
        slot = marked
        for component in placement.path:
            slot = slot[int(component)] if isinstance(slot, list) else slot[component]
        slot["value"] = f"M11S{index:04d}"
        paths.add(placement.path)
    return marked, paths


def narrative_placements(protocol: dict) -> list[SlotPlacement]:
    definitions = json.loads(ANNOTATED_SCHEMA.read_text())["$defs"]
    placements = []
    for key, section in walk_keyed_sections(protocol["sections"]):
        name = "Section_" + key.replace(".", "_").replace("#", "__")
        parts = {part["element"]: part for part in definitions.get(name, {}).get("x-parts", [])}
        for index, block in enumerate(section.get("content", [])):
            part = parts.get(block.get("part"))
            if part and block.get("text"):
                placements.append(SlotPlacement((key, "content", str(index)), key, part, block["text"]))
    return placements


def placement_units(checker: Checker, placement: SlotPlacement) -> list[str]:
    elements = linked_elements(placement)
    if not elements:
        raise ValueError(f"No spec element for {placement.path}: {placement.annotation}")
    requirements = [checker.catalog.by_index[element["id"] + 1] for element in elements]
    scoped = [requirement for requirement in requirements if scope_matches(requirement.scope, placement.scope)]
    units = []
    for requirement in scoped or requirements:
        anchor = checker.catalog.by_index[requirement.anchor] if requirement.anchor is not None else requirement
        for instance in checker.instances(requirement.scope):
            if "X" in requirement.scope and instance.heading and instance.heading.number != placement.scope:
                continue
            if anchor.kind == "heading":
                units.extend(checker.section_units(instance))
            else:
                for hit in checker.label_hits(anchor, instance):
                    if requirement.kind == "label":
                        block = checker.document.blocks[hit.block]
                        units.append(block.rows[hit.row][hit.column] if block.rows else block.text)
                    else:
                        units.extend(checker.units_after(hit, anchor))
    return units


def shared_slot_element(protocol: dict, path: tuple[str, ...]) -> int | None:
    if len(path) >= 3 and path[0] == "title_page":
        collection = path[1]
        if collection == "sponsors" and len(path) == 4:
            sponsor = protocol["title_page"][collection][int(path[2])]
            name_id = {"sponsor": 29, "co_sponsor": 32, "local_sponsor": 35}[sponsor["role"]]
            return name_id + (path[-1] == "legal_address")
        if collection == "investigational_product_names" and path[-1] == "name":
            item = protocol["title_page"][collection][int(path[2])]
            return 22 if item["kind"] == "nonproprietary" else 23
        if collection == "regulatory_identifiers" and path[-1] == "id":
            item = protocol["title_page"][collection][int(path[2])]
            return {"eu_ct_number": 41, "fda_ind_number": 42, "ide_number": 43, "jrct_number": 44,
                    "nct_number": 45, "nmpa_ind_number": 46, "who_utn_number": 47, "other": 48}[item["type"]]
        if collection == "amendment_scope_identifiers":
            return 18
        if collection == "sponsor_signatories":
            return 52
    if path == ("amendment_details", "approximate_enrolled", "unit"):
        return 60
    if "summary_rows" in path and path[-1] in {"objective", "estimand_summary"}:
        return 91
    if path[-1:] == ("control_description",):
        return 106
    return None


def linked_elements(placement: SlotPlacement) -> list[dict]:
    elements = source_elements()
    if "spec_element_id" in placement.annotation:
        return [element for element in elements if element["id"] == placement.annotation["spec_element_id"]]
    code = placement.annotation["ncit_code"]
    name = placement.annotation["element"]
    if code == "C218677":
        return [element for element in elements if element["id"] == 30]
    candidates = [element for element in elements if element["ncit_code"] == code]
    named = [element for element in candidates if element["ich_preferred_term"] == name]
    candidates = named or candidates
    scoped = [element for element in candidates if scope_matches(normalized_section(element["m11_section"]), placement.scope)]
    return scoped or candidates


def scope_matches(pattern: str, scope: str) -> bool:
    return bool(re.fullmatch(re.escape(pattern).replace("X", r"\d+"), scope))


def occurrences(text: str, value: str) -> int:
    return len(re.findall(r"(?<!\w)" + re.escape(value) + r"(?!\w)", text, re.IGNORECASE))


def displayed_parts(value: object) -> list[str]:
    if isinstance(value, dict):
        if "decode" in value:
            return [value["decode"]]
        if "date" in value:
            return [value["date"]]
        if "text" in value:
            return [value["text"]]
        if "quantity" in value and "unit" in value:
            return [str(value["quantity"]), *displayed_parts(value["unit"])]
        raise ValueError(f"No display rule for slot value: {value!r}")
    if isinstance(value, (str, int, float)):
        return [str(value)]
    raise ValueError(f"No display rule for slot value: {value!r}")
