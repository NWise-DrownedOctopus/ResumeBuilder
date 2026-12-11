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

The starter template is built by `scripts/make_starter_template.py` and shows every placeholder in use. Design rules for the real template (issue #14): single column, standard bullets, and no tables, text boxes or icons, so applicant tracking systems can read it.
