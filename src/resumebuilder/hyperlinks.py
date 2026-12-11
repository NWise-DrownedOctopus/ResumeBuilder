"""Making link text in a filled-in Word document clickable.

docxtpl can't repeat a hyperlink from a placeholder loop, so the template shows a link as plain text and this
module turns that text into a hyperlink afterwards, keeping the font of the text around it.
"""

from __future__ import annotations

import copy
import re

from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import RGBColor
from docx.text.run import Run

# Google Docs shows a link in this blue, underlined.
LINK_COLOR = RGBColor(0x11, 0x55, 0xCC)

# Link text counts only on its own: not inside an email address or a longer url or word. A full stop straight
# after it (ending a sentence) is fine.
_BEFORE = r"(?<![\w@./:-])"
_AFTER = r"(?![\w/@-]|\.\w)"


def text_parts(document) -> list:
    """The parts of a document that hold its text: the body, then its page headers and footers."""
    return [document.part] + [
        rel.target_part for rel in document.part.rels.values() if rel.reltype in (RT.HEADER, RT.FOOTER)
    ]


def without_scheme(url: str) -> str:
    return re.sub(r"^https?://", "", url, flags=re.IGNORECASE)


def web_address(url: str) -> str:
    """The url to open: one saved without a scheme, such as "example.com/me", is taken as a web page."""
    return url if re.match(r"^[a-z][a-z0-9+.-]*:", url, flags=re.IGNORECASE) else f"https://{url}"


def make_links_clickable(document, urls: list[str]) -> None:
    """Turn each url, wherever the document shows it in full or without https://, into a hyperlink to it."""
    link_targets: dict[str, str] = {}
    for url in filter(None, urls):
        link_targets[url] = link_targets[without_scheme(url)] = web_address(url)
    if not link_targets:
        return
    # Longest first, so of two links where one starts with the other, the longer one wins.
    alternatives = "|".join(re.escape(text) for text in sorted(link_targets, key=len, reverse=True))
    pattern = re.compile(f"{_BEFORE}(?:{alternatives}){_AFTER}")
    for part in text_parts(document):
        # Runs straight under a paragraph, so text already inside a hyperlink is left alone.
        for run in part.element.xpath(".//w:p/w:r"):
            _link_run(part, run, pattern, link_targets)


def _link_run(part, run, pattern: re.Pattern, link_targets: dict[str, str]) -> None:
    """Split the run around the first link text it shows, wrap that text in a hyperlink, and carry on with
    the rest of the run."""
    for t in run.findall(qn("w:t")):
        match = pattern.search(t.text or "")
        if match:
            break
    else:
        return
    before, after = t.text[: match.start()], t.text[match.end() :]
    properties = run.find(qn("w:rPr"))

    def run_of(children):
        r = OxmlElement("w:r")
        if properties is not None:
            r.append(copy.deepcopy(properties))
        for child in children:
            r.append(child)
        return r

    def text_element(value: str):
        element = OxmlElement("w:t")
        element.text = value
        element.set(qn("xml:space"), "preserve")
        return element

    content = [child for child in run if child.tag != qn("w:rPr")]
    index = content.index(t)
    head = content[:index] + ([text_element(before)] if before else [])
    tail = ([text_element(after)] if after else []) + content[index + 1 :]

    link_run = run_of([text_element(match.group())])
    link_font = Run(link_run, None).font  # python-docx keeps the run properties in the order Word expects
    link_font.color.rgb = LINK_COLOR
    link_font.underline = True
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), part.relate_to(link_targets[match.group()], RT.HYPERLINK, is_external=True))
    hyperlink.append(link_run)

    if head:
        run.addprevious(run_of(head))
    run.addprevious(hyperlink)
    if tail:
        rest = run_of(tail)
        run.addprevious(rest)
        _link_run(part, rest, pattern, link_targets)
    run.getparent().remove(run)
