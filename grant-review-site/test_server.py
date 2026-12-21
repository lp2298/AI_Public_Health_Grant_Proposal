import base64
import importlib.util
from pathlib import Path
import tempfile
import socket
import time
import unittest
from unittest.mock import patch, MagicMock

spec = importlib.util.spec_from_file_location('review_server', Path(__file__).with_name('server.py'))
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

class WorkflowBridgeTest(unittest.TestCase):
    def test_interactive_workflow_and_report(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / 'workflow.py'
            script.write_text('import argparse, json, pathlib\np=argparse.ArgumentParser()\nfor x in ("guidelines", "application", "organization", "output"): p.add_argument("--"+x)\na=p.parse_args()\nprint("Consent?", flush=True)\nanswer=input()\nout=pathlib.Path(a.output); out.mkdir()\n(out/"review.json").write_text(json.dumps({"answer":answer}))\n')
            old = server.WORKFLOW
            server.WORKFLOW = script
            try:
                files = {key: {'name': key + '.txt', 'data': base64.b64encode(b'content').decode()} for key in ('guidelines', 'application', 'organization')}
                job = server.Job(files)
                deadline = time.monotonic() + 5
                while 'Consent?' not in job.log and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertIn('Consent?', job.log)
                import os
                os.write(job.master, b'yes\n')
                job.process.wait(timeout=5)
                self.assertEqual(job.process.returncode, 0)
                self.assertIn('"answer": "yes"', (job.output / 'review.json').read_text())
                job.tmp.cleanup()
            finally:
                server.WORKFLOW = old

    def test_review_can_start_without_organization(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / 'workflow.py'
            script.write_text('import argparse\np=argparse.ArgumentParser()\nfor x in ("guidelines", "application", "organization", "output"): p.add_argument("--"+x)\na=p.parse_args()\nprint("organization=" + str(a.organization), flush=True)\n')
            files = {key: {'name': key + '.txt', 'data': base64.b64encode(b'content').decode()} for key in ('guidelines', 'application')}
            with patch.object(server, 'WORKFLOW', script):
                job = server.Job(files)
                job.process.wait(timeout=5)
                deadline = time.monotonic() + 5
                while 'organization=None' not in job.log and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertEqual(job.process.returncode, 0)
                self.assertIn('organization=None', job.log)
                job.tmp.cleanup()

    def test_website_extracts_text_and_rejects_private_addresses(self):
        response = MagicMock()
        response.status = 200
        response.read.return_value = b'<h1>Guidelines</h1><script>ignore()</script><p>Application requirements</p>'
        response.headers.get_content_type.return_value = 'text/html'
        response.headers.get_content_charset.return_value = 'utf-8'
        connection = MagicMock()
        connection.getresponse.return_value = response
        address = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))]
        with patch.object(server.socket, 'getaddrinfo', return_value=address), patch.object(server.socket, 'create_connection'), patch.object(server.ssl, 'create_default_context'), patch.object(server.http.client, 'HTTPConnection', return_value=connection):
            suffix, data = server.fetch_website('https://example.com/guidelines')
        self.assertEqual(suffix, '.txt')
        self.assertIn(b'Application requirements', data)
        self.assertNotIn(b'ignore()', data)
        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 80))]
        with patch.object(server.socket, 'getaddrinfo', return_value=private):
            with self.assertRaisesRegex(ValueError, 'public internet'):
                server.fetch_website('http://localhost/')

if __name__ == '__main__': unittest.main()
