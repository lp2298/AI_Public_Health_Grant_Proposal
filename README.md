# AI-assisted grant proposal review

This project compares a drafted grant application with supplied funder guidelines, identifies potential gaps, and presents recommendations for an applicant to review. The browser version accepts PDF, DOCX, TXT, JSON, and public website links. A drafted proposal and guidelines are required; organization information and other materials are optional. The tool does not submit or automatically modify the application.

## Setup

Requires Python 3.14, the Codex CLI installed and signed in, and network access to the configured AI provider. From this repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python grant-review-site/server.py
```

Open `http://127.0.0.1:8765/` and upload materials or enter public links. Review the consent prompt before text is sent to the AI provider. Review the resulting suggestions, then accept or decline each item and download the checklist. The server command starts the full browser workflow; the user completes the input and consent prompts in the browser. Stop the server with Ctrl+C. AI calls may use account usage and take several minutes.

Alternatively, run the interactive command-line version with your own local materials:

```bash
python workflow.py --guidelines "path/to/guidelines.pdf" --application "path/to/application.pdf"
```

Organization and `--supporting` files are optional. Add `--practice` for a hypothetical exercise; it disables submission approval. The command-line version writes `output/workflow/review.json` and `revised_application.txt`, replacing existing files there.

For an offline plumbing test, add `--offline --yes` to the command. It uses synthetic responses, makes no Codex calls, and does not perform a real grant review or approve a submission. The inputs must still be readable. `--yes` skips prompts; without `--offline`, it also authorizes sending the documents to the configured provider and accepts proposed changes, so use it only when you intend those actions. It never records final submission approval.

## Tests and workflow

The [Mermaid wire diagram and component instructions](WORKFLOW.md) describe the implemented workflow. Run all repository tests with:

```bash
python -m unittest discover -s tests -v && (cd grant-review-site && python -m unittest -v test_server test_browser_ui)
```

Tests use fictional data and simulated AI responses; they do not make AI calls. The synthetic end-to-end test creates temporary PDFs and produces a browser-mode report. The browser interaction test requires Chrome or Chromium (or set `CHROME_BIN` to its executable path) and runs headlessly. There are currently no expected-failure (`xfail`) tests. GitHub Actions runs both suites on push, pull request, schedule, or manual dispatch.

## Online testing and improvements

The workflow has been tested online end to end with Codex and sample grant materials. The earlier version was slow and used substantial Codex usage because it made many separate AI calls. Some earlier runs produced recommendations that were not useful, while others returned none.

The workflow was then simplified to make fewer AI calls. Organizational information became optional, the separate AI recommendation check was removed, and recommendations were changed to emphasize actionable advice, with suggested wording when useful. The workflow checks whether cited quotations appear in the supplied documents and flags quotations it cannot verify.

Possible improvements include testing the workflow with a small set of reviewed examples to assess recommendation relevance and consistency, reducing reliance on exact requirement wording when matching findings, and including the reason and supporting evidence for each recommendation in the downloaded checklist.

## Limits

The AI can miss requirements or provide irrelevant recommendations. Exact quotation matches do not establish that an interpretation is correct. Verify the official current guidelines and review all outputs. PDF pages with little extracted text may require external OCR. Font, margins, layout and formatting require manual review. A generated checklist or revised text is not a submission-ready application. URLs requiring login or JavaScript may not extract correctly. Output files can contain sensitive text; `output/` is ignored by Git.
