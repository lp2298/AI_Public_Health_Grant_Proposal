# Workflow implementation contract

This document describes the current implementation in `workflow.py` and its relationship to `AI-Assisted Grant Proposal Workflow.png`. It is a guide to reconstructing `run()` and preserving behavior, not a claim that the prototype produces a submission-ready package. The stage functions contain the authoritative prompts and validation rules.

## Entry point and inputs

`main()` parses required `--guidelines`, `--application`, and `--organization` paths; optional `--supporting` paths (zero or more), `--output` (default `output/workflow`), `--model` (default `None`), and boolean `--offline` and `--yes`. It calls `run(args)`, and reports `OSError`, `ValueError`, and `RuntimeError` as `Workflow stopped: ...` with exit status 1. A user declining a prompt stops normally without generating later outputs.

Inputs are UTF-8 TXT or text-extractable PDF. `Document` contains `name`, `pages` (one string per page), and `scanned_pages` (one-based). Its `text` property adds one-based page markers. `read_document` and `require_readable` reject unsupported, empty, protected, or potentially scanned inputs; PDF pages with fewer than 30 extracted characters are flagged. Input basenames must be unique so citations identify sources unambiguously. `applicants` is a mutable list with the original application at index 0, organization at index 1, then supporting documents.

## Glue sequence

The following is the complete orchestration contract; names refer to functions in `workflow.py`. Pass the same model classes from one `build_models()` call throughout the run.

```python
Criteria, GuidelineDetails, Assessments, Recommendations = build_models()
inputs = load_and_authorize(args)
if inputs is None:
    return
guidelines, application, applicants, offline, yes = inputs

def request(schema, instruction, payload):
    return extract(schema, instruction, payload,
                   offline=offline, guidelines=guidelines, model=args.model)

checklist = build_checklist(request, Criteria, GuidelineDetails, guidelines, yes)
if checklist is None:
    return
criteria, verified_details = checklist
assessment = map_and_assess(request, Assessments, criteria, guidelines,
                            applicants, offline, yes)
proposals = generate_recommendations(request, Recommendations, criteria,
                                     assessment, applicants)
revised, decisions = review_recommendations(proposals, criteria, application, yes)
finalize_output(args, request, Assessments, criteria, guidelines, applicants,
                revised, decisions, verified_details, assessment, offline, yes)
```

Do not copy `applicants` between stages: additional evidence is appended during assessment, and finalization replaces index 0 with the revised text before reassessing it. Keep the original `application` separately for proposal review. Do not call the provider before authorization or continue after a declined authorization or checklist confirmation.

## Stage responsibilities and contracts

