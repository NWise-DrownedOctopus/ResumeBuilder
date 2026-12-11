"""Check a Resume template, then fill it with a sample Resume to open in Google Docs.

Checks the template against the placeholder contract (docs/template-placeholders.md) and the design rules
(single column, no tables, text boxes or images; bullets are left to the eye), and lists every problem. When there are none, it fills the
template with a Resume for the invented person in tests/fixtures/jordan-avery.json, with everything ticked,
and saves it next to the template as <name>-sample.docx (in the temp folder for a template inside the repo).

Run: .venv\\Scripts\\python scripts\\check_template.py [path\\to\\template.docx]
(with no path it checks templates\\resume.docx)
"""

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from resumebuilder.config import TEMPLATE_PATH  # noqa: E402
from resumebuilder.core import ResumeBuilder  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "jordan-avery.json"


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # problems can quote the template's own text
    template = Path(argv[0]).resolve() if argv else TEMPLATE_PATH
    with tempfile.TemporaryDirectory() as data_dir:
        core = ResumeBuilder(Path(data_dir), template)
        problems = core.check_template()
        if problems:
            print(f"{template} has {len(problems)} problem(s):")
            for problem in problems:
                print(f"- {problem}")
            return 1

        record = json.loads(FIXTURE.read_text(encoding="utf-8"))
        core.career_record_path.parent.mkdir(parents=True, exist_ok=True)
        core.career_record_path.write_text(json.dumps(record), encoding="utf-8")
        resume_id = core.create_resume("Template sample")
        for section in record["sections"]:
            for position in section["positions"]:
                core.set_position_included(resume_id, position["id"], True)
                for highlight in position["highlights"]:
                    core.set_highlight_included(resume_id, highlight["id"], True)
        for group in record["skill_groups"]:
            for skill in group["skills"]:
                core.set_skill_included(resume_id, skill["id"], True)
        # Generated files stay out of the repo, so a sample of the repo's own template goes to the temp folder.
        folder = Path(tempfile.gettempdir()) if template.is_relative_to(ROOT) else template.parent
        sample = folder / f"{template.stem}-sample.docx"
        sample.write_bytes(core.generate_docx(resume_id).content)

    print(f"{template} has no problems.")
    print(f"Sample Resume: {sample}")
    print("Upload it to Google Docs, check the layout, then File > Download > PDF to check the export.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
