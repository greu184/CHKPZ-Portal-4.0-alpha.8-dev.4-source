import unittest
from unittest.mock import patch
from app.bootstrap import prompt_password

class BootstrapPassword(unittest.TestCase):
    def test_retry_length_and_mismatch(self):
        good = "valid-password-123"
        with patch("app.bootstrap.getpass.getpass", side_effect=["short", "a"*257, good, "wrong", good, good]) as prompt:
            self.assertEqual(prompt_password(), good)
            self.assertEqual(prompt.call_count, 6)
    def test_cancel(self):
        with patch("app.bootstrap.getpass.getpass", side_effect=EOFError):
            with self.assertRaises(SystemExit):
                prompt_password()
