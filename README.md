# ResumeBuilder

A personal tool for tailoring resumes: keep one complete **Career Record**, and draw a tailored **Resume** from it for each **Job Posting**, output as a Word (.docx) document. Terms are defined in [GLOSSARY.md](GLOSSARY.md).

**Try the demo: https://resumebuilder-demo.onrender.com.** It runs the app with an invented person's data, and needs no sign-up. The first visit can take about a minute, because the free server sleeps when nobody is using it.

## Setup

Requires Python 3.14 or newer.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
```

## Run

```powershell
.\.venv\Scripts\python -m resumebuilder
```

Then open http://127.0.0.1:8000.

## Your data

Your data lives outside the project, in `Documents\ResumeBuilder` by default. To use another folder, set the `RESUMEBUILDER_DATA_DIR` environment variable. The app refuses any folder inside the project, because this repo is public.

On first run the app creates the folder and an empty `career-record.json`. Fill it by Import: choose an existing resume or CV's .docx or PDF file, or paste its text, on the Career Record page (the file is read locally and not kept; a scanned PDF has no text, so paste instead), then review the draft the AI extracts, and accept or discard it (the draft waits in `import-draft.json` until then). Or start a Career Interview from the same page: the AI asks about each Position and what you achieved there, drafts it using only what you tell it, and saves each draft to the Career Record as soon as you approve it. The conversation waits in `interview.json`, so you can leave and carry on later. Or edit the file by hand; the app lists any problems in plain language when it loads. See `tests/fixtures/jordan-avery.json` for a complete example with an invented person.

## Resumes

On the home page, create a **Resume** (optionally pasting in the **Job Posting**), then tick the **Positions**, **Highlights** and **Skills** it should include and adjust its **Summary**. Every change saves as you make it. **Download .docx** fills the Word template at `templates/resume.docx`; the placeholders a template must use are in [docs/template-placeholders.md](docs/template-placeholders.md). To design a new template in Google Docs and check it, see that page.

## The AI

Match asks Claude which **Positions**, **Highlights** and **Skills** suit a **Resume**'s **Job Posting**; you accept or reject each suggestion. It needs a Claude API key (from the Claude Console) in a `.env` file at the project root, which git ignores:

```
ANTHROPIC_API_KEY=your-key
```

The app reads the key only from that file, each time it asks Claude, so you can add it while the app is running. Match sends Claude your Positions, Highlights and Skills and the Job Posting, but not your contact details.

## Demo mode

Demo mode serves invented sample data instead of yours, so other people can try the app. Set `RESUMEBUILDER_DEMO` to `1` before starting it:

```powershell
$env:RESUMEBUILDER_DEMO = "1"
.\.venv\Scripts\python -m resumebuilder
```

Each visitor's browser gets its own temporary copy to edit, deleted after two hours without use and when the app stops. Demo mode never reads your data folder or `.env`, and never calls Claude. Match and Reword give prepared answers (`src/resumebuilder/sample/answers.json`), but only while the text they were written for is unchanged. **Try a sample import** shows the review step with a prepared draft; the demo refuses anyone's own resume, and the Career Interview is off. To go back to your own data, run `Remove-Item Env:RESUMEBUILDER_DEMO` or open a new terminal.

Run this way, the demo is only on your own computer. The public one runs on Render, from the settings in `render.yaml`, and updates after each merge to `main` once the tests pass. [docs/demo-on-render.md](docs/demo-on-render.md) explains how to set it up and check it.

## Tests

```powershell
.\.venv\Scripts\python -m pytest
```

GitHub runs the same suite on Linux for every pull request and every push to `main` (`.github/workflows/tests.yml`).
