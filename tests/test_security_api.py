import os
import subprocess
import sys
import unittest
from pathlib import Path


class SecurityApiTest(unittest.TestCase):
    def test_isolated_http_scenario(self):
        root=Path(__file__).resolve().parents[1]
        result=subprocess.run([sys.executable,'-m','tests.security_api_scenario'],cwd=root,capture_output=True,text=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
