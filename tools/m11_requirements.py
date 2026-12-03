"""Every discrete requirement of the ICH M11 Technical Specification, and a check of a protocol .docx against each.

The requirements are the specification's own records (one "Term (Variable)" entry each, read from the spec HTML in
resources/reference/ich-m11/ by tools/extract_m11_template.py), in document order:

- heading:  a numbered section heading. It must carry the template title and the number its position gives it,
            and be listed in the table of contents.
- label:    fixed text that is not a numbered heading: a title-page or Amendment Details row label, a 1.1.2 label,
            a 9.2.2 part, a table column or row heading, or a fixed sentence such as the 5.2 lead-in.
- value:    the data or value written for a heading or label. It must be there when the record is required, be
            absent when its condition does not hold, and take one of the record's coded values or its format.

Conformance ("Required", "Optional", "Conditional: <condition>") decides presence. Each condition maps to a fact
read from the document itself (Original Protocol: No, a blind trial, a secondary objective present, ...), so the
same check runs on any rendered protocol. Conditions the document can't settle ("when Vital Signs are required")
leave presence open and only the form of what is there is checked.

Usage: python tools/m11_requirements.py <file.docx>
"""

import re
import sys
from dataclasses import dataclass
from datetime import date
from functools import cached_property
from pathlib import Path

import docx
from docx.oxml.ns import qn
from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))
sys.path.insert(0, str(TOOLS_DIR.parent / "src"))

from extract_m11_template import spec_records  # noqa: E402
from converter.model import STYLE_NAMES, advance  # noqa: E402

SPEC_HTML = TOOLS_DIR.parent / "resources" / "reference" / "ich-m11" / "ICH_Step4_M11_Final_TechnicalSpecification_2025_1119.html"
STYLES = STYLE_NAMES["v011"]
TOC_STYLE = re.compile(r"^toc (\d+)$")
TOC_DEPTH = 4  # the template's TOC field lists heading levels 1-4

HEADING = "heading"
LABEL = "label"
VALUE = "value"

TITLE_PAGE = "Title Page"
AMENDMENT_DETAILS = "Amendment Details"
TABLE_OF_CONTENTS = "Table of Contents"
FRONT_SCOPES = {"title page": TITLE_PAGE, "amendment details": AMENDMENT_DETAILS, "table of contents": TABLE_OF_CONTENTS}

REQUIRED = "Required"
OPTIONAL = "Optional"
CONDITIONAL = "Conditional"
UNSPECIFIED = "Unspecified"  # one record (11.9 Trial Monitor Expectations) has an empty Conformance field

CONTENT = "content"  # the author decides; the document can't say whether the condition holds
UNMAPPED = "unmapped"

HEADING_TERM = re.compile(r"^\{?\s*(\d+(?:\.(?:\d+|X))*)\s*\{?\s*(.+?)\s*\}?$")
SECTION_FIELD = re.compile(r"^(\d+(?:[. ](?:\d+|X))*)")
PLACEHOLDER_SPAN = re.compile(r"<[^<>]*>|\[[^\[\]]*\]")
WHOLE_PLACEHOLDER = re.compile(r"^\s*(?:\[[^\]]*\]|<[^>]*>)\s*$")
CODE_MARKER = re.compile(r"\((C\d+)\)")
CODE_LIST_HEADER = re.compile(r"(?:C\d+:\s*)?ICH OID [\d.]+")
LEADING_SEPARATOR = re.compile(r"^(?:[\s;,•.]|OR\b|Or\b|Blank;|include the below as applicable\.)+")
COLLECTION_FOR_EACH = re.compile(r"collection for each (primary|secondary) objective", re.IGNORECASE)
OBJECTIVE_SECTIONS = {"primary": "3.1", "secondary": "3.2"}
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
UTN = re.compile(r"\bU\d{4}-\d{4}-\d{4}\b")
INTEGER = re.compile(r"\b\d+\b")
NUMBER = re.compile(r"\b\d+(?:\.\d)?\b")
ITEM_SEPARATOR = re.compile(r"\n|;\s*")
OTHER_DECODE = "Other"
IMAGE_UNIT = "(image)"

# Conformance text -> the fact that decides it, first match wins. Ordered so the specific conditions
# ("an amendment and ... safety ... is Yes") come before the general ones ("an amendment").
CONDITION_FACTS = (
    (r"substantial impact on the safety", "safety_impact_yes"),
    (r"reliability and robustness", "data_impact_yes"),
    (r"previous amendment|not original protocol or first amendment", "prior_amendment"),
    (r"amendment scope is not global", "not_global"),
    (r"there is an amendment|if amendment\b|original protocol ?= ?no|protocol original ?= ?no"
     r"|protocol is original ?= ?no|the protocol is ?= ?no", "amended"),
    (r"randomis", "randomised"),
    (r"blind trial", "blinded"),
    (r"level 3 subheadings are not used|not using the optional subheadings", "no_subheadings"),
    (r"overall rationale for trial design> is not used", "parent_text_unused"),
    (r"sensitivity analysis|supplementary analysis", CONTENT),
    (r"if the table (?:is )?used|if table (?:is )?used|^if used", "table_used"),
    (r"collection for each secondary objective|secondary estimand|secondary objective", "has_secondary"),
    (r"exploratory objective|exploratory endpoint", "has_exploratory"),
    (r"population|treatment|intercurrent|estimand characteristics or details|are required|are defined"
     r"|is required|pregnancy data|medical device|baseline|nonproprietary name|\binn\b|planned duration"
     r"|alternate description"
     r"|alternative location|table|country/region|sponsor investigational product code|blank|if used"
     r"|sponsor chooses", CONTENT),
)
COMPILED_CONDITIONS = tuple((re.compile(pattern, re.IGNORECASE), fact) for pattern, fact in CONDITION_FACTS)


