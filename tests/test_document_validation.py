import tempfile
import zipfile
import unittest
from pathlib import Path

import pymupdf
import workflow


class TestDocumentValidation(unittest.TestCase):
    def test_extracts_text_from_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'application.pdf'
            pdf = pymupdf.open()
            pdf.new_page().insert_text((72, 72), 'A complete fictional grant application with sufficient text.')
            pdf.save(path)
            pdf.close()
            document = workflow.read_document(path)
            self.assertIn('fictional grant application', document.pages[0])
            self.assertEqual(document.scanned_pages, [])
            workflow.require_readable([document])

    def test_flags_image_only_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scan.pdf'
            pdf = pymupdf.open()
            pdf.new_page()
            pdf.save(path)
            pdf.close()
            document = workflow.read_document(path)
            self.assertEqual(document.scanned_pages, [1])
            with self.assertRaisesRegex(ValueError, 'OCR'):
                workflow.require_readable([document])

    def test_docx_extracts_paragraphs_and_tables(self):
        xml = b'''<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Project summary</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>Budget $50,000</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>'''
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'draft.docx'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('word/document.xml', xml)
            doc = workflow.read_document(path)
            self.assertIn('Project summary\nBudget $50,000', doc.pages[0])
            workflow.require_readable([doc])

    def test_json_validates_and_extracts_unicode_content(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'guidelines.json'
            path.write_text('{"requirement": "Résumé required"}', encoding='utf-8')
            doc = workflow.read_document(path)
            self.assertIn('Résumé required', doc.pages[0])
            path.write_text('{broken', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Invalid UTF-8 JSON'):
                workflow.read_document(path)

    def test_invalid_docx_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'broken.docx'
            path.write_bytes(b'not a docx')
            with self.assertRaisesRegex(ValueError, 'Invalid or unreadable DOCX'):
                workflow.read_document(path)

    def test_rejects_unsupported_input(self):
        with self.assertRaisesRegex(ValueError, 'Unsupported file type'):
            workflow.read_document(Path('application.rtf'))
