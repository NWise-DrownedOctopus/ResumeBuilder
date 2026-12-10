# .docx is the only output format

Resumes are produced only as Word (.docx) documents, because applicant tracking systems parse .docx more reliably than PDF. Layouts are Word templates with placeholders that the app fills; templates are designed in Google Docs and downloaded as .docx. When a PDF is needed, the user opens the .docx in Google Docs and exports it there.

## Considered Options

- **PDF-first** (the usual choice for resume builders): rejected because of weaker applicant-tracking-system parsing.
- **Layouts built in code**: rejected because a template keeps the look editable in a word processor and identical to the output.
- **Built-in PDF export**: dropped. No free pure-Python tool converts .docx to PDF faithfully, so it would need either LibreOffice or Word installed, or a second layout (HTML printed by Playwright) kept in step with the .docx template. Manual export through Google Docs costs one extra step and none of that.
