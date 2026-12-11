"""Build the starter Resume template (templates/resume.docx).

A plain, single-column layout that satisfies the placeholder contract in docs/template-placeholders.md.
It is a stand-in until the real template is designed in Google Docs (issue #14).

Run: .venv\\Scripts\\python scripts\\make_starter_template.py
"""

from pathlib import Path

from docx import Document
from docx.shared import Pt

OUT = Path(__file__).resolve().parents[1] / "templates" / "resume.docx"


def main() -> None:
    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)

    def tag(text: str) -> None:
        doc.add_paragraph(text)  # paragraph-level {%p %} tags are removed when the template is filled

    doc.add_paragraph("{{ contact.name }}", style="Title")
    doc.add_paragraph("{{ contact_line }}")
    tag("{%p for link in contact.links %}")
    doc.add_paragraph("{{ link.label }}: {{ link.url }}")
    tag("{%p endfor %}")

    tag("{%p if summary %}")
    doc.add_paragraph("Summary", style="Heading 1")
    doc.add_paragraph("{{ summary }}")
    tag("{%p endif %}")

    tag("{%p for section in sections %}")
    doc.add_paragraph("{{ section.name }}", style="Heading 1")
    tag("{%p for position in section.positions %}")
    heading = doc.add_paragraph()
    heading.add_run("{{ position.title }}, {{ position.organization }}").bold = True
    doc.add_paragraph().add_run("{{ position.dates }}").italic = True
    tag("{%p for highlight in position.highlights %}")
    doc.add_paragraph("{{ highlight }}", style="List Bullet")
    tag("{%p endfor %}")
    tag("{%p endfor %}")
    tag("{%p endfor %}")

    tag("{%p if skill_groups %}")
    doc.add_paragraph("Skills", style="Heading 1")
    tag("{%p for group in skill_groups %}")
    skills = doc.add_paragraph()
    skills.add_run("{{ group.name }}: ").bold = True
    skills.add_run("{{ group.skills }}")
    tag("{%p endfor %}")
    tag("{%p endif %}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