@dataclass(frozen=True)
class Override:
    """A correction to one spec record, with the term it must belong to so a change in the parser shows up."""

    term: str
    reason: str
    kind: str | None = None
    anchor: int | None = None
    level: str | None = None
    fact: str | None = None
    pattern: str | None = None
    allowed: tuple[str, ...] | None = None


AS_APPLICABLE = "12.3 includes the prior-amendment table only 'as applicable' (record 551), i.e. after a prior amendment"
OVERRIDES: dict[int, Override] = {
    66: Override("Other", "the 'Other' choice of the primary reason, written in its line",
                 kind=VALUE, anchor=64, level=CONDITIONAL, fact="other_primary_reason", allowed=(OTHER_DECODE,)),
    67: Override("<Other description>", "described after 'Other' in the primary reason line",
                 anchor=64, fact="other_primary_reason", pattern=r".*\bOther\b\s*:?\s*\S.*"),
    70: Override("Other", "the 'Other' choice of the secondary reason, written in its line",
                 kind=VALUE, anchor=68, level=CONDITIONAL, fact="other_secondary_reason", allowed=(OTHER_DECODE,)),
    71: Override("<Other description>", "described after 'Other' in the secondary reason line",
                 anchor=68, fact="other_secondary_reason", pattern=r".*\bOther\b\s*:?\s*\S.*"),
    121: Override("{<Other Intervention Assignment Method}", "the 'Other' assignment method's description",
                  fact="other_assignment_method"),
    141: Override("<Number of Participants>", "records 140-142 make up one M11 sentence",
                  pattern=r"A (?:Target|Maximum) of \d+ participants will be "
                          r"(?:randomly assigned to trial intervention|enrolled)\.?"),
    # The 3.x.X intercurrent-event rows: a header row (Other Intercurrent Event | Strategy) with the values below it
    189: Override("{<Description of Intercurrent Event>}", "value under the column heading", anchor=187),
    190: Override("{<Intercurrent Event Strategy>}", "value under the column heading", anchor=188),
    207: Override("{Description of Intercurrent Event}", "the spec marks this value as a heading", kind=VALUE, anchor=205),
    208: Override("{<Intercurrent Event Strategy>}", "value under the column heading", anchor=206),
    225: Override("{Description of Intercurrent Event}", "value under the column heading", anchor=223),
    226: Override("{<Intercurrent Event Strategy>}", "value under the column heading", anchor=224),
    # Section 6 lists the 12 column headings, then the 12 values in the same order
    **{value: Override(term, "value under its column heading", anchor=value - 12) for value, term in (
        (303, "<Arm Name>"), (304, "<Arm Type>"), (305, "<Intervention Name>"), (306, "<Intervention Type>"),
        (307, "<Pharmaceutical Dose Form>"), (308, "<Dosage Strength(s)>"), (309, "<Dosage Level(s)>"),
        (310, "<Route of Administration>"), (311, "<Regimen/Treatment Period/Vaccination Regimen>"),
        (312, "<Use>"), (313, "<IMP or NIMP>"), (314, "<Sourcing>"))},
    552: Override("Document", AS_APPLICABLE, level=CONDITIONAL, fact="prior_amendment"),
    553: Override("Sponsor Approval Date", AS_APPLICABLE, level=CONDITIONAL, fact="prior_amendment"),
    554: Override("Approximate Enrollment when Sponsor Approved Amendment", AS_APPLICABLE, fact="prior_amendment"),
    555: Override("<Amendment Identifier>", AS_APPLICABLE, anchor=552, level=CONDITIONAL, fact="prior_amendment"),
    556: Override("<Sponsor Approval Date>", AS_APPLICABLE, anchor=553, level=CONDITIONAL, fact="prior_amendment"),
    557: Override("Approximately <#/%> enrolled", AS_APPLICABLE, anchor=554, fact="prior_amendment"),
    558: Override("<Amendment Scope Enrollment Description>", AS_APPLICABLE, anchor=554, level=OPTIONAL,
                 fact="prior_amendment"),
    559: Override("{The Overview of Changes from each prior protocol amendment is {provided below} or <specify "
                  "alternative location>.}", "a sentence of 12.3 itself", anchor=550,
                 pattern=r"The Overview of Changes from each prior protocol amendment is .+"),
    561: Override("{Overview of Changes in Amendment <Amendment Identifier> (<Sponsor Approval Date>)}",
                  "lists the changes of each prior amendment, so it needs one", fact="prior_amendment"),
    560: Override("<specify alternative location>", "part of the record 559 sentence", anchor=550, kind=VALUE,
                  level=OPTIONAL, fact=CONTENT),
    562: Override("<Amendment Identifier>", "written inside the record 561 heading", anchor=561),
    563: Override("<Sponsor Approval Date>", "written inside the record 561 heading", anchor=561),
}
EMBEDDED_VALUES = {562, 563}


@dataclass(frozen=True)
class Conformance:
    level: str
    fact: str | None
    text: str

    @property
    def per_objective(self) -> str:
        """'3.1' or '3.2' when M11 repeats this heading once per primary or secondary objective."""
        match = COLLECTION_FOR_EACH.search(self.text)
        return OBJECTIVE_SECTIONS[match.group(1).lower()] if match else ""


@dataclass(frozen=True)
class Requirement:
    index: int
    kind: str
    scope: str
    term: str
    conformance: Conformance
    cardinality: str
    texts: tuple[str, ...] = ()
    """Accepted spellings of a heading title or label; <...> and [...] stand for text the author fills in."""
    number: str = ""
    anchor: int | None = None
    allowed: tuple[str, ...] = ()
    value_form: str = ""
    pattern: str = ""
    embedded: bool = False

    @property
    def id(self) -> str:
        return f"M11-{self.index:03d}"

    @property
    def depth(self) -> int:
        return self.number.count(".") + 1

    @property
    def one_only(self) -> bool:
        return self.cardinality.lower().startswith("one to one")

    def describe(self) -> str:
        where = f"{self.number} " if self.number else ""
        return f"{self.id} [{self.scope}] {where}{self.term!r} ({self.conformance.text or 'no conformance given'})"


