from pathlib import Path
import unittest


class WorkflowTest(unittest.TestCase):
    def test_monthly_report_is_isolated(self):
        text = Path(".github/workflows/tickey-news.yml").read_text()
        jobs, report = text.split("\n  report:")
        self.assertIn("17 */6 * * *", jobs)
        self.assertNotIn("vars.NEWS_PUBLISH_URL", text)
        self.assertEqual(jobs.count("secrets.NEWS_PUBLISH_URL"), 1)
        self.assertNotIn("contents: write", jobs)
        self.assertIn("contents: write", report)
        self.assertIn("always()", report)
        self.assertIn("date -u +%Y-%m", report)
        self.assertIn("status/$month.md", report)
        self.assertIn("if gh api", report)
        self.assertIn("needs.edition.result", report)
        for word in ("checkout", "secrets.", "id-token", "NEWS_PUBLISH_URL"):
            self.assertNotIn(word, report)
        for word in ("pull_request", "upload-artifact", "actions/cache"):
            self.assertNotIn(word, text)
        self.assertEqual(text.count("github.repository_id == '1519262911'"), 3)
        self.assertEqual(text.count("github.ref == 'refs/heads/main'"), 3)
