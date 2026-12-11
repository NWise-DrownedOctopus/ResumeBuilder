"""Build the starter Resume template (templates/resume.docx).

A single-column layout in the style of a classic text resume: a centred header (name, links, phone and
location, Summary), "Name:" Section headings, Education laid out as institution then degree with the
dates at the right margin, Skills straight after the first Section, and every other Position as one
"Title: Organization | dates" line over its bulleted Highlights. It satisfies the placeholder contract in
docs/template-placeholders.md, and stands in until the real template is designed in Google Docs (issue #14).

Run: .venv\\Scripts\\python scripts\\make_starter_template.py
"""

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

OUT = Path(__file__).resolve().parents[1] / "templates" / "resume.docx"

FONT = "Times New Roman"
MARGIN = Inches(0.75)
TEXT_WIDTH = Inches(8.5 - 2 * 0.75)
INDENT = Inches(0.5)

# Links show without their https:// or http://, as they would be typed on a resume.
LINKS_LINE = (
    '{{ ([contact.email] + (contact.links | map(attribute="url") | map("replace", "https://", "")'
    ' | map("replace", "http://", "") | list)) | select | join(" : ") }}'
)
PHONE_LINE = '{{ [contact.phone, contact.location] | select | join(" /// ") }}'


def main() -> None:
    doc = Document()
    for section in doc.sections:
        section.left_margin = section.right_margin = MARGIN
        section.top_margin = section.bottom_margin = Inches(0.6)

    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.font.size = Pt(11)
    normal.paragraph_format.space_before = normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = 1.0

    bullet = doc.styles["List Bullet"]
    bullet.paragraph_format.left_indent = Inches(1.0)
    bullet.paragraph_format.first_line_indent = Inches(-0.25)

    def paragraph(text: str = "", *, size: float | None = None, bold: bool = False, centred: bool = False,
                  indent=None, style: str | None = None):
        p = doc.add_paragraph(style=style)
        if centred:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if indent is not None:
            p.paragraph_format.left_indent = indent
        if text:
            run = p.add_run(text)  # one run per tag, so docxtpl sees each tag whole
            run.bold = bold
            if size:
                run.font.size = Pt(size)
        return p

    def tag(text: str) -> None:
        doc.add_paragraph(text)  # paragraph-level {%p %} tags are removed when the template is filled

    def heading(text: str) -> None:
        paragraph(text, size=14, bold=True).paragraph_format.space_before = Pt(4)

    def skills() -> None:
        heading("Technical Skills:")
        tag("{%p for group in skill_groups %}")
        paragraph("{{ group.name }}: {{ group.skills }}", indent=INDENT)
        tag("{%p endfor %}")

    # --- Header ---
    paragraph("{{ contact.name }}", size=20, bold=True, centred=True)
    paragraph(LINKS_LINE, centred=True)
    paragraph(PHONE_LINE, size=13, centred=True)
    tag("{%p if summary %}")
    paragraph("{{ summary }}", centred=True)
    tag("{%p endif %}")

    # --- Sections, with Skills after the first ---
    tag("{%p for section in sections %}")
    heading("{{ section.name }}:")
    tag('{%p if section.id == "education" %}')
    tag("{%p for position in section.positions %}")
    paragraph("{{ position.organization }}", indent=INDENT)
    degree = paragraph(
        '{{ position.title }}\t{{ position.dates }}'
        '{% if position.highlights %} | {{ position.highlights | join(" | ") }}{% endif %}',
        indent=INDENT * 2,
    )
    degree.paragraph_format.tab_stops.add_tab_stop(TEXT_WIDTH, WD_TAB_ALIGNMENT.RIGHT)
    tag("{%p endfor %}")
    tag("{%p else %}")
    tag("{%p for position in section.positions %}")
    paragraph("{{ position.title }}: {{ position.organization }} | {{ position.dates }}")
    tag("{%p for highlight in position.highlights %}")
    paragraph("{{ highlight }}", style="List Bullet")
    tag("{%p endfor %}")
    tag("{%p endfor %}")
    tag("{%p endif %}")
    tag("{%p if loop.first and skill_groups %}")
    skills()
    tag("{%p endif %}")
    tag("{%p endfor %}")

    # A Resume with Skills but no Positions still shows its Skills.
    tag("{%p if skill_groups and not sections %}")
    skills()
    tag("{%p endif %}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
