import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import generate_project_directory as directory


class ProjectDirectoryTests(unittest.TestCase):
    def test_only_indexable_self_canonical_pages_are_listed(self):
        with tempfile.TemporaryDirectory() as temporary:
            projects = Path(temporary)
            (projects / "valid.html").write_text(
                '<link rel="canonical" href="https://thewaypropindia.com/projects/valid.html">'
                '<h1>My Home &amp; Garden</h1>',
                encoding="utf-8",
            )
            (projects / "duplicate.html").write_text(
                '<link rel="canonical" href="https://thewaypropindia.com/locations/other.html">'
                '<h1>Duplicate</h1>',
                encoding="utf-8",
            )
            (projects / "private.html").write_text(
                '<link rel="canonical" href="https://thewaypropindia.com/projects/private.html">'
                '<meta name="robots" content="noindex, follow"><h1>Private</h1>',
                encoding="utf-8",
            )
            with patch.object(directory, "PROJECTS", projects):
                self.assertEqual(
                    directory.collect_projects(),
                    [("My Home & Garden", "/projects/valid.html")],
                )


if __name__ == "__main__":
    unittest.main()