# ---------------------------------------------------------------------------------------------------- catalog

def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace(" ", " ")).strip()


def strip_braces(text: str) -> str:
    text = clean(text)
    while text.startswith("{") and text.endswith("}"):
        text = text[1:-1].strip()
    return text.lstrip("{").rstrip("}").strip()


def normalized_section(text: str) -> str:
    lowered = clean(text).lower()
    for name, scope in FRONT_SCOPES.items():
        if lowered.startswith(name):
            return scope
    match = SECTION_FIELD.match(clean(text))
    return match.group(1).replace(" ", ".") if match else clean(text)


def is_numbered(scope: str) -> bool:
    return bool(scope) and scope[0].isdigit()


def conformance_of(text: str, override: Override | None) -> Conformance:
    text = clean(text)
    lowered = text.lower()
    if lowered.startswith("required"):
        level = REQUIRED
    elif lowered.startswith("optional"):
        level = OPTIONAL
    elif lowered.startswith("conditional"):
        level = CONDITIONAL
    else:
        level = UNSPECIFIED
    fact = None
    condition = re.sub(r"^(required|optional|conditional)\s*[:;]?\s*", "", text, flags=re.IGNORECASE)
    if level == CONDITIONAL and not condition:
        fact = CONTENT
    elif condition and level != REQUIRED:
        fact = next((fact for pattern, fact in COMPILED_CONDITIONS if pattern.search(condition)), UNMAPPED)
    if override is not None:
        level = override.level or level
        fact = override.fact or fact
    return Conformance(level, fact, text)


def accepted_texts(term: str, value: str) -> tuple[str, ...]:
    """The term (the spec's verbatim template text), plus the Value field where it differs only in case or a colon."""
    texts = [term]
    value = strip_braces(value)
    if value and value != term and value.lower().rstrip(":") == term.lower().rstrip(":"):
        texts.append(value)
    return tuple(texts)


def coded_values(value: str) -> tuple[tuple[str, ...], str]:
    """(decodes, form) from a record's Value field: 'Code List C217046: ICH OID ... Yes (C49488), No (C49487)'."""
    if "Code List" not in value:
        return (), ""
    if "C217272" in value:
        return (), "section_name"  # its values are M11 section numbers and names
    body = CODE_LIST_HEADER.sub(" ", value.split("Code List", 1)[1])
    body = re.sub(r"^\s*C\d+:?", " ", body)
    pieces = CODE_MARKER.split(body)[0::2][:-1]
    decodes = tuple(clean(LEADING_SEPARATOR.sub("", piece).replace("- ", "-")) for piece in pieces)
    if "C217274" in value:
        return decodes, "statement"
    before = value.split("Code List", 1)[0]
    return decodes, "integer_unit" if "Integer" in before else "decode"


def value_form_of(value: str) -> str:
    lowered = clean(value).lower()
    if "uxxxx-xxxx-xxxx" in lowered:
        return "utn"
    if lowered.startswith("integer for number or one decimal"):
        return "number"
    if lowered.startswith("integer"):
        return "integer"
    if lowered in ("date", "date format"):
        return "date"
    return ""


def build_catalog(records: list[dict[str, str]]) -> "Catalog":
    requirements: list[Requirement] = []
    current = ""
    last_anchor: dict[str, int] = {}
    for index, record in enumerate(records):
        if index == 0 or record.get("dvh") not in ("H", "D", "V", "D, V", "V or D", "Universal text and V, D"):
            continue  # record 0 is the spec's key to its own fields
        override = OVERRIDES.get(index)
        if override is not None and strip_braces(record.get("term", "")) != strip_braces(override.term):
            raise ValueError(f"override for record {index} expects {override.term!r}, the spec has {record.get('term')!r}")
        term = strip_braces(record.get("term", ""))
        section = normalized_section(record.get("section", ""))
        heading = HEADING_TERM.match(term) if record["dvh"] == "H" else None
        kind = override.kind if override and override.kind else HEADING if heading else LABEL if record["dvh"] == "H" else VALUE
        if kind == HEADING:
            number = section if "X" in section else heading.group(1)
            scope = number
        elif is_numbered(current) and (section in FRONT_SCOPES.values() or current == section
                                      or current.startswith(section + ".")):
            scope = current  # a record whose section field names the front matter or the parent: spec typos
        else:
            scope = section
        current = scope
        conformance = conformance_of(record.get("conformance", ""), override)
        if kind == LABEL and conformance.fact == "table_used":
            # the table is optional; once it is used, every column heading M11 lists for it is required
            conformance = Conformance(CONDITIONAL, conformance.fact, conformance.text)
        common = dict(index=index, scope=scope, term=term, conformance=conformance,
                      cardinality=clean(record.get("cardinality", "")))
        if kind == HEADING:
            title = strip_braces(heading.group(2))
            requirements.append(Requirement(kind=HEADING, number=number, texts=(title,), **common))
            last_anchor[scope] = index
        elif kind == LABEL:
            requirements.append(Requirement(kind=LABEL, texts=accepted_texts(term, record.get("value", "")), **common))
            last_anchor[scope] = index
        else:
            allowed, form = coded_values(record.get("value", ""))
            if override and override.allowed is not None:
                allowed, form = override.allowed, "decode"
            anchor = override.anchor if override and override.anchor is not None else last_anchor.get(scope)
            requirements.append(Requirement(
                kind=VALUE, anchor=anchor, allowed=allowed, value_form=form or value_form_of(record.get("value", "")),
                pattern=override.pattern if override and override.pattern else "", embedded=index in EMBEDDED_VALUES,
                **common))
    return Catalog(requirements)


