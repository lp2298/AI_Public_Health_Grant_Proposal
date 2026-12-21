"""End-to-end browser-mode review with fictional PDFs and a deterministic AI stub."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pymupdf
import workflow


class SyntheticEndToEndTest(unittest.TestCase):
    def test_fictional_pdf_review_from_cli_arguments_to_report(self):
        guideline_ref = {'document': 'guidelines.pdf', 'page': 1, 'quote': 'Describe the project and its proposed community health goals.'}
        application_ref = {'document': 'application.pdf', 'page': 1, 'quote': 'This synthetic proposal describes a community health project.'}
        def fake_codex(command, **kwargs):
            schema = json.loads(Path(command[command.index('--output-schema') + 1]).read_text())['title']
            values = {
                'Criteria': {'criteria': [{'category': 'section', 'requirement': 'Describe the project', 'references': [guideline_ref]}], 'unknowns': []},
                'GuidelineDetails': {'funding_opportunity': 'Synthetic grant', 'application_deadline': 'UNKNOWN', 'document_date': 'UNKNOWN'},
                'Assessments': {'assessments': [{'requirement': 'Describe the project', 'status': 'unclear', 'explanation': 'Applicant should confirm details.', 'references': [application_ref], 'question': 'Are project details complete?'}]},
                'BrowserFindings': {'recommendations': [{'requirement': 'Describe the project', 'explanation': 'The synthetic project needs confirmation.', 'action': 'Confirm the project details.', 'original_text': '', 'replacement_text': '', 'references': [guideline_ref, application_ref]}]},
            }
            Path(command[command.index('--output-last-message') + 1]).write_text(json.dumps(values[schema]))
            return SimpleNamespace(returncode=0, stderr='')
        with tempfile.TemporaryDirectory() as directory:
            guideline = Path(directory) / guideline_ref['document']
            application = Path(directory) / application_ref['document']
            for path, text in ((guideline, guideline_ref['quote']), (application, application_ref['quote'])):
                with pymupdf.open() as pdf:
                    page = pdf.new_page()
                    page.insert_text((72, 72), text)
                    pdf.save(path)
            argv = ['workflow.py', '--browser', '--guidelines', str(guideline), '--application', str(application), '--output', directory]
            with patch.object(sys, 'argv', argv), patch.object(workflow, 'find_codex', return_value='codex'), patch.object(workflow.subprocess, 'run', side_effect=fake_codex), patch('builtins.input', return_value='yes'), contextlib.redirect_stdout(io.StringIO()):
                workflow.main()
            report = json.loads((Path(directory) / 'review.json').read_text())
            self.assertEqual(report['review_mode'], 'browser')
            self.assertEqual(report['recommendations'][0]['action'], 'Confirm the project details.')
            self.assertEqual(len(report['recommendations'][0]['references']), 2)
            self.assertEqual(report['excluded_recommendations'], [])


if __name__ == '__main__':
    unittest.main()
