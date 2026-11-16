"""Render protocol JSON to a v011 docx without re-running extraction or the LLM steps."""

import argparse
import json
from pathlib import Path

from converter.cli import DEFAULT_TEMPLATE, ValidationFailed, require_valid
from converter.export.fhir import sidecar_paths
from converter.render.docx import render_docx

GENERATED_SUFFIX = ".generated.json"


def default_out(protocol_path: Path) -> Path:
    """Match convert's names: <name>.generated.json renders to <name>.docx, <name>.json to <name>.pre-llm.docx."""
    if protocol_path.name.endswith(GENERATED_SUFFIX):
        return protocol_path.with_name(protocol_path.name.removesuffix(GENERATED_SUFFIX) + ".docx")
    return protocol_path.with_name(protocol_path.name.removesuffix(".json") + ".pre-llm.docx")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol", type=Path, help="<name>.generated.json (or <name>.json)")
    parser.add_argument("--out", type=Path,
                        help="default: <name>.docx for <name>.generated.json, <name>.pre-llm.docx for <name>.json")
    parser.add_argument("--template", type=Path, default=DEFAULT_TEMPLATE)
    args = parser.parse_args()
    layout_path, assets_dir = sidecar_paths(args.protocol)
    protocol = json.loads(args.protocol.read_text(encoding="utf-8"))
    try:
        require_valid(protocol, args.protocol.name)
    except ValidationFailed as error:
        raise SystemExit(str(error))
    layout = json.loads(layout_path.read_text(encoding="utf-8")) if layout_path.exists() else {}
    out = args.out or default_out(args.protocol)
    name = layout_path.name.removesuffix(".layout.json")
    render_docx(protocol, layout, assets_dir, args.template, out, name)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