@dataclass
class Catalog:
    requirements: list[Requirement]

    @cached_property
    def by_index(self) -> dict[int, Requirement]:
        return {requirement.index: requirement for requirement in self.requirements}

    @cached_property
    def headings(self) -> list[Requirement]:
        return [requirement for requirement in self.requirements if requirement.kind == HEADING]

    @cached_property
    def heading_by_number(self) -> dict[str, Requirement]:
        return {requirement.number: requirement for requirement in self.headings}

    def children(self, number: str) -> list[Requirement]:
        depth = number.count(".") + 2 if number else 1
        prefix = number + "." if number else ""
        return [heading for heading in self.headings if heading.depth == depth and heading.number.startswith(prefix)]

    def labels(self, scope: str) -> list[Requirement]:
        return [requirement for requirement in self.requirements if requirement.kind == LABEL and requirement.scope == scope]

    def values_of(self, anchor: int) -> list[Requirement]:
        return [requirement for requirement in self.requirements
                if requirement.kind == VALUE and requirement.anchor == anchor]

    def label(self, scope: str, text: str) -> Requirement:
        return next(label for label in self.labels(scope) if text in label.texts)

    def previous_of_kind(self, requirement: Requirement) -> list[Requirement]:
        """Earlier requirements this one must follow in the document: headings, or labels of the same scope."""
        if requirement.kind == HEADING:
            earlier = [heading for heading in self.headings if heading.index < requirement.index]
        else:
            earlier = [label for label in self.labels(requirement.scope) if label.index < requirement.index]
        return earlier[::-1]


def load_catalog(spec_html: Path = SPEC_HTML) -> Catalog:
    return build_catalog(spec_records(spec_html.read_text(encoding="utf-8")))


def text_pattern(text: str, instance: str = "") -> re.Pattern[str]:
    """A full-match pattern for spec text; <#> is the repeating section's number, other placeholders any text."""
    parts = []
    position = 0
    for match in PLACEHOLDER_SPAN.finditer(text):
        parts.append(re.escape(text[position:match.start()]))
        inner = match.group()[1:-1].strip()
        if inner == "#":
            parts.append(re.escape(instance) if instance else r"\d+")
        elif "/" in inner and all(len(choice) <= 2 for choice in inner.split("/")):
            parts.append("(?:" + "|".join(map(re.escape, inner.split("/"))) + ")")
        else:
            parts.append(r"[^\[\]]*[^\s\[\]][^\[\]]*")
        position = match.end()
    parts.append(re.escape(text[position:]))
    return re.compile("".join(parts))


def is_placeholder_only(text: str) -> bool:
    return bool(WHOLE_PLACEHOLDER.fullmatch(text))


# ---------------------------------------------------------------------------------------------------- document

@dataclass
class Block:
    position: int
    style: str = ""
    text: str = ""
    rows: list[list[str]] | None = None
    has_image: bool = False
    level: int = 0  # heading level, 0 for other blocks
    number: str = ""  # the number Word shows for a heading

    @property
    def is_label(self) -> bool:
        return self.style in (STYLES["field_label"], STYLES["page_title"])

    @property
    def is_caption(self) -> bool:
        return self.style == STYLES["caption"]


@dataclass(frozen=True)
class Hit:
    """Where a label was found: a whole paragraph, a line start (inline), or a table cell."""

    block: int
    kind: str  # "paragraph", "inline", "cell"
    row: int = 0
    column: int = 0
    line: int = 0
    rest: str = ""

    @property
    def position(self) -> tuple[int, int, int, int]:
        return self.block, self.row, self.column, self.line


def shown_text(paragraph: DocxParagraph) -> str:
    """The paragraph's text as Word shows it: the v011 level-1 heading and TOC styles set all caps."""
    style = paragraph.style
    while style is not None and style.font.all_caps is None:
        style = style.base_style
    caps = style is not None and style.font.all_caps
    return paragraph.text.upper() if caps else paragraph.text


class Document:
    def __init__(self, path: Path) -> None:
        document = docx.Document(str(path))
        self.blocks: list[Block] = []
        counters: list[int] = []
        for element in document.element.body.iterchildren():
            position = len(self.blocks)
            if element.tag == qn("w:p"):
                paragraph = DocxParagraph(element, document)
                style = paragraph.style.name if paragraph.style is not None else ""
                block = Block(position, style, clean_lines(shown_text(paragraph)),
                              has_image=bool(element.findall(".//" + qn("w:drawing"))))
                if style in STYLES["headings"]:
                    block.level = STYLES["headings"].index(style) + 1
                    block.number = advance(counters, block.level)
                self.blocks.append(block)
            elif element.tag == qn("w:tbl"):
                table = DocxTable(element, document)
                rows = [[clean_lines(cell.text) for cell in row.cells] for row in table.rows]
                self.blocks.append(Block(position, "table", rows=rows))

    @cached_property
    def headings(self) -> list[Block]:
        return [block for block in self.blocks if block.level]

    @cached_property
    def toc_lines(self) -> set[str]:
        return {clean(block.text.replace("\t", " ")) for block in self.blocks if TOC_STYLE.match(block.style)}

    @cached_property
    def body_start(self) -> int:
        return self.headings[0].position if self.headings else len(self.blocks)

    def first_label(self, text: str, start: int = 0) -> int | None:
        return next((block.position for block in self.blocks[start:self.body_start]
                     if block.is_label and block.text == text), None)

    def front_range(self, scope: str) -> tuple[int, int]:
        details = self.first_label(AMENDMENT_DETAILS)
        contents = self.first_label(TABLE_OF_CONTENTS)
        end = self.body_start
        if scope == TITLE_PAGE:
            return 0, details if details is not None else contents if contents is not None else end
        if scope == AMENDMENT_DETAILS:
            start = details if details is not None else contents if contents is not None else end
            return start, contents if contents is not None and contents >= start else end
        start = contents if contents is not None else end
        return start, end

    def own_range(self, heading: Block) -> tuple[int, int]:
        """The blocks after a heading up to the next heading of any level."""
        end = next((block.position for block in self.headings if block.position > heading.position), len(self.blocks))
        return heading.position + 1, end

    def subtree_range(self, heading: Block) -> tuple[int, int]:
        end = next((block.position for block in self.headings
                    if block.position > heading.position and block.level <= heading.level), len(self.blocks))
        return heading.position + 1, end