1. **Input and extraction (diagram 1, 1A):** `load_and_authorize(args)` reads and validates documents, displays the privacy message, and obtains online processing consent unless `--yes` is set. Offline mode makes no provider request and skips provider consent. It returns `(guidelines, application, applicants, offline, yes)` or `None` when consent is declined.
2. **Structured criteria, guideline verification, checklist (1B, 1C, 2):** `build_models()` returns four Pydantic model classes with forbidden extra fields. `build_checklist(request, Criteria, GuidelineDetails, guidelines, yes)` extracts criteria and details, validates criteria and citations, and prompts the user to correct or confirm details and confirm the checklist. It returns `(criteria, verified_details)` or `None` if confirmation is declined. `verified_details` has `funding_opportunity`, `application_deadline`, and `document_date` string keys. The criteria model contains a nonempty `criteria` list and `unknowns` list. Each criterion has `category`, `requirement`, and `references`; category is one of `section`, `question`, `eligibility`, `deadline`, `attachment`, `formatting`, `budget`, `evaluation`, or `other`.
3. **Evidence mapping and assessment (3–4):** These diagram stages are currently combined. `map_and_assess` calls `assess`, displays results, and allows additional TXT/PDF evidence to be added, with online consent for each added document. It repeats until no further file is supplied, then returns the last `Assessments` model. Each assessment has `requirement`, `status` (`met`, `unmet`, or `unclear`), `explanation`, `references`, and `question`. Assessments must cover the checklist exactly. Met/unmet requires references and is downgraded to unclear if applicant evidence is not cited; formatting is always unclear because extracted text cannot verify layout. The assessment references in the report are the current evidence map; there is no separate evidence-map artifact.
4. **Recommendations (5):** `generate_recommendations` requests and validates a `Recommendations` model against the applicant documents. Each proposal includes `requirement`, `explanation`, `original_text`, `replacement_text`, and `references`. No formatting text replacement or unsupported fact should be proposed.
5. **Human review (6):** `review_recommendations` checks each proposal names a checklist requirement and has evidence, asks whether to accept it and permits an alternative replacement. `apply_recommendation` only changes a nonempty passage occurring exactly once in the current text. Returns `(revised, decisions)`; each decision includes the proposal fields plus `decision` (`accepted`, `declined`, or `not applied`) and `applied_text` (or null). The original document is not modified.
6. **Reassessment, final review, output (7–8):** `finalize_output` replaces `applicants[0]` with a one-page `Document` named `revised_application.txt`, reassesses it, creates the output directory, and overwrites the two files below. It prints the decisions and unresolved items before asking for final approval. Online interactive approval records the UTC timestamp and SHA-256 of the written draft; otherwise approval stays false. It does not submit the application or create a formatted PDF/DOCX.

References have `document`, one-based `page`, and verbatim `quote`. `check_references` matches whitespace-normalized quotes to actual pages and rejects missing sources or quotes. For the one-page revised text only, a uniquely matching quote may correct a copied PDF page number to page 1. A matching quote does not prove that the cited evidence supports the claim.

## Provider and non-interactive behavior

`extract` takes a schema class, instruction and JSON-serializable payload. Online, it runs `codex exec` with a temporary output schema, read-only sandbox, ephemeral session, no Git-repository requirement, and a 300-second timeout. It validates the returned JSON against the schema. The prompt treats document text as untrusted, requests citations, and prohibits tools, file changes, and invented facts. `CODEX_CLI_PATH`, PATH, or a supported local VS Code extension may supply the executable. Online use sends text to the configured provider.

Offline mode never locates or calls Codex. It returns schema-valid synthetic data: one explicitly synthetic criterion with an actual guideline quote, unknown guideline details, an unclear assessment without evidence, and no recommendations. This tests plumbing, not grant-review quality. `--yes` skips all prompts, keeps extracted details, adds no extra evidence, and accepts proposed changes; online it also authorizes sending input to Codex. Neither `--yes` nor offline mode records final submission approval. Offline without `--yes` still asks the applicable verification and evidence prompts.

## Outputs

* `revised_application.txt`: UTF-8 plain text, initially the application pages joined by blank lines, with accepted unique replacements applied.
* `review.json`: `verified_guideline_details`, `criteria`, `initial_assessment`, `revised_assessment`, `recommendations`, `approval` (`approved`, `timestamp_utc`, `draft_sha256`), and `notice`. Initial and revised assessments retain their own references. Offline notice identifies synthetic output. Both files may contain sensitive input text and are overwritten on subsequent runs.

The report is preliminary: a person must verify guidelines, evidence, unresolved requirements, layout, and the final submission. Approval is tied to the exact draft bytes at the time of approval; later changes invalidate the recorded hash.

## Verification

Install the exact direct dependencies in `requirements.txt`, then run:

```sh
python3 -m unittest discover -s tests -v
```

GitHub Actions runs this discovery command across all three test files. Offline tests check checklist references, both assessments, unchanged draft and empty recommendations, no recorded approval, and no calls to Codex or `input` with `--offline --yes`. For an end-to-end manual run, use the sample command in `README.md` with `--offline --yes`. Use a temporary `--output` when results must not overwrite existing files.
