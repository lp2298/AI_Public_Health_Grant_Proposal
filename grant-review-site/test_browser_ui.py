"""Exercise the real browser interface using synthetic recommendations; no AI calls."""
import http.server
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest


class BrowserInteractionTests(unittest.TestCase):
    def test_accept_decline_edit_and_download(self):
        chrome = (os.environ.get('CHROME_BIN') or shutil.which('google-chrome')
                  or shutil.which('chromium') or shutil.which('chromium-browser'))
        mac_chrome = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
        if not chrome and mac_chrome.is_file():
            chrome = str(mac_chrome)
        if not chrome:
            self.fail('Chrome or Chromium is required for the browser interaction test.')
        page = Path(__file__).with_name('dist').joinpath('index.html').read_text()
        # Supply a local token and prevent startup reconnect from contacting an AI service.
        page = page.replace('__SERVER_TOKEN__', 'browser-test-token')
        stub = '<script>window.fetch=async()=>({ok:true,json:async()=>({id:null})});window.prompt=()=>"";</script>'
        page = page.replace('<script>\nconst example=', stub + '<script>\nconst example=', 1)
        harness = r'''<script>
(async () => {
  try {
    const findings = {recommendations: [
      {requirement:'Budget: Provide a budget', original_text:'Budget draft', replacement_text:'', action:'Original action', explanation:'Budget needs work.'},
      {requirement:'Timeline: Provide a timeline', original_text:'Timeline draft', replacement_text:'', action:'Declined action', explanation:'Timeline needs work.'}
    ]};
    const input = document.getElementById('file');
    const files = new DataTransfer();
    files.items.add(new File([JSON.stringify(findings)], 'review.json', {type:'application/json'}));
    input.files = files.files;
    await input.onchange({target:input});
    const assert = (value, message) => {if (!value) throw new Error(message)};
    assert(document.getElementById('progress').textContent === 'ITEM 1 OF 2', 'first item not shown');
    document.getElementById('editButton').click();
    assert(!document.getElementById('chatPanel').classList.contains('hidden'), 'edit panel did not open');
    document.getElementById('editedText').value = 'Edited budget action';
    document.querySelector('[data-decision="accept"]').click();
    assert(document.getElementById('progress').textContent === 'ITEM 2 OF 2', 'second item not shown');
    document.querySelector('[data-decision="decline"]').click();
    const checklist = document.getElementById('list').textContent;
    assert(checklist.includes('Edited budget action'), 'accepted edit missing');
    assert(!checklist.includes('Declined action'), 'declined item appears in checklist');
    let downloaded;
    URL.createObjectURL = blob => { downloaded = blob; return 'blob:test'; };
    URL.revokeObjectURL = () => {};
    HTMLAnchorElement.prototype.click = function () {};
    document.getElementById('download').click();
    assert(downloaded, 'download not created');
    const markdown = await downloaded.text();
    assert(markdown.includes('Edited budget action'), 'download lacks accepted edit');
    assert(!markdown.includes('Declined action'), 'download contains declined action');
    document.body.dataset.testResult = 'PASS';
  } catch (error) { document.body.dataset.testResult = 'FAIL: ' + error.message; }
})();
</script>'''
        page = page.replace('</body>', harness + '</body>')
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = page.encode()
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *args):
                pass
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory(prefix='grant-browser-test-') as profile:
                result = subprocess.run([chrome, '--headless', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage', f'--user-data-dir={profile}', '--dump-dom', '--virtual-time-budget=5000', f'http://127.0.0.1:{server.server_port}/'], capture_output=True, text=True, timeout=30)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])
        self.assertIn('data-test-result="PASS"', result.stdout, 'Browser interaction failed; inspect the test-result attribute in the rendered page.')


if __name__ == '__main__':
    unittest.main()
