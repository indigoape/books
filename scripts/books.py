# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6"]
# ///
"""Helpers for the publish workflow: read books.yml, read a book's title, assemble _site/.

Usage (through uv, which installs PyYAML for the script):
  uv run scripts/books.py matrix books.yml              # JSON list for the build matrix
  uv run scripts/books.py meta BOOK_DIR                 # JSON {title, subtitle} of a book
  uv run scripts/books.py assemble books.yml ARTIFACTS SITE
      # copies ARTIFACTS/book-<slug>/site to SITE/<slug>, writes SITE/index.html,
      # prints a Markdown report; exits 1 if no book was built.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import sys
from pathlib import Path

import yaml

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
APT_RE = re.compile(r"^[a-z0-9][a-z0-9.+-]*$")
REF_RE = re.compile(r"^[A-Za-z0-9_./-]*$")


def load_books(path: Path) -> list[dict[str, str]]:
    """Read and check books.yml; return one dict per book with every field as a string."""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    entries = data.get("books") or []
    if not entries:
        raise ValueError(f"{path}: no books listed")
    seen: set[str] = set()
    out = []
    for i, entry in enumerate(entries):
        where = f"{path}: book {i + 1}"
        repo = str(entry.get("repo", ""))
        slug = str(entry.get("slug", ""))
        ref = str(entry.get("ref", "") or "")
        quarto = str(entry.get("quarto", ""))
        apt = [str(p) for p in entry.get("apt") or []]
        if not REPO_RE.match(repo):
            raise ValueError(f"{where}: repo must be owner/name, got {repo!r}")
        if not SLUG_RE.match(slug):
            raise ValueError(f"{where}: slug must be lower-case letters, digits, hyphens")
        if slug in seen:
            raise ValueError(f"{where}: slug {slug!r} is used twice")
        if not VERSION_RE.match(quarto):
            raise ValueError(f"{where}: quarto must be a version like 1.11.9, got {quarto!r}")
        if not REF_RE.match(ref):
            raise ValueError(f"{where}: ref {ref!r} has unexpected characters")
        bad = [p for p in apt if not APT_RE.match(p)]
        if bad:
            raise ValueError(f"{where}: bad apt package names {bad}")
        seen.add(slug)
        out.append({"repo": repo, "slug": slug, "ref": ref, "quarto": quarto, "apt": " ".join(apt)})
    return out


def book_meta(book_dir: Path) -> dict[str, str]:
    """Return the book's title and subtitle from its _quarto.yml (empty strings if unset)."""
    config = yaml.safe_load((Path(book_dir) / "_quarto.yml").read_text(encoding="utf-8")) or {}
    book = config.get("book") or {}
    return {"title": str(book.get("title") or ""), "subtitle": str(book.get("subtitle") or "")}


def _inline_maths_to_text(text: str) -> str:
    r"""Make a subtitle readable as plain text: drop $...$ and simple LaTeX like \mathbb{Z}_{12}."""
    text = re.sub(r"\$([^$]*)\$", r"\1", text)
    text = re.sub(r"\\[A-Za-z]+\{([^}]*)\}", r"\1", text)
    return re.sub(r"_\{([^}]*)\}", r"\1", text)