def clean_lines(text: str) -> str:
    return "\n".join(clean(line) for line in text.split("\n")).strip("\n")


# ---------------------------------------------------------------------------------------------------- checks

@dataclass(frozen=True)
class Instance:
    """One place a scope occurs: the front matter, or one heading (a repeating X section occurs once per heading)."""

    start: int
    end: int
    heading: Block | None = None
    scope: str = ""


@dataclass(frozen=True)
class Result:
    requirement: Requirement
    problems: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return not self.problems


class Checker:
    def __init__(self, document: Document, catalog: Catalog) -> None:
        self.document = document
        self.catalog = catalog
        self.facts = Facts(self)

    def check_all(self) -> list[Result]:
        return [Result(requirement, tuple(self.check(requirement))) for requirement in self.catalog.requirements]

    def check(self, requirement: Requirement) -> list[str]:
        if requirement.conformance.fact == UNMAPPED:
            return [f"condition not mapped to a document fact: {requirement.conformance.text!r}"]
        if requirement.kind == HEADING:
            return self.check_heading(requirement)
        if requirement.kind == LABEL:
            return self.check_label(requirement)
        return self.check_value(requirement)

    # ------------------------------------------------------------------ presence

    def expectation(self, requirement: Requirement, instance: Instance | None = None) -> str:
        """'present', 'absent' or 'either' for this requirement in this instance of its scope."""
        conformance = requirement.conformance
        if conformance.level == UNSPECIFIED or conformance.fact == CONTENT:
            return "either"
        if conformance.fact is None:
            return "present" if conformance.level == REQUIRED else "either"
        holds = self.facts.holds(conformance.fact, requirement, instance)
        if holds is None:
            return "either"
        if not holds:
            return "absent"
        return "either" if conformance.level == OPTIONAL else "present"

    # ------------------------------------------------------------------ headings

    @cached_property
    def located(self) -> dict[str, list[tuple[Block, Block | None]]]:
        """Spec heading number -> (heading block, parent heading block) for every place it occurs."""
        found: dict[str, list[tuple[Block, Block | None]]] = {}
        for heading in self.catalog.headings:
            parent_number = heading.number.rpartition(".")[0]
            parents = [block for block, _ in found.get(parent_number, [])] if parent_number else [None]
            found[heading.number] = [(block, parent) for parent in parents
                                     for block in self.heading_blocks(heading, parent)]
        return found

    def heading_blocks(self, heading: Requirement, parent: Block | None) -> list[Block]:
        start, end = self.document.subtree_range(parent) if parent else (0, len(self.document.blocks))
        candidates = [block for block in self.document.headings
                      if start <= block.position < end and block.level == heading.depth]
        if heading.number.endswith("X"):
            fixed = [sibling for sibling in self.siblings(heading) if not sibling.number.endswith("X")]
            return [block for block in candidates if self.matches_repeat_title(heading, block)
                    and not any(self.title_matches(sibling, block.text) for sibling in fixed)]
        matching = [block for block in candidates if self.title_matches(heading, block.text)]
        return matching[:1]

    def siblings(self, heading: Requirement) -> list[Requirement]:
        return self.catalog.children(heading.number.rpartition(".")[0])

    def title_matches(self, heading: Requirement, text: str, instance: str = "") -> bool:
        return any(text_pattern(title, instance).fullmatch(text) for title in heading.texts)

    def matches_repeat_title(self, heading: Requirement, block: Block) -> bool:
        if heading.number == "12.X":
            return True  # an additional appendix takes its own title
        return self.title_matches(heading, block.text)

    def check_heading(self, heading: Requirement) -> list[str]:
        problems = []
        parent_number = heading.number.rpartition(".")[0]
        parents = [block for block, _ in self.located.get(parent_number, [])] if parent_number else [None]
        places = self.located[heading.number]
        for parent in parents:
            here = [block for block, owner in places if owner is parent]
            where = f" under {parent.number} {parent.text!r}" if parent else ""
            instance = Instance(*self.document.subtree_range(parent), parent) if parent else None
            expected = self.expectation(heading, instance)
            if expected == "present" and not here:
                problems.append(f"missing{where}: no level-{heading.depth} heading titled {' or '.join(heading.texts)!r}")
            if expected == "absent" and here:
                problems.append(f"present{where} although its condition does not hold: {here[0].number} {here[0].text!r}")
            if heading.conformance.per_objective and here:
                objectives = len(self.located.get(heading.conformance.per_objective + ".X", []))
                if len(here) != objectives:
                    problems.append(f"{len(here)} heading(s){where} but {objectives} objective(s) in "
                                    f"{heading.conformance.per_objective}: M11 repeats it once per objective")
            for count, block in enumerate(here, 1):
                problems.extend(self.heading_form(heading, block, parent, count))
        return problems

    def heading_form(self, heading: Requirement, block: Block, parent: Block | None, count: int) -> list[str]:
        problems = []
        expected_number = self.expected_number(heading, parent, count)
        if block.number != expected_number:
            problems.append(f"{block.text!r} is numbered {block.number}, expected {expected_number}")
        if heading.number.endswith("X") and heading.number != "12.X":
            shown = block.number.rpartition(".")[2]
            if not self.title_matches(heading, block.text, shown):
                problems.append(f"{block.number} {block.text!r}: the # in its title must be {shown}")
        if block.level <= TOC_DEPTH and clean(f"{block.number} {block.text}") not in self.document.toc_lines:
            problems.append(f"{block.number} {block.text!r} is not in the table of contents")
        earlier = self.last_found_before(heading, block.position)
        if earlier:
            problems.append(earlier)
        return problems

    def expected_number(self, heading: Requirement, parent: Block | None, count: int) -> str:
        """The number Word should show: the spec position among the siblings present, omitted ones skipped."""
        position = 0
        for sibling in self.siblings(heading):
            if sibling.index == heading.index:
                break
            position += len([block for block, owner in self.located[sibling.number] if owner is parent])
        position += count if heading.number.endswith("X") else 1
        return f"{parent.number}.{position}" if parent else str(position)

    def last_found_before(self, heading: Requirement, position: int) -> str:
        for earlier in self.catalog.previous_of_kind(heading):
            blocks = [block for block, _ in self.located.get(earlier.number, [])]
            if blocks:
                last = max(blocks, key=lambda block: block.position)
                if last.position > position:
                    return f"comes before {last.number} {last.text!r}, which M11 puts ahead of it"
                return ""
        return ""

    # ------------------------------------------------------------------ scopes and labels

    def instances(self, scope: str) -> list[Instance]:
        if scope in FRONT_SCOPES.values():
            return [Instance(*self.document.front_range(scope), scope=scope)]
        return [Instance(*self.document.own_range(block), block, scope) for block, _ in self.located.get(scope, [])]

    def label_hits(self, label: Requirement, instance: Instance) -> list[Hit]:
        patterns = [text_pattern(text) for text in label.texts]
        placeholder_only = all(is_placeholder_only(text) for text in label.texts)
        hits = []
        for block in self.document.blocks[instance.start:instance.end]:
            if block.rows is not None:
                for row_number, row in enumerate(block.rows):
                    for column, cell in enumerate(row):
                        hits.extend(self.line_hits(patterns, label, cell, block, row_number, column, "cell"))
            elif not placeholder_only or block.is_label:
                hits.extend(self.line_hits(patterns, label, block.text, block, 0, 0, "paragraph"))
        return hits

    @staticmethod
    def line_hits(patterns, label: Requirement, text: str, block: Block, row: int, column: int, kind: str) -> list[Hit]:
        if any(pattern.fullmatch(text) for pattern in patterns):
            return [Hit(block.position, kind, row, column)]
        hits = []
        for line_number, line in enumerate(text.split("\n")):
            for spelling in label.texts:
                if spelling.endswith(":") and line.startswith(spelling + " "):
                    hits.append(Hit(block.position, "inline", row, column, line_number, line[len(spelling):].strip()))
                    break
        return hits

    def check_label(self, label: Requirement) -> list[str]:
        problems = []
        for instance in self.instances(label.scope):
            hits = self.label_hits(label, instance)
            where = self.where(instance)
            expected = self.expectation(label, instance)
            if expected == "present" and not hits:
                problems.append(f"missing{where}: {' or '.join(label.texts)!r}")
            if expected == "absent" and hits:
                problems.append(f"present{where} although its condition does not hold")
            if label.one_only and len(hits) > 1:
                problems.append(f"appears {len(hits)} times{where}; M11 allows one")
            if hits:
                problems.extend(self.label_order(label, hits[0], instance))
        return problems

    def label_order(self, label: Requirement, hit: Hit, instance: Instance) -> list[str]:
        for earlier in self.catalog.previous_of_kind(label):
            earlier_hits = self.label_hits(earlier, instance)
            if earlier_hits:
                if earlier_hits[0].position > hit.position:
                    return [f"comes before {earlier.term!r}, which M11 puts ahead of it"]
                return []
        return []

    @staticmethod
    def where(instance: Instance) -> str:
        return f" in {instance.heading.number} {instance.heading.text!r}" if instance.heading else ""

    # ------------------------------------------------------------------ values

    def check_value(self, value: Requirement) -> list[str]:
        anchor = self.catalog.by_index.get(value.anchor) if value.anchor is not None else None
        if anchor is None:
            return ["no heading or label to read this value under"]
        problems = []
        for instance in self.instances(value.scope):
            if anchor.kind == HEADING:
                units_found = [self.section_units(instance)]
            else:
                units_found = [self.units_after(hit, anchor) for hit in self.label_hits(anchor, instance)]
            if not units_found or value.embedded:
                continue  # the anchor's own check reports a missing anchor; embedded values are part of its text
            where = self.where(instance)
            expected = self.expectation(value, instance)
            all_absent = all(self.expectation(sibling, instance) == "absent"
                             for sibling in self.catalog.values_of(anchor.index))
            for units in units_found:
                problems.extend(f"{problem}{where}"
                                for problem in self.value_problems(value, anchor, units, expected, all_absent))
        return problems

    def value_problems(self, value: Requirement, anchor: Requirement, units: list[str], expected: str,
                       all_absent: bool) -> list[str]:
        """`all_absent`: every value M11 puts under this anchor is conditional and its condition does not hold."""
        filled = [unit for unit in units if unit and not is_placeholder_only(unit)]
        under = f"under {anchor.term!r}"
        shared = len(self.catalog.values_of(anchor.index)) > 1 or anchor.kind == HEADING
        if value.value_form == "statement" or (value.pattern and anchor.kind == HEADING):
            return self.sentence_problems(value, filled, expected, under)
        if anchor.kind == HEADING and value.allowed:
            return []  # a coded value can't be singled out from free section text
        if expected == "absent":
            if filled and (all_absent or self.carries(value, filled, shared)):
                return [f"has a value {under} although its condition does not hold: {filled[0]!r}"]
            return []
        problems = []
        if expected == "present" and not filled:
            problems.append(f"no value {under}" + (f" (found {units[0]!r})" if units and units[0] else ""))
        if shared and value.allowed and expected != "present":
            return problems  # an optional code may be left out of a cell its sibling values fill
        for unit in filled:
            problems.extend(self.form_problems(value, unit, shared, under))
        return problems

    def carries(self, value: Requirement, units: list[str], shared: bool) -> bool:
        """Whether these units hold this value (for a shared anchor, only when they show its codes or pattern)."""
        if not units:
            return False
        if value.allowed and shared:
            return any(self.contains_decode(value, unit) for unit in units)
        if value.pattern:
            return any(re.fullmatch(value.pattern, unit, re.S) for unit in units)
        return not shared

    def sentence_problems(self, value: Requirement, units: list[str], expected: str, under: str) -> list[str]:
        if value.value_form == "statement":
            matches = [unit for unit in units if any(same_sentence(unit, statement) for statement in value.allowed)]
            label = "M11 statement"
        else:
            matches = [unit for unit in units if re.fullmatch(value.pattern, unit, re.S)]
            label = "sentence matching M11"
        if expected == "present" and len(matches) != 1:
            return [f"expected one {label} {under}, found {len(matches)}"]
        if expected == "either" and len(matches) > 1:
            return [f"expected at most one {label} {under}, found {len(matches)}"]
        if expected == "absent" and matches:
            return [f"{label} {under} although its condition does not hold: {matches[0]!r}"]
        return []

    def form_problems(self, value: Requirement, unit: str, shared: bool, under: str) -> list[str]:
        if value.value_form == "section_name":
            return [] if self.is_section_name(unit) else [f"{unit!r} {under} is not an M11 section number and name"]
        if value.allowed:
            if shared:
                return [] if self.contains_decode(value, unit) or value.allowed == (OTHER_DECODE,) else [
                    f"{unit!r} {under} has none of the M11 codes {list(value.allowed)}"]
            bad = [item for item in items_of(unit) if not self.is_decode(value, item)]
            return [f"{item!r} {under} is not an M11 code: {list(value.allowed)}" for item in bad]
        if value.pattern and not re.fullmatch(value.pattern, unit, re.S):
            return [f"{unit!r} {under} does not match the M11 form {value.pattern!r}"]
        form = value.value_form
        if form == "integer" and not (INTEGER.search(unit) if shared else unit.isdigit()):
            return [f"{unit!r} {under} is not an integer"]
        if form == "number" and not NUMBER.search(unit):
            return [f"{unit!r} {under} has no number"]
        if form == "date":
            match = ISO_DATE.search(unit) if shared else ISO_DATE.fullmatch(unit)
            if match:
                try:
                    date.fromisoformat(match.group())
                except ValueError:
                    match = None
            if match is None:
                return [f"{unit!r} {under} is not an ISO 8601 date (YYYY-MM-DD)"]
        if form == "utn" and re.search(r"\b(?:UTN|WHO)\b", unit) and not UTN.search(unit):
            return [f"{unit!r} {under} has no UTN in the form Uxxxx-xxxx-xxxx"]
        return []

    def is_decode(self, value: Requirement, item: str) -> bool:
        if value.value_form == "integer_unit":
            return any(re.fullmatch(rf"\d+ {re.escape(decode)}", item) for decode in value.allowed)
        if item in value.allowed:
            return True
        return OTHER_DECODE in value.allowed and bool(re.fullmatch(r"Other\s*:\s*\S.*", item))

    @staticmethod
    def contains_decode(value: Requirement, unit: str) -> bool:
        return any(re.search(rf"(?<!\w){re.escape(decode)}(?!\w)", unit, re.IGNORECASE) for decode in value.allowed)

    def is_section_name(self, text: str) -> bool:
        if text in (TITLE_PAGE, AMENDMENT_DETAILS):
            return True
        number, _, name = text.partition(" ")
        for heading in self.catalog.headings:
            pattern = re.escape(heading.number).replace("X", r"\d+")
            if re.fullmatch(pattern, number) and self.title_matches(heading, name):
                return True
        return False

    def section_units(self, instance: Instance) -> list[str]:
        """The section's own text: paragraphs and tables, without labels, M11 fixed sentences and captions."""
        labels = self.catalog.labels(instance.scope)
        units = []
        for block in self.document.blocks[instance.start:instance.end]:
            if block.is_label or block.is_caption:
                continue
            if block.rows is not None:
                units.append(" | ".join(cell for row in block.rows for cell in row))
            elif block.has_image and not block.text:
                units.append(IMAGE_UNIT)
            elif not any(text_pattern(text).fullmatch(block.text) for label in labels for text in label.texts):
                units.append(block.text)
        return units

    def units_after(self, hit: Hit, anchor: Requirement) -> list[str]:
        """The text written for a label: the rest of its line, the cell beside or below it, or the blocks after it."""
        block = self.document.blocks[hit.block]
        if hit.kind == "inline" and block.rows is not None:
            return [hit.rest]
        if hit.kind == "cell":
            rows = block.rows or []
            if self.is_header_row(rows[hit.row], anchor.scope):
                return [row[hit.column] for row in rows[hit.row + 1:] if hit.column < len(row)]
            row = rows[hit.row]
            return [row[hit.column + 1]] if hit.column + 1 < len(row) else []
        units = [hit.rest] if hit.kind == "inline" else []
        for following in self.document.blocks[hit.block + 1:]:
            if following.level or following.is_label or self.is_any_label(following, anchor.scope):
                break
            if following.rows is not None:
                units.extend(": ".join(cell for cell in row if cell) for row in following.rows)
            elif not following.is_caption:
                units.append(following.text)
        return units

    def is_header_row(self, row: list[str], scope: str) -> bool:
        """A row of column headings: most of its cells are M11 labels (a misspelt heading doesn't change that)."""
        labels = self.catalog.labels(scope)
        cells = [cell for cell in row if cell]
        heading_cells = [cell for cell in cells
                         if any(text_pattern(text).fullmatch(cell) for label in labels for text in label.texts)]
        return len(heading_cells) > 1 and len(heading_cells) * 2 > len(cells)

    def is_any_label(self, block: Block, scope: str) -> bool:
        if block.rows is not None:
            return False
        return any(text_pattern(text).fullmatch(block.text)
                   or (text.endswith(":") and block.text.startswith(text + " "))
                   for label in self.catalog.labels(scope)
                   for text in label.texts if not is_placeholder_only(text))


