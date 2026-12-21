import tempfile
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import workflow


class OfflineWorkflowStepsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name)
        cls.sources = {
            "guidelines.txt": "Applicants must describe their community program.",
            "application.txt": "Our community program provides meals.",
            "organization.txt": "We are a fictional community organization.",
        }
        for name, content in cls.sources.items():
            (root / name).write_text(content, encoding="utf-8")
        args = SimpleNamespace(guidelines=str(root / "guidelines.txt"),
            application=str(root / "application.txt"), organization=str(root / "organization.txt"),
            supporting=[], output=str(root / "output"), model=None, offline=True, yes=True)
        with patch("workflow.find_codex", side_effect=AssertionError("Codex called")), \
             patch("builtins.input", side_effect=AssertionError("Prompt called")):
            workflow.run(args)
        cls.report = json.loads((root / "output/review.json").read_text(encoding="utf-8"))
        cls.revised = (root / "output/revised_application.txt").read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_checklist_marks_synthetic_requirements_and_unknowns(self):
        criteria = self.report["criteria"]
        self.assertEqual(len(criteria["criteria"]), 1)
        self.assertIn("Synthetic", criteria["criteria"][0]["requirement"])
        self.assertTrue(criteria["unknowns"])
        self.assertIn("SYNTHETIC", self.report["notice"])

    def test_evidence_map_links_checklist_to_exact_source(self):
        references = self.report["criteria"]["criteria"][0]["references"]
        self.assertTrue(references)
        for ref in references:
            self.assertEqual(ref["document"], "guidelines.txt")
            self.assertEqual(ref["page"], 1)
            self.assertIn(ref["quote"], self.sources[ref["document"]])

    def test_initial_and_revised_assessments_cover_checklist_without_claiming_evidence(self):
        requirements = {item["requirement"] for item in self.report["criteria"]["criteria"]}
        for stage in ("initial_assessment", "revised_assessment"):
            assessments = self.report[stage]["assessments"]
            self.assertEqual({item["requirement"] for item in assessments}, requirements)
            for item in assessments:
                self.assertEqual(item["status"], "unclear")
                self.assertEqual(item["references"], [])
                self.assertTrue(item["question"])

    def test_recommendations_do_not_invent_changes_or_approve(self):
        self.assertEqual(self.report["recommendations"], [])
        self.assertEqual(self.revised, self.sources["application.txt"])
        self.assertFalse(self.report["approval"]["approved"])



class NewWorkflowTests(unittest.TestCase):
    def test_offline_yes_runs_without_codex_or_prompts(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("guidelines", "application", "organization"):
                (root / f"{name}.txt").write_text(f"Fictional {name} text.", encoding="utf-8")
            args = SimpleNamespace(guidelines=str(root / "guidelines.txt"),
                application=str(root / "application.txt"), organization=str(root / "organization.txt"),
                supporting=[], output=str(root / "output"), model=None, offline=True, yes=True)
            with patch("workflow.find_codex", side_effect=AssertionError("Codex called")), \
                 patch("builtins.input", side_effect=AssertionError("Prompt called")):
                workflow.run(args)
            report = json.loads((root / "output/review.json").read_text())
            self.assertIn("SYNTHETIC", report["notice"])
            self.assertFalse(report["approval"]["approved"])
            self.assertEqual(report["initial_assessment"]["assessments"][0]["status"], "unclear")
            self.assertEqual((root / "output/revised_application.txt").read_text(), "Fictional application text.")

    def test_finds_vscode_codex_when_not_on_path(self):
        with tempfile.TemporaryDirectory() as directory:
            cli = Path(directory) / '.vscode/extensions/openai.chatgpt-1/bin/macos-aarch64/codex'
            cli.parent.mkdir(parents=True)
            cli.write_text('')
            cli.chmod(0o755)
            with patch.dict('os.environ', {}, clear=True), patch.object(Path, 'home', return_value=Path(directory)), \
                 patch('workflow.shutil.which', return_value=None), patch('workflow.platform.system', return_value='Darwin'), \
                 patch('workflow.platform.machine', return_value='arm64'):
                self.assertEqual(workflow.find_codex(), str(cli))

    def test_passage_matching_allows_whitespace_but_rejects_ambiguity(self):
        self.assertEqual(workflow.unique_original_passage("A paragraph\nwraps here.", "A paragraph wraps here."), "A paragraph\nwraps here.")
        self.assertIsNone(workflow.unique_original_passage("One line. One line.", "One line."))
        self.assertIsNone(workflow.unique_original_passage("A different statement.", "A statement."))
        self.assertIsNone(workflow.unique_original_passage("anything", "  "))

    def test_only_unique_approved_passage_can_be_replaced(self):
        self.assertEqual(workflow.apply_recommendation('old text', 'old', 'new'), 'new text')
        for text, passage in [('old old', 'old'), ('different', 'old'), ('text', '')]:
            with self.assertRaises(ValueError):
                workflow.apply_recommendation(text, passage, 'new')

    def test_text_read_and_empty_detection(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source.txt'
            path.write_text('Evidence for a grant', encoding='utf-8')
            document = workflow.read_document(path)
            self.assertEqual(document.pages, ['Evidence for a grant'])
            workflow.require_readable([document])
            path.write_text('', encoding='utf-8')
            with self.assertRaises(ValueError):
                workflow.require_readable([workflow.read_document(path)])

    def test_scanned_pdf_page_stops_workflow(self):
        document = workflow.Document('scan.pdf', [''], [1])
        with self.assertRaisesRegex(ValueError, 'OCR'):
            workflow.require_readable([document])

    def test_source_reference_must_match_document_page_and_quote(self):
        doc = workflow.Document('proof.txt', ['An exact supporting quotation.'], [])
        item = SimpleNamespace(references=[SimpleNamespace(document='proof.txt', page=1, quote='exact supporting quotation')])
        workflow.check_references([item], [doc])
        item.references[0].quote = 'fabricated quotation'
        with self.assertRaises(ValueError):
            workflow.check_references([item], [doc])
        item.references[0].quote = 'exact supporting quotation'
        item.references[0].page = 2
        with self.assertRaises(ValueError):
            workflow.check_references([item], [doc])

    def test_revised_text_corrects_pdf_page_number_when_quote_matches(self):
        doc = workflow.Document('revised_application.txt', ['Page 2\nEvidence'], [])
        ref = SimpleNamespace(document=doc.name, page=2, quote='Evidence')
        workflow.check_references([SimpleNamespace(references=[ref])], [doc])
        self.assertEqual(ref.page, 1)

    def test_explicit_consent(self):
        with patch('builtins.input', side_effect=['invalid', 'no']):
            self.assertFalse(workflow.ask_yes('Send?'))


if __name__ == '__main__':
    unittest.main()