PAGE = """<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Books · Indigo Ape</title>
<meta name="description" content="Books by Indigo Ape, free to read online or download.">
<link rel="canonical" href="https://indigoape.dev/books/">
<style>
  :root {{
    color-scheme: light dark;
    --primary: #185B58;   /* Liver Patina */
    --fill: #F8BD2C;      /* Double Yellow, with dark text */
    --on-fill: #120F0D;
    --bg: #F9F6F2;        /* Flag */
    --text: #120F0D;      /* Pitch */
    --muted: #4a4542;
    --rule: #ddd6cd;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --primary: #81C6C1; /* Patina tint */
      --bg: #201C1B;      /* Wet Tarmac */
      --text: #F9F6F2;
      --muted: #c9c2bb;
      --rule: #3a3432;
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; background: var(--bg); color: var(--text);
    font: 1.0625rem/1.6 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }}
  main {{ max-width: 44rem; margin: 0 auto; padding: 3rem 1.25rem 4rem; }}
  .brand {{ color: var(--primary); text-decoration: none; font-weight: 600; }}
  h1 {{ font-size: 2.25rem; line-height: 1.2; margin: 0.5rem 0 0.25rem; }}
  .lede {{ color: var(--muted); margin: 0 0 2rem; }}
  ul {{ list-style: none; padding: 0; margin: 0; }}
  li {{ border-top: 1px solid var(--rule); padding: 1.25rem 0; }}
  li:last-child {{ border-bottom: 1px solid var(--rule); }}
  h2 {{ font-size: 1.375rem; margin: 0; }}
  h2 a {{ color: var(--primary); }}
  .subtitle {{ color: var(--muted); margin: 0.25rem 0 0.75rem; }}
  .actions {{ display: flex; flex-wrap: wrap; gap: 0.5rem; }}
  .actions a {{ color: var(--primary); }}
  .actions a.read {{ background: var(--fill); color: var(--on-fill); text-decoration: none;
    font-weight: 600; padding: 0.25rem 0.75rem; border-radius: 0.25rem; }}
  a:focus-visible {{ outline: 3px solid var(--primary); outline-offset: 2px; }}
</style>
</head>
<body>
<main>
<a class="brand" href="https://indigoape.dev/">Indigo Ape</a>
<h1>Books</h1>
<p class="lede">Free to read online, or download as PDF or EPUB.</p>
<ul>
{items}
</ul>
</main>
</body>
</html>
"""

ITEM = """<li>
  <h2><a href="./{slug}/">{title}</a></h2>
{subtitle}  <p class="actions"><a class="read" href="./{slug}/">Read online</a>{downloads}</p>
</li>"""


def _item(slug: str, meta: dict[str, str], site_dir: Path) -> str:
    esc = html.escape
    title = meta.get("title") or slug
    subtitle = _inline_maths_to_text(meta.get("subtitle") or "")
    sub_html = f'  <p class="subtitle">{esc(subtitle)}</p>\n' if subtitle else ""
    downloads = ""
    for ext, label in (("pdf", "PDF"), ("epub", "EPUB")):
        for f in sorted(site_dir.glob(f"*.{ext}")):
            downloads += f' <a href="./{slug}/{esc(f.name)}" download>{label}</a>'
    return ITEM.format(slug=slug, title=esc(title), subtitle=sub_html, downloads=downloads)


def assemble(books_yml: Path, artifacts: Path, site: Path) -> dict[str, list[str]]:
    """Copy each built book into site/<slug>/ and write site/index.html.

    A book counts as built when artifacts/book-<slug>/ has book.json and site/index.html.
    Raises RuntimeError when none was built.
    """
    built, failed, items = [], [], []
    site = Path(site)
    site.mkdir(parents=True, exist_ok=True)
    for book in load_books(books_yml):
        slug = book["slug"]
        src = Path(artifacts) / f"book-{slug}"
        if not (src / "book.json").is_file() or not (src / "site" / "index.html").is_file():
            failed.append(slug)
            continue
        meta = json.loads((src / "book.json").read_text(encoding="utf-8"))
        dest = site / slug
        shutil.copytree(src / "site", dest)
        items.append(_item(slug, meta, dest))
        built.append(slug)
    if not built:
        raise RuntimeError("no book was built")
    (site / "index.html").write_text(PAGE.format(items="\n".join(items)), encoding="utf-8")
    return {"built": built, "failed": failed}


def main(argv: list[str]) -> int:
    """Command-line entry point."""
    if len(argv) == 2 and argv[0] == "matrix":
        print(json.dumps(load_books(Path(argv[1]))))
        return 0
    if len(argv) == 2 and argv[0] == "meta":
        print(json.dumps(book_meta(Path(argv[1]))))
        return 0
    if len(argv) == 4 and argv[0] == "assemble":
        try:
            result = assemble(Path(argv[1]), Path(argv[2]), Path(argv[3]))
        except RuntimeError as err:
            print(f"### Books\n\nNothing to deploy: {err}.")
            return 1
        print("### Books\n")
        for slug in result["built"]:
            print(f"- built: `{slug}`")
        for slug in result["failed"]:
            print(f"- **failed: `{slug}`** (left out of this deployment)")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
