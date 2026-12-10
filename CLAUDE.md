## Personal data stays out of the repo

This repo is public on GitHub. The user's career data (the Career Record and Resume JSON files, imported resumes, generated .docx files) must never be created inside the repo; the app reads data from a folder outside the project, set by configuration. The Claude API key lives in a `.env` file at the project root, which `.gitignore` excludes; never commit it. Test fixtures must use invented people, never the user's real details.

## Agent skills

### Issue tracker

Issues live in GitHub Issues for NWise-DrownedOctopus/ResumeBuilder (via the `gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-role vocabulary: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.