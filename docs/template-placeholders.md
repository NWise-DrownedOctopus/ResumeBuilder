# Resume template placeholders

ResumeBuilder fills a Word (.docx) template with a **Resume**, using [docxtpl](https://docxtpl.readthedocs.io/) (Jinja tags typed into the document). The template lives at `templates/resume.docx`. See ADR 0001 for why .docx is the only output.

## Required

The app refuses a template that doesn't use all four of these, and names the missing ones:

| Placeholder | What it holds |
|---|---|
| `contact` | Contact details from the **Career Record**: `contact.name`, `contact.email`, `contact.phone`, `contact.location`, and `contact.links` (each with `label` and `url`) |
| `summary` | The **Resume**'s **Summary** (may be empty) |
| `sections` | The **Sections** that have ticked **Positions**, in order. Each has `id` (for example `education`, so a template can lay one Section out differently), `name` and `positions`; each **Position** has `title`, `organization`, `dates` (for example "Mar 2021 – Present") and `highlights` (a list of text) |
| `skill_groups` | The **Skill Groups** with ticked **Skills**. Each has `name` and `skills` (already joined, for example "Python, SQL") |

## Optional

| Placeholder | What it holds |
|---|---|
| `contact_line` | Email, phone and location joined with " · ", skipping blanks |

## Writing tags

- Text: `{{ position.title }}`
- A tag that repeats or hides whole paragraphs goes alone in its own paragraph and starts with `{%p`, for example:

```
{%p for highlight in position.highlights %}
{{ highlight }}            ← styled as a bullet
{%p endfor %}
```

- Use `{%p if summary %}` … `{%p endif %}` to hide a heading when there's nothing under it.

The starter template is built by `scripts/make_starter_template.py` and shows every placeholder in use.

## Designing the template in Google Docs

Design rules, so applicant tracking systems can read the Resume: a single column, standard bullets, and no tables, text boxes, images or icons. To push dates to the right margin, click the ruler to add a right tab stop and type a tab before the dates tag.

1. In Google Docs, turn off **Tools > Preferences > Use smart quotes** before typing any tags. Google Docs otherwise turns `"education"` into `“education”`, which breaks the tag.
2. Start from the starter template if you like: upload `templates/resume.docx` to Google Drive and open it with Google Docs, or start a blank document. Type the tags from the tables above where the text should go, and style them as you want the text to look: the filled-in text keeps each tag's font, size and bullet.
3. Use invented text only: the template is committed to the public repo.
4. Download it with **File > Download > Microsoft Word (.docx)**.
5. Check it: `.venv\Scripts\python scripts\check_template.py path\to\downloaded.docx`. It lists every problem: missing placeholders, curly quotes in tags, tables, text boxes, images and multiple columns. With none, it fills the template with a sample **Resume** for an invented person and saves it next to your download as `<name>-sample.docx`.
6. Upload the sample to Google Drive, open it in Google Docs, check the layout, and export it with **File > Download > PDF Document** to check the PDF.
7. When you're happy, copy the downloaded template over `templates/resume.docx`.
