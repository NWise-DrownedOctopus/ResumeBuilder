# ResumeBuilder

A personal tool for tailoring resumes: keep one complete **Career Record**, and draw a tailored **Resume** from it for each **Job Posting**, output as a Word (.docx) document. Terms are defined in [GLOSSARY.md](GLOSSARY.md).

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

On first run the app creates the folder and an empty `career-record.json`. Until Import and the Career Interview exist, fill it in by editing that file; the app lists any problems in plain language when it loads. See `tests/fixtures/jordan-avery.json` for a complete example with an invented person.

## Tests

```powershell
.\.venv\Scripts\python -m pytest
```
