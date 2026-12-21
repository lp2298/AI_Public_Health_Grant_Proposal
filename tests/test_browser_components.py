"""Focused contracts for browser review components; no provider calls."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import workflow


class Model(SimpleNamespace):
    def model_dump(self):
        return vars(self)


class BrowserComponentTests(unittest.TestCase):
    def test_extract_requirements_flags_invented_quote(self):
        guideline = workflow.Document('guide.txt', ['Describe the budget.'], [])
        ref = Model(document='guide.txt', page=1, quote='Not in the guideline')
        criterion = Model(requirement='Budget', category='budget', references=[ref])
        criteria = Model(criteria=[criterion], unknowns=[])
        details = Model(funding_opportunity='Example', application_deadline='UNKNOWN', document_date='UNKNOWN')
        calls = []
        def extract(schema, instruction, payload):
            calls.append(schema)
            return criteria if schema == 'criteria' else details
        found, returned_details, invalid = workflow.extract_guideline_requirements(extract, 'criteria', 'details', guideline)
        self.assertIs(found, criteria)
        self.assertIs(returned_details, details)
        self.assertEqual(invalid[0]['requirement'], 'Budget')
        self.assertEqual(calls, ['criteria', 'details'])

    def test_findings_call_contains_guideline_and_application(self):
        guideline = workflow.Document('guide.txt', ['Describe the budget.'], [])
        application = workflow.Document('draft.txt', ['Budget pending.'], [])
        captured = []
        def extract(schema, instruction, payload):
            captured.append((schema, instruction, payload))
            return 'result'
        result = workflow.generate_browser_findings(extract, 'findings', Model(criteria=[]), Model(assessments=[]), guideline, [application])
        self.assertEqual(result, 'result')
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0][2]['guidelines'][0]['name'], 'guide.txt')
        self.assertEqual(captured[0][2]['documents'][0]['name'], 'draft.txt')

    def test_prepare_recommendations_preserves_action_and_warning(self):
        guideline = workflow.Document('guide.txt', ['Describe the budget.'], [])
        application = workflow.Document('draft.txt', ['Budget pending.'], [])
        ref = Model(document='guide.txt', page=1, quote='Describe the budget.')
        finding = Model(requirement='Budget', explanation='Budget pending.', action='Complete the budget.', original_text='', replacement_text='', references=[ref])
        criteria = Model(criteria=[Model(requirement='Budget')])
        recommendations, excluded = workflow.prepare_browser_recommendations(Model(recommendations=[finding]), criteria, [{'requirement': 'Budget'}], guideline, [application], application)
        self.assertEqual(excluded, [])
        self.assertIn('could not be verified', recommendations[0]['evidence_notice'])
        self.assertEqual(recommendations[0]['action'], 'Complete the budget.')

    def test_prepare_recommendations_omits_ambiguous_replacement_but_keeps_action(self):
        guideline = workflow.Document('guide.txt', ['Describe the budget.'], [])
        application = workflow.Document('draft.txt', ['Budget pending. Budget pending.'], [])
        ref = Model(document='guide.txt', page=1, quote='Describe the budget.')
        finding = Model(requirement='Budget', explanation='Budget pending.', action='Complete the budget.', original_text='Budget pending.', replacement_text='A completed budget.', references=[ref])
        criteria = Model(criteria=[Model(requirement='Budget')])
        recommendations, excluded = workflow.prepare_browser_recommendations(Model(recommendations=[finding]), criteria, [], guideline, [application], application)
        self.assertEqual(excluded, [])
        self.assertEqual(recommendations[0]['action'], 'Complete the budget.')
        self.assertEqual(recommendations[0]['replacement_text'], '')
        self.assertIn('ambiguous', recommendations[0]['evidence_notice'])

    def test_write_report_preserves_recommendation_and_exclusions(self):
        recommendations = [{'action': 'Complete the budget.'}]
        excluded = [{'reason': 'Unrecognized requirement.'}]
        with tempfile.TemporaryDirectory() as directory:
            workflow.write_browser_report(directory, {}, Model(criteria=[]), Model(assessments=[]), [], recommendations, excluded)
            report = json.loads((Path(directory) / 'review.json').read_text())
            self.assertEqual(report['recommendations'][0]['action'], 'Complete the budget.')
            self.assertEqual(report['excluded_recommendations'][0]['reason'], 'Unrecognized requirement.')


if __name__ == '__main__':
    unittest.main()
