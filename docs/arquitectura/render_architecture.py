"""Render the project diagrams with a dark default and local OCI outlines."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

DOCS = Path(__file__).resolve().parent
ROOT = DOCS.parents[1]
SVG = "{http://www.w3.org/2000/svg}"
ORACLE = "https://docs.oracle.com/en-us/iaas/Content/General/Reference/graphicsfordiagrams.htm"


def load_mark(asset, title):
    svg = ElementTree.fromstring(asset.read_bytes())
    expected = {
        "svg": {"viewBox", "width", "height", "preserveAspectRatio"},
        "g": {"transform"},
        "path": {"d", "fill", "stroke", "stroke-width", "transform"},
    }
    for element in svg.iter():
        tag = element.tag.removeprefix(SVG)
        if element.tag != SVG + tag or tag not in expected or set(element.attrib) - expected[tag]:
            raise ValueError(f"Unexpected SVG markup in {asset.name}")
        element.tag = tag
        if tag == "path":
            if element.get("fill") != "#2d5967" or element.get("stroke") != "none":
                raise ValueError(f"Unexpected paint in {asset.name}")
            element.set("fill", "currentColor")
    x, y, width, height = map(float, svg.attrib["viewBox"].split())
    scale = 20 / max(width, height)
    offset_x = (20 - width * scale) / 2 - x * scale
    offset_y = (20 - height * scale) / 2 - y * scale
    outline = ElementTree.Element("g", {
        "class": "oci-outline",
        "transform": f"translate({offset_x:g} {offset_y:g}) scale({scale:g})",
    })
    outline.extend(svg)
    return {
        "id": asset.stem,
        "title": title,
        "category": "cloud",
        "aliases": [],
        "domains": [],
        "provenance": {"provider": "Oracle", "providerVersion": "24.2", "source": ORACLE},
        "outline": ElementTree.tostring(outline, encoding="unicode"),
    }


def replace_once(path, original, replacement):
    text = path.read_text(encoding="utf-8")
    if text.count(original) != 1:
        raise ValueError(f"Archify renderer changed at {path.name}")
    path.write_text(text.replace(original, replacement), encoding="utf-8", newline="\n")


def configure_dark_viewer(template):
    # Keep the upstream issue link without distributing personal email actions.
    html = template.read_text(encoding="utf-8")
    start = html.index('<a class="page-feedback-item" role="menuitem" href="mailto:')
    copy = html.index('data-copy-email=', start)
    end = html.index("</button>", copy) + len("</button>")
    replace_once(template, html[start:end], "<!-- AI Document Analyzer: dark theme and issue-only feedback -->")

    system_theme = "window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'"
    replace_once(template, f"theme = {system_theme};", "theme = 'dark';")
    replace_once(template, f"return {system_theme};", "return 'dark';")
    replace_once(
        template, "// Follow live OS theme changes while the user has no explicit preference.",
        "// Keep the diagram default when the OS theme changes.",
    )
    replace_once(template, "apply(e.matches ? 'light' : 'dark');", "apply('dark');")


def configure_oci_outlines(runtime, diagram):
    marks = [
        load_mark(DOCS / "assets" / f"{node['brand']}.svg", node["label"])
        for node in diagram["components"] if "brand" in node
    ]
    shared = runtime / "renderers" / "shared"
    catalog = shared / "generated-brand-marks.mjs"
    replace_once(catalog, "Object.freeze([", "Object.freeze([" + json.dumps(marks)[1:-1] + ",")
    replace_once(
        shared / "brand-marks.mjs", "  const inset = 3;",
        """  if (mark.outline) {
    return `<g aria-hidden="true" ${markAttrs(mark)} class="brand-mark" transform="translate(${x - 4} ${y})">${mark.outline}</g>`;
  }
  const inset = 3;""",
    )
    replace_once(
        runtime / "assets" / "template.html", "    svg .brand-mark { pointer-events: none; }",
        """    svg .brand-mark { pointer-events: none; }
    :root, [data-theme="dark"] { --oci-outline-ink: #fff; }
    [data-theme="light"] { --oci-outline-ink: #243649; }
    svg .oci-outline { color: var(--oci-outline-ink, #fff); }""",
    )


def main():
    installed = Path(sys.argv[1]).resolve()
    args = sys.argv[2:]
    model = "--erd" in args
    if model:
        args.remove("--erd")
    candidate = ROOT / "docs/modelo/inv-data.erd.json" if model else DOCS / "oci.architecture.json"
    diagram = json.loads(candidate.read_text(encoding="utf-8"))
    output = diagram["meta"]["output"]
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="archify-oci-", dir=build) as temp:
        runtime = Path(temp) / "archify"
        shutil.copytree(installed, runtime)
        # Spell out the npm version so publication checks do not read it as an email.
        notices = runtime / "THIRD_PARTY_NOTICES.md"
        text = notices.read_text(encoding="utf-8")
        text = re.sub(r"`([\w-]+)@(\d+\.\d+\.\d+)` on npm", r"`\1` version `\2` on npm", text)
        notices.write_text(text, encoding="utf-8", newline="\n")
        configure_dark_viewer(runtime / "assets" / "template.html")
        if not model:
            configure_oci_outlines(runtime, diagram)
        return subprocess.call([
            "node", str(runtime / "bin" / "archify.mjs"), "finalize", diagram["diagram_type"],
            str(candidate.relative_to(ROOT)), output, "--repo-root", str(ROOT),
            "--quality", diagram["meta"]["quality_profile"], "--json", *args,
        ], cwd=ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
