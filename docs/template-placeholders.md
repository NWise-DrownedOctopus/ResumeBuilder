# Resume template placeholders

ResumeBuilder fills a Word (.docx) template with a **Resume**, using [docxtpl](https://docxtpl.readthedocs.io/) (Jinja tags typed into the document). The template lives at `templates/resume.docx`. See ADR 0001 for why .docx is the only output.

## Required

The app refuses a template that doesn't use all four of these, and names the missing ones:

| Placeholder | What it holds |
|---|---|
| `contact` | Contact details from the **Career Record**: `contact.name`, `contact.email`, `contact.phone`, `contact.location`, and `contact.links` (each with `label`, `url`, and `text`: the url without `https://` or `http://`, for example `example.com/me`) |
| `summary` | The **Resume**'s **Summary** (may be empty) |
| `sections` | The **Sections** that have ticked **Positions**, in order. Each has `id` (for example `education`, so a template can lay one Section out differently), `name` and `positions`; each **Position** has `title`, `organization` (may be empty: a personal project may have none), `dates` (month and two-digit year, for example "06/26 – 08/26" or "03/21 – Present"; a year-only Position shows "2018 – 2020"; a Position that starts and ends in the same month or year shows it once, such as "06/26" or "2023"), `tech_stack` (one line such as "Python, Flask", or empty), `link` (absent, or with `label`, `url` and `text`, as for contact links) and `highlights` (a list of text) |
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

`templates/resume.docx` shows every placeholder in use, with an Education layout of its own, a Projects layout, and Technical Skills after the first Section. It was made from a resume designed in Google Docs, with every bit of its text replaced by placeholders. The Projects layout shows the title, then the organization and the link's `text` when there are any, joined with " | "; at the right margin it shows the tech stack in italics, or the dates when there's no tech stack:

```
{{ position.title }}{% if position.organization %} | {{ position.organization }}{% endif %}{% if position.link %} | {{ position.link.text }}{% endif %}<tab>{{ position.tech_stack or position.dates }}
```

The other Sections show the title and organization joined with " - ", Education with the organization first, and leave out the " - " when there's no organization, so a Position without one shows just its title:

```
{{ position.title }}{% if position.organization %} - {{ position.organization }}{% endif %}<tab>{{ position.dates }}
{% if position.organization %}{{ position.organization }} - {% endif %}{{ position.title }}<tab>{{ position.dates }}
```

## Links

Show a contact link, or the `link` of a **Position** on the **Resume**, with its `text` (or its `url`) anywhere in the document, page header and footer included, and the app makes it a clickable hyperlink wherever it stands on its own (not inside an email address or a longer url) to the link's url when it fills the template. A url saved without `https://` opens as a web page. The link keeps the font of the text around it and gets the look Google Docs gives a link, blue and underlined, so style the tag like the text around it, not like a link. Labels (such as "LinkedIn") are not made clickable. The template's contact line lists the links between the email and phone:

```
{{ ([contact.email] + (contact.links | map(attribute="text") | list) + [contact.phone, contact.location]) | select | join(" | ") }}
```

## Designing the template in Google Docs

Design rules, so applicant tracking systems can read the Resume: a single column, standard bullets, and no tables, text boxes, images or icons. To push dates to the right margin, click the ruler to add a right tab stop and type a tab before the dates tag.

1. Start from the current template if you like: upload `templates/resume.docx` to Google Drive and open it with Google Docs, or start a blank document. Type the tags from the tables above where the text should go, and style them as you want the text to look: the filled-in text keeps each tag's font, size and bullet.
2. Use invented text only: the template is committed to the public repo.
3. Download it with **File > Download > Microsoft Word (.docx)**.
4. Check it: `.venv\Scripts\python scripts\check_template.py path\to\downloaded.docx`. It lists every problem: missing placeholders, and tables, text boxes, images or more than one column anywhere in the document, page header and footer included. Bullets are for you to check by eye. With none, it fills the template with a sample **Resume** for an invented person and saves it next to your download as `<name>-sample.docx`.
5. Upload the sample to Google Drive, open it in Google Docs, check the layout, and export it with **File > Download > PDF Document** to check the PDF.
6. When you're happy, copy the downloaded template over `templates/resume.docx`.
