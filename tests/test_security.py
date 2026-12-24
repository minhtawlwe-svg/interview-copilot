import io
import unittest
import warnings
from unittest.mock import patch
from urllib.request import Request
from credential_security import load_api_keys, parse_keys, validate_relay_url, NoRedirect, prompt_secret

class SecurityTests(unittest.TestCase):
    def test_dedup_and_placeholder(self):
        self.assertEqual(parse_keys(["dummy-a, dummy-b dummy-a", "PASTE_YOUR_KEY_HERE"]), ["dummy-a", "dummy-b"])

    def test_legacy_file_requires_opt_in(self):
        with patch("credential_security.Path") as path:
            path.return_value.is_file.return_value = True
            path.return_value.read_text.return_value = "dummy-file\n# comment\n"
            self.assertEqual(load_api_keys({"GEMINI_API_KEY":"dummy-env"}, "keys.txt"), ["dummy-env"])
            path.assert_not_called()
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                self.assertEqual(load_api_keys({"ALLOW_PLAINTEXT_KEYS":"1"}, "keys.txt"), ["dummy-file"])

    def test_relay_validates_https_and_disallows_redirect(self):
        self.assertEqual(validate_relay_url("https://example.test/api/ask"), "https://example.test/api/ask")
        for url in ("http://example.test/api", "https://user:pw@example.test", "https:///api", "https://example.test/?secret=x", "https://example.test:bad"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_relay_url(url)
        request = Request("https://example.test/api/ask", headers={"X-Relay-Secret": "dummy"})
        self.assertIsNone(NoRedirect().redirect_request(request, io.BytesIO(), 302, "", {}, "https://other.test/"))

    def test_prompt_fails_closed_when_noninteractive(self):
        with patch("credential_security.sys.stdin.isatty", return_value=False), patch("credential_security.getpass.getpass") as masked:
            self.assertEqual(prompt_secret("enter a key"), "")
            masked.assert_not_called()

if __name__ == "__main__":
    unittest.main()
