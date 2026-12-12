"""Tests for scripts/books.py: reading books.yml, the build matrix and assembling the site.

Run: uv run --with pyyaml python -m unittest discover -s tests
"""

import importlib.util
import json
import os
import shutil
import subprocess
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

    def test_rejects_apt_that_is_not_a_list(self):
        with self.assertRaisesRegex(ValueError, "apt must be a list"):
            self.load("books:\n  - {repo: a/b, slug: x, quarto: 1.11.9, apt: lmodern}\n")

    def test_patterns_match_the_whole_value(self):
        # A trailing newline must not slip past a $-anchored pattern.
        ok = {"repo": "a/b", "slug": "x", "quarto": "1.11.9", "ref": "v1", "apt": ["lmodern"]}
        for field in ok:
            bad = dict(ok)
            bad[field] = ["lmodern\n"] if field == "apt" else ok[field] + "\n"
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.load(json.dumps({"books": [bad]}))  # JSON is YAML

    def test_rejects_wrong_shapes_with_context(self):
        cases = {
            "- a\n": "mapping",
            "books: {repo: a/b}\n": "list",
            "books:\n  - just-a-string\n": "book 1",
        }
        for text, needle in cases.items():
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, needle):
                self.load(text)


class Meta(unittest.TestCase):
    def test_title_and_subtitle_from_quarto_yml(self):
        tmp = Path(tempfile.mkdtemp())
        write(tmp / "_quarto.yml", 'book:\n  title: "A & B"\n  subtitle: Sub\n')
        self.assertEqual(books.book_meta(tmp), {"title": "A & B", "subtitle": "Sub"})

    def test_reads_quarto_yaml_spelling(self):
        tmp = Path(tempfile.mkdtemp())
        write(tmp / "_quarto.yaml", "book:\n  title: T\n")
        self.assertEqual(books.book_meta(tmp)["title"], "T")

    def test_default_profiles(self):
        tmp = Path(tempfile.mkdtemp())
        cases = {
            "project:\n  type: book\n": [],
            "profile:\n  default: draft\n": ["draft"],
            "profile:\n  default: [a, b]\n": ["a", "b"],
            "profile:\n  default: a, b\n": ["a", "b"],
        }
        for text, want in cases.items():
            write(tmp / "_quarto.yml", text)
            with self.subTest(text=text):
                self.assertEqual(books.default_profiles(tmp), want)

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

    def test_second_run_replaces_the_site(self):
        self.built("one", "One")
        books.assemble(self.books_yml, self.artifacts, self.site)
        write(self.site / "stale.html", "old")
        result = books.assemble(self.books_yml, self.artifacts, self.site)
        self.assertEqual(result["built"], ["one"])
        self.assertFalse((self.site / "stale.html").exists())

    def test_download_names_are_percent_encoded(self):
        self.built("one", "One", files=("index.html", "a b&c.pdf"))
        books.assemble(self.books_yml, self.artifacts, self.site)
        index = (self.site / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="./one/a%20b%26c.pdf"', index)

    def test_tex_is_cleaned_only_where_it_looks_like_tex(self):
        root = self.artifacts / "book-one"
        meta = {"title": "Arithmetic of $\\mathbb{Z}_{12}$", "subtitle": "From $5 to $10"}
        write(root / "book.json", json.dumps(meta))
        write(root / "site" / "index.html", "x")
        books.assemble(self.books_yml, self.artifacts, self.site)
        index = (self.site / "index.html").read_text(encoding="utf-8")
        self.assertIn(">Arithmetic of Z12</a>", index)
        self.assertIn("From $5 to $10", index)

    def test_none_built_raises(self):
        with self.assertRaises(RuntimeError):
            books.assemble(self.books_yml, self.artifacts, self.site)


FIXTURE = Path(__file__).resolve().parent / "fixtures" / "profile-book"
SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "build-book.sh"


@unittest.skipUnless(shutil.which("quarto") and shutil.which("uv"), "needs quarto and uv")
class BuildBookWithDefaultProfile(unittest.TestCase):
    """build-book.sh keeps the book's own default profile and adds ours."""

    def test_default_profile_still_applies(self):
        tmp = Path(tempfile.mkdtemp())
        book = tmp / "book"
        shutil.copytree(FIXTURE, book)
        env = {**os.environ, "BOOKS_BASE_URL": "https://example.test/books"}
        subprocess.run([str(SCRIPT), str(book), "fixture", str(tmp / "out")], check=True, env=env)
        page = (tmp / "out" / "site" / "index.html").read_text(encoding="utf-8")
        self.assertIn("Set by the default profile", page)
        sitemap = (tmp / "out" / "site" / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("https://example.test/books/fixture/", sitemap)


if __name__ == "__main__":
    unittest.main()
