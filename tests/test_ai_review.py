"""Offline integration test of the evidence-linked review using a simulated model."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import workflow


class EvidenceReviewTests(unittest.TestCase):
    def test_bad_quotes_are_flagged_and_do_not_stop_review_or_apply_edit(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            for name, value in (("guidelines.txt", "Describe relevant experience."),
                                ("application.txt", "We run health programs."),
                                ("organization.txt", "We have experience.")):
                (base / name).write_text(value, encoding="utf-8")
            args = SimpleNamespace(guidelines=str(base / "guidelines.txt"), application=str(base / "application.txt"),
                                   organization=str(base / "organization.txt"), supporting=[], model=None, output=str(base / "out"), practice=True)
            bad_ref = [{"document": "application.txt", "page": 1, "quote": "fabricated quote"}]
            def run_model(command, **kwargs):
                title = json.loads(Path(command[command.index("--output-schema") + 1]).read_text())["title"]
                if title == "Criteria":
                    response = {"criteria": [{"category": "section", "requirement": "Experience", "references": [{"document": "guidelines.txt", "page": 1, "quote": "Describe relevant experience."}]}], "unknowns": []}
                elif title == "GuidelineDetails":
                    response = {"funding_opportunity": "Test", "application_deadline": "UNKNOWN", "document_date": "UNKNOWN"}
                elif title == "Assessments":
                    response = {"assessments": [{"requirement": "Experience", "status": "met", "explanation": "Supported", "references": bad_ref, "question": ""}]}
                else:
                    response = {"recommendations": [{"requirement": "Experience", "explanation": "Improve", "original_text": "We run health programs.", "replacement_text": "Unsupported claim.", "references": bad_ref}]}
                Path(command[command.index("--output-last-message") + 1]).write_text(json.dumps(response))
                return SimpleNamespace(returncode=0, stderr="")
            console = io.StringIO()
            with patch.object(workflow, "find_codex", return_value="codex"), \
                 patch.object(workflow.subprocess, "run", side_effect=run_model), \
                 patch.object(workflow, "ask_yes", side_effect=[True, True, True]), \
                 patch("builtins.input", side_effect=["", "", "", "", "", ""]), contextlib.redirect_stdout(console):
                workflow.run(args)
            report = json.loads((base / "out/review.json").read_text())
            self.assertEqual(report["initial_assessment"]["assessments"][0]["status"], "unclear")
            self.assertEqual(report["recommendations"][0]["decision"], "flagged for manual review")
            self.assertTrue(any(item["type"] == "assessment" and item["references"][0]["quote"] == "fabricated quote" for item in report["flagged_items"]))
            self.assertTrue(any(item["type"] == "suggestion" for item in report["flagged_items"]))
            self.assertEqual((base / "out/revised_application.txt").read_text(), "We run health programs.")
            self.assertIn("FLAGGED FOR FINAL REVIEW", console.getvalue())

    def test_browser_keeps_all_actions_and_flags_unverified_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            for name, content in (("guidelines.txt", "Describe experience."), ("application.txt", "We run programs.")):
                (base / name).write_text(content)
            args = SimpleNamespace(guidelines=str(base / "guidelines.txt"), application=str(base / "application.txt"), organization=None, supporting=[], model=None, output=str(base / "out"), browser=True)
            calls = []
            def run_model(command, **kwargs):
                title = json.loads(Path(command[command.index("--output-schema") + 1]).read_text())["title"]
                calls.append(title)
                ref = [{"document": "guidelines.txt", "page": 1, "quote": "Wrong quote"}]
                responses = {"Criteria": {"criteria": [{"category": "section", "requirement": "Experience", "references": ref}], "unknowns": []},
                             "GuidelineDetails": {"funding_opportunity": "Test", "application_deadline": "UNKNOWN", "document_date": "UNKNOWN"},
                             "Assessments": {"assessments": [{"requirement": "Experience", "status": "unclear", "explanation": "Needs detail", "references": [], "question": "What experience?"}]},
                             "BrowserFindings": {"recommendations": [{"requirement": "Experience", "explanation": "More information is needed.", "action": action, "original_text": "", "replacement_text": "", "references": ref} for action in ("Describe experience", "Confirm staff roles", "Check service area")]}}
                if title == "BrowserFindings":
                    responses[title]["recommendations"][0].update(original_text="Not in the application", replacement_text="Example text")
                Path(command[command.index("--output-last-message") + 1]).write_text(json.dumps(responses[title]))
                return SimpleNamespace(returncode=0, stderr="")
            with patch.object(workflow, "find_codex", return_value="codex"), patch.object(workflow.subprocess, "run", side_effect=run_model), patch.object(workflow, "ask_yes", return_value=True), contextlib.redirect_stdout(io.StringIO()):
                workflow.run(args)
            result = json.loads((base / "out/review.json").read_text())
            self.assertEqual([x["action"] for x in result["recommendations"]], ["Describe experience", "Confirm staff roles", "Check service area"])
            self.assertTrue(result["unverified_guideline_citations"])
            self.assertTrue(all("could not be verified" in x["evidence_notice"] for x in result["recommendations"]))
            self.assertEqual(result["recommendations"][0]["replacement_text"], "")
            self.assertIn("Suggested wording was omitted", result["recommendations"][0]["evidence_notice"])
            self.assertEqual(calls.count("BrowserFindings"), 1)
            self.assertNotIn("RecommendationCheck", calls)
            self.assertNotIn("PriorityRanking", calls)
    def test_assessment_retries_missing_and_keeps_unassessed_unclear(self):
        criteria = [SimpleNamespace(requirement=value) for value in ("One", "Two", "Three")]
        calls = []
        def request(batch):
            names = [item.requirement for item in batch]
            calls.append(names)
            if len(names) > 1:
                return [SimpleNamespace(requirement="One", status="met"),
                        SimpleNamespace(requirement="Unrequested", status="met")]
            if names == ["Two"]:
                return [SimpleNamespace(requirement="Two", status="unclear")]
            return [SimpleNamespace(requirement="Paraphrased", status="met")]
        with contextlib.redirect_stdout(io.StringIO()):
            results = workflow.assess_in_batches(criteria, request,
                lambda requirement: SimpleNamespace(requirement=requirement, status="unclear"))
        self.assertEqual([(item.requirement, item.status) for item in results],
                         [("One", "met"), ("Two", "unclear"), ("Three", "unclear")])
        self.assertEqual(calls, [["One", "Two", "Three"], ["Two"], ["Three"]])

    def test_declined_change_preserves_draft_and_reassesses(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            for name, value in (("guidelines.txt", "Describe relevant experience."),
                                ("application.txt", "We run health programs."),
                                ("organization.txt", "We have five years of experience.")):
                (base / name).write_text(value, encoding="utf-8")
            args = SimpleNamespace(guidelines=str(base / "guidelines.txt"), application=str(base / "application.txt"),
                                   organization=str(base / "organization.txt"), supporting=[], model=None, output=str(base / "out"), practice=True, test_deadline="December 31, 2026")
            refs = [{"document": "guidelines.txt", "page": 1, "quote": "Describe relevant experience."}]
            evidence = [{"document": "organization.txt", "page": 1, "quote": "five years of experience"}]
            assessments = []

            def run_model(command, **kwargs):
                schema = json.loads(Path(command[command.index("--output-schema") + 1]).read_text())
                title = schema["title"]
                if title == "Criteria":
                    response = {"criteria": [{"category": "section", "requirement": "Describe experience", "references": refs}], "unknowns": []}
                elif title == "GuidelineDetails":
                    response = {"funding_opportunity": "Test", "application_deadline": "UNKNOWN", "document_date": "UNKNOWN"}
                elif title == "Assessments":
                    assessments.append(True)
                    response = {"assessments": [{"requirement": "Describe experience", "status": "unclear", "explanation": "Needs detail", "references": [], "question": "What experience?"}]}
                else:
                    response = {"recommendations": [{"requirement": "Describe experience", "explanation": "Add source detail", "original_text": "We run health programs.", "replacement_text": "We have five years of experience.", "references": evidence}]}
                Path(command[command.index("--output-last-message") + 1]).write_text(json.dumps(response))
                return SimpleNamespace(returncode=0, stderr="")

            with patch.object(workflow, "find_codex", return_value="codex"), \
                 patch.object(workflow.subprocess, "run", side_effect=run_model), \
                 patch.object(workflow, "ask_yes", side_effect=[True, True, True, False, False]), \
                 patch("builtins.input", side_effect=["", "", "", "", "", ""]), \
                 contextlib.redirect_stdout(io.StringIO()):
                workflow.run(args)
            report = json.loads((base / "out/review.json").read_text())
            self.assertEqual(report["recommendations"][0]["decision"], "declined")
            self.assertEqual((base / "out/revised_application.txt").read_text(), "We run health programs.")
            self.assertEqual(len(assessments), 2)
            self.assertFalse(report["approval"]["approved"])
            self.assertIn("practice", report["review_mode"])
            self.assertIn("December 31, 2026 (hypothetical", report["confirmed_details"]["application_deadline"])

    def test_rejects_quotes_from_wrong_page(self):
        doc = workflow.Document("source.txt", ["First", "Second"], [])
        ref = SimpleNamespace(document="source.txt", page=1, quote="Second")
        with self.assertRaisesRegex(ValueError, "Invalid source reference"):
            workflow.check_references([SimpleNamespace(references=[ref])], [doc])