def items_of(unit: str) -> list[str]:
    return [item.strip() for item in ITEM_SEPARATOR.split(unit) if item.strip()]


def same_sentence(text: str, statement: str) -> bool:
    return clean(text).rstrip(".") == clean(statement).rstrip(".")


# ---------------------------------------------------------------------------------------------------- facts

class Facts:
    """Whether a conformance condition holds, read from the document. None when the document doesn't say."""

    def __init__(self, checker: Checker) -> None:
        self.checker = checker

    def holds(self, fact: str, requirement: Requirement, instance: Instance | None) -> bool | None:
        if fact == "no_subheadings":
            return self.has_no_subheadings(requirement.scope)
        if fact == "parent_text_unused":
            return self.section_has_no_text(requirement.number.rpartition(".")[0] if requirement.kind == HEADING
                                            else requirement.scope.rpartition(".")[0])
        if fact == "table_used":
            return self.table_used(requirement.scope, instance)
        return getattr(self, fact)

    def table_used(self, scope: str, instance: Instance | None) -> bool:
        """Recognise the optional table even when its entire header row is missing."""
        checker = self.checker
        columns = [label for label in checker.catalog.labels(scope) if label.conformance.fact == "table_used"]
        places = [instance] if instance else checker.instances(scope)
        if any(checker.label_hits(column, place) for column in columns for place in places):
            return True
        return bool(columns) and any(
            block.rows and any(len(row) == len(columns) and any(row) for row in block.rows)
            for place in places for block in checker.document.blocks[place.start:place.end]
        )

    def label_value(self, scope: str, text: str) -> str | None:
        """The filled text under a label, '' when it is empty or a placeholder, None when the label is not there."""
        checker = self.checker
        label = checker.catalog.label(scope, text)
        for instance in checker.instances(scope):
            for hit in checker.label_hits(label, instance):
                units = [unit for unit in checker.units_after(hit, label) if unit and not is_placeholder_only(unit)]
                return "\n".join(units)
        return None

    def answer(self, scope: str, text: str, yes: set[str], no: set[str]) -> bool | None:
        value = self.label_value(scope, text)
        if value is None or not value:
            return None
        first = value.split("\n")[0].strip()
        if first in yes or any(word in first for word in yes):
            return True
        if first in no or any(word in first for word in no):
            return False
        return None

    @cached_property
    def amended(self) -> bool | None:
        return self.answer(TITLE_PAGE, "Original Protocol:", {"No"}, {"Yes"})

    @cached_property
    def not_global(self) -> bool | None:
        if self.amended is False:
            return False
        return self.answer(TITLE_PAGE, "Amendment Scope:", {"Not Global"}, {"Global"})

    @cached_property
    def safety_impact_yes(self) -> bool | None:
        question = self.checker.catalog.by_index[74].texts[0]
        return False if self.amended is False else self.answer(AMENDMENT_DETAILS, question, {"Yes"}, {"No"})

    @cached_property
    def data_impact_yes(self) -> bool | None:
        question = self.checker.catalog.by_index[77].texts[0]
        return False if self.amended is False else self.answer(AMENDMENT_DETAILS, question, {"Yes"}, {"No"})

    def reason_is_other(self, label: str) -> bool | None:
        if self.amended is False:
            return False
        value = self.label_value(AMENDMENT_DETAILS, label)
        if value is None:
            return None
        return bool(re.search(r"\bOther\b", value))

    @cached_property
    def other_primary_reason(self) -> bool | None:
        return self.reason_is_other("Primary:")

    @cached_property
    def other_secondary_reason(self) -> bool | None:
        return self.reason_is_other("Secondary:")

    @cached_property
    def prior_amendment(self) -> bool | None:
        statements = self.checker.catalog.by_index[551].allowed
        places = self.checker.instances("12.3")
        if not places:
            return None
        text = self.checker.section_units(places[0])
        if any(same_sentence(unit, statements[2]) for unit in text):
            return True
        if any(same_sentence(unit, statement) for unit in text for statement in statements[:2]):
            return False
        return None

    @cached_property
    def randomised(self) -> bool | None:
        return self.answer("1.1.2", "Intervention Assignment Method:", {"Randomisation"},
                           {"No Intervention Assignment Method", "Other"})

    @cached_property
    def other_assignment_method(self) -> bool | None:
        return self.answer("1.1.2", "Intervention Assignment Method:", {"Other"},
                           {"Randomisation", "No Intervention Assignment Method"})

    @cached_property
    def blinded(self) -> bool | None:
        return self.answer("1.1.2", "Trial Blind Schema:", {"Double Blind", "Observer Blind", "Single Blind"},
                           {"Open Label"})

    @cached_property
    def has_secondary(self) -> bool:
        return bool(self.checker.located.get("3.2.X"))

    @cached_property
    def has_exploratory(self) -> bool:
        return bool(self.checker.located.get("3.3.X"))

    def has_no_subheadings(self, number: str) -> bool | None:
        places = self.checker.located.get(number, [])
        if not places:
            return None
        heading = places[0][0]
        start, end = self.checker.document.subtree_range(heading)
        return not any(block.level for block in self.checker.document.blocks[start:end])

    def section_has_no_text(self, number: str) -> bool | None:
        places = self.checker.instances(number)
        if not places:
            return None
        units = self.checker.section_units(places[0])
        return not any(unit and not is_placeholder_only(unit) for unit in units)


def check_docx(path: Path, catalog: Catalog | None = None) -> list[Result]:
    return Checker(Document(path), catalog or load_catalog()).check_all()


def format_results(results: list[Result]) -> str:
    failed = [result for result in results if not result.passed]
    lines = [f"Requirements: {len(results)} ({len(failed)} failed)"]
    for result in failed:
        lines.append(f"  [FAIL] {result.requirement.describe()}")
        lines.extend(f"         {problem}" for problem in result.problems)
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    checked = check_docx(Path(sys.argv[1]))
    print(format_results(checked))
    sys.exit(1 if any(not result.passed for result in checked) else 0)
