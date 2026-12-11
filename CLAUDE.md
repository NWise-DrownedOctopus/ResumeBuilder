## Personal data stays out of the repo

This repo is public on GitHub. The user's career data (the Career Record and Resume JSON files, imported resumes, generated .docx files) must never be created inside the repo; the app reads data from a folder outside the project, set by configuration. The Claude API key lives in a `.env` file at the project root, which `.gitignore` excludes; never commit it. Test fixtures must use invented people, never the user's real details.

## Working a ticket

Tickets are the sub-issues of the v1 spec, issue #1; read the ticket and the spec before starting. Work one ticket per branch, `ticket-<number>-<slug>`, cut from an up-to-date `main`.

- **Test seams** (agreed in the spec): the application core, the `ResumeBuilder` class, tested against a temporary data folder with the invented-person fixture `tests/fixtures/jordan-avery.json`; generated .docx files are read back with python-docx. The AI boundary is faked in tests. The web layer gets smoke tests only.
- **Real-app check**: before committing, run `python -m resumebuilder` with `RESUMEBUILDER_DATA_DIR` pointing at a scratch folder outside the repo, and drive the changed pages with HTTP requests. Stop the server afterwards and confirm port 8000 is free.
- **Hand-off**: commit, run the two-axis code review, and commit fixes on top. Push, open the PR, and merge each only when the user asks.
- **PR description**: start with `Closes #<n>. Part of the v1 spec, #1.`, then four sections: "What this does" (from the user's side, in glossary terms), "Design choices for review" (decisions a reviewer might question, and known gaps), "Tests" (counts, and what the real-app check covered), and "Merge Danger". Merge Danger gives the **Door**: two-way if merging can be undone by reverting, one-way if not (such as deleting or rewriting data), with what a rollback would leave behind. It also gives the **Blast Radius**, one word, then what could break. Saved data is strictly validated, so a new field in a saved file makes that file fail to load in older code; say so when it applies.

## Agent skills

### Issue tracker

Issues live in GitHub Issues for NWise-DrownedOctopus/ResumeBuilder (via the `gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-role vocabulary: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.