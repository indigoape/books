"""Tests for scripts/books.py: reading books.yml, the build matrix and assembling the site.

Run: uv run --with pyyaml python -m unittest discover -s tests
"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "books", Path(__file__).resolve().parent.parent / "scripts" / "books.py"
)
books = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(books)

GOOD = """
books:
  - repo: indigoape/one
    slug: one
    quarto: 1.11.9
    apt: [lmodern, librsvg2-bin]
  - repo: indigoape/two
    slug: two-b
    ref: v1.0.0
    quarto: 1.11.9
"""


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class LoadBooks(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def load(self, text):
        return books.load_books(write(self.tmp / "books.yml", text))

    def test_reads_entries_in_order_with_defaults(self):
        got = self.load(GOOD)
        self.assertEqual([b["slug"] for b in got], ["one", "two-b"])
        self.assertEqual(got[0]["ref"], "")
        self.assertEqual(got[0]["apt"], "lmodern librsvg2-bin")
        self.assertEqual(got[1]["ref"], "v1.0.0")
        self.assertEqual(got[1]["apt"], "")

    def test_rejects_slug_that_could_escape_the_site(self):
        for slug in ["../x", "a/b", "Upper", "", "-lead", "index.html"]:
            with self.subTest(slug=slug), self.assertRaises(ValueError):
                self.load(f"books:\n  - {{repo: a/b, slug: '{slug}', quarto: 1.11.9}}\n")

    def test_rejects_duplicate_slug(self):
        text = "books:\n" + "  - {repo: a/b, slug: x, quarto: 1.11.9}\n" * 2
        with self.assertRaises(ValueError):
            self.load(text)

    def test_rejects_bad_repo_and_missing_quarto(self):
        with self.assertRaises(ValueError):
            self.load("books:\n  - {repo: 'not a repo', slug: x, quarto: 1.11.9}\n")
        with self.assertRaises(ValueError):
            self.load("books:\n  - {repo: a/b, slug: x}\n")

    def test_rejects_empty_list(self):
        with self.assertRaises(ValueError):
            self.load("books: []\n")


class Meta(unittest.TestCase):
    def test_title_and_subtitle_from_quarto_yml(self):
        tmp = Path(tempfile.mkdtemp())
        write(tmp / "_quarto.yml", 'book:\n  title: "A & B"\n  subtitle: Sub\n')
        self.assertEqual(books.book_meta(tmp), {"title": "A & B", "subtitle": "Sub"})

    def test_missing_title_gives_empty_strings(self):
        tmp = Path(tempfile.mkdtemp())
        write(tmp / "_quarto.yml", "project:\n  type: book\n")
        self.assertEqual(books.book_meta(tmp), {"title": "", "subtitle": ""})


class Assemble(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.books_yml = write(self.tmp / "books.yml", GOOD)
        self.artifacts = self.tmp / "artifacts"
        self.site = self.tmp / "_site"

    def built(self, slug, title, files=("index.html",)):
        root = self.artifacts / f"book-{slug}"
        write(root / "book.json", json.dumps({"title": title, "subtitle": ""}))
        for name in files:
            write(root / "site" / name, "x")

    def test_copies_built_books_and_lists_failed_ones(self):
        self.built("one", "One <b>", files=("index.html", "one.pdf", "one.epub"))
        result = books.assemble(self.books_yml, self.artifacts, self.site)
        self.assertEqual(result["built"], ["one"])
        self.assertEqual(result["failed"], ["two-b"])
        self.assertTrue((self.site / "one" / "index.html").is_file())
        self.assertFalse((self.site / "two-b").exists())
        index = (self.site / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="./one/"', index)
        self.assertIn("One &lt;b&gt;", index)
        self.assertIn('href="./one/one.pdf"', index)
        self.assertIn('href="./one/one.epub"', index)
        self.assertNotIn("two-b", index)

    def test_book_without_title_is_listed_by_slug(self):
        self.built("one", "")
        books.assemble(self.books_yml, self.artifacts, self.site)
        self.assertIn(">one</a>", (self.site / "index.html").read_text(encoding="utf-8"))

    def test_book_without_index_html_counts_as_failed(self):
        self.built("one", "One", files=("other.html",))
        self.built("two-b", "Two")
        result = books.assemble(self.books_yml, self.artifacts, self.site)
        self.assertEqual(result["failed"], ["one"])

    def test_none_built_raises(self):
        with self.assertRaises(RuntimeError):
            books.assemble(self.books_yml, self.artifacts, self.site)


if __name__ == "__main__":
    unittest.main()
