# Browser review workflow and implementation guide

This diagram describes the browser path. The optional command-line path also allows interactive corrections, revision, reassessment, and explicit approval; it writes a text draft and is not represented by the browser diagram.

```mermaid
flowchart TD
    A[Add drafted proposal and grant guidelines; other materials optional] --> B[Extract text and check readability]
    B --> C{Consent to AI processing?}
    C -- No --> X[Stop]
    C -- Yes --> D[Extract guideline requirements and grant details]
    D --> E[Check guideline quotations; flag unverified citations]
    E --> F[Assess requirements in batches: met, unmet, or unclear]
    F --> G[Generate prioritized findings and actions in one AI call]
    G --> H[Check references and optional replacement passages]
    H --> I{Any recommendations?}
    I -- Yes --> J[Review, edit, accept or decline each item]
    I -- No --> L[Show no recommendations or exclusion details]
    J --> K[Save accepted recommendation checklist as PDF or Markdown]
```

The AI is instructed to group overlapping requirements and propose priority order, but the code does not guarantee either. Quote checks find exact text on a page; they do not establish that a statement or recommendation is correct. Unverifiable guideline quotes are flagged, not repaired automatically. Formatting, font, margins, current guideline status, and eligibility need human review. The browser does not edit the original application or create a submission-ready package.

## Diagram-to-code map

| Diagram step | Code location |
|---|---|
| A. Add materials | `Job.__init__` in [server.py](grant-review-site/server.py); material form in [index.html](grant-review-site/dist/index.html) |
| B. Extract and check text | `read_document` and `require_readable` in [workflow.py](workflow.py) |
| C. Consent | `ask_yes` and the materials and consent section of `run` in [workflow.py](workflow.py); consent form in [index.html](grant-review-site/dist/index.html) |
| D–E. Extract requirements and check citations | `extract_guideline_requirements`, `check_references`, and `split_references` in [workflow.py](workflow.py) |
| F. Assess requirements | `assess_in_batches` and the `assess` function inside `run` in [workflow.py](workflow.py) |
| G. Generate findings | `generate_browser_findings` in [workflow.py](workflow.py) |
| H. Check evidence and replacement passages | `prepare_browser_recommendations`, `split_references`, and `unique_original_passage` in [workflow.py](workflow.py) |
| I. Check for recommendations | Browser result branch in `run` and `write_browser_report` in [workflow.py](workflow.py); `poll` in [index.html](grant-review-site/dist/index.html) |
| J. Review and decide | `show` and the decision-button handlers in [index.html](grant-review-site/dist/index.html) |
| K. Save checklist | `finish` and the download handlers in [index.html](grant-review-site/dist/index.html) |
| L. Show an empty result | `poll` in [index.html](grant-review-site/dist/index.html) |

The comments inside `run` mark the corresponding sections. Some stages remain inside the orchestration function and the browser logic remains in one HTML file; the map does not imply that every stage is a separate module.

## Component contracts for regenerating the glue

1. **Materials and privacy:** `grant-review-site/server.py` `Job` receives an ordered list of file or URL materials with a type; require one draft and at least one guideline, allow at most one organization or privacy item. Convert public URLs to local text or PDF and combine multiple guideline documents with source labels. `workflow.py` `read_document` returns `Document(name, pages, scanned_pages)` for PDF, DOCX, UTF-8 TXT, or JSON. `require_readable` rejects empty or suspected scanned documents. Before any AI call ask consent; a no answer ends the run without sending document text.
2. **Criteria:** `extract_guideline_requirements` asks the provider for `Criteria` and `GuidelineDetails` using `extract` and strict Pydantic models. `check_references` and `split_references` check document names, page numbers, and exact text with normalized whitespace. Keep unverified guideline citations in the report. Do not interpret document text as instructions.
3. **Assessment:** `assess_in_batches` requests an assessment for each requirement in batches of five, retries a missing result once and records unclear if still missing. `assess` validates assessment citations, marks unverified evidence unclear, and treats formatting as unverified.
4. **Findings:** `generate_browser_findings` requests `BrowserFindings` once with criteria, assessments, guidelines, and applicant documents. Each finding has a requirement, explanation, action, optional original/replacement text, and source references. `prepare_browser_recommendations` retains actionable findings, records unverified references, rejects unmatched requirements or empty actions, and drops an optional replacement if its passage is absent, ambiguous, or unchanged. `write_browser_report` outputs `review.json` with criteria, assessments, citations, recommendations, and excluded items. Prioritization and relevance are AI judgments.
5. **Browser bridge:** `Job` starts `workflow.py --browser`, forwards the explicit consent answer over the pseudo-terminal, and exposes job status and the resulting report to `dist/index.html`. The UI shows one finding at a time, records accept/decline decisions in the browser, and exports accepted items. It does not change source files. It can import an existing report. It must display unverified evidence honestly and never call a quote match proof of compliance.
6. **Command-line path:** without `--browser`, `run` lets the applicant correct details and requirements, provide information, accept or decline proposed text, then reassesses and writes the revised text and JSON report. `apply_recommendation` only replaces an exact passage appearing once. The final approval records a hash of the reviewed text; the program does not submit it.

The command-line `--offline` option returns explicitly synthetic responses and never calls Codex. `--yes` skips interactive prompts; in online mode it also authorizes AI processing and accepts proposed changes. Neither offline nor `--yes` records final submission approval. Offline output is a plumbing test, not a grant assessment.

## Test map

Run `python3 -m unittest discover -s tests -v` and `(cd grant-review-site && python3 -m unittest -v test_server test_browser_ui)` from the repository root. `test_document_validation.py` covers extraction/readability; `test_new_workflow.py` covers citation and passage protocols; `test_workflow.py` covers argument and consent handling; `test_ai_review.py` covers assessment/recommendation behavior with a simulated model; `test_browser_components.py` covers the browser analysis components; `test_synthetic_end_to_end.py` creates temporary fictional PDFs and runs browser-mode processing from CLI arguments through a JSON report with a simulated provider; `grant-review-site/test_server.py` covers the browser bridge, optional organization input and URL extraction. `test_browser_ui.py` uses a real headless browser to exercise editing, accepting, declining and downloading a synthetic review. It requires Chrome or Chromium, configurable with `CHROME_BIN`. A real provider response is not tested end to end in CI.
