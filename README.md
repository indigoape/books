# books

Indigo Ape books, served at <https://indigoape.dev/books/>.

Each book lives in its own public repo. This repo only **publishes** them: a GitHub Actions
workflow checks out every book listed in [`books.yml`](books.yml), renders it with Quarto, and
deploys them together to GitHub Pages, each book at `https://indigoape.dev/books/<slug>/`, with an
index page at `/books/` listing them. The org site `indigoape/indigoape.github.io` owns the
`indigoape.dev` domain, so this repo's Pages site appears under `/books/`. No secrets are
needed: the books are public.

| Path | What |
|---|---|
| `books.yml` | The books: repo, slug, optional ref, Quarto version, Ubuntu packages |
| `.github/workflows/publish.yml` | Builds each book, assembles `_site/`, deploys to Pages |
| `scripts/build-book.sh` | Renders one book (the workflow and local runs use it alike) |
| `scripts/books.py` | Reads `books.yml`, reads a book's title, assembles `_site/` and `index.html` |
| `tests/` | Tests for `scripts/books.py` |

## How publishing works

The workflow runs on pushes to `main`, daily at 04:17 UTC (so changes in the book repos are
picked up), and on demand (Actions > Publish books > Run workflow).

1. **plan** checks `books.yml` and turns it into a build matrix.
2. **build** (one job per book, in parallel) checks out the book at `ref` (default branch if
   unset), installs its `apt` packages and the pinned Quarto version, and runs
   `scripts/build-book.sh`. That adds a Quarto profile `_quarto-indigoape-books.yml` to the
   checkout, which sets `book.site-url` to `https://indigoape.dev/books/<slug>/` and the output
   folder, then renders every format (`uv sync --locked` and `uv run quarto render` when the
   book has a `uv.lock`). The book's own `downloads:` (PDF, EPUB) land beside the web pages, so
   the book's download menu works, and the `/books/` index links them too.
3. **assemble** puts each built book in `_site/<slug>/`, writes `_site/index.html` from
   `books.yml` and each book's title, and uploads the Pages artifact. A book that failed is
   left out and named in the run summary; the run still deploys the others, and fails only if
   no book built.
4. **deploy** publishes the artifact with `actions/deploy-pages`.
5. **report** marks the run failed if any book failed, so it is not missed.

A deployment replaces the whole site, so a book that fails to build is missing from
`/books/` until the next good run. Fix it in the book's repo, then re-run the workflow.

One-off set-up: Settings > Pages > Build and deployment > Source: **GitHub Actions**.

## Add a book

1. The book is a Quarto **book** project in a public repo, and renders cleanly from a fresh
   clone with `quarto render` (or `uv sync && uv run quarto render` with a `uv.lock`).
2. Add it to `books.yml`:

   ```yaml
   - repo: indigoape/<repo>
     slug: <url-path>        # lower-case letters, digits, hyphens
     quarto: 1.11.9          # the Quarto version the book is written against
     # ref: v1.2.0           # optional: a tag or branch instead of the default branch
     apt: [librsvg2-bin]     # optional: Ubuntu packages, e.g. TeX Live for PDF output
   ```

   For PDF output with `pdflatex`, the music-handbook entry shows a TeX Live set that works.
3. Try it locally (below), open a PR, and merge. The push to `main` publishes it.

## Run locally

You need Quarto (the version in `books.yml`), [uv](https://docs.astral.sh/uv/), and what the
book needs (for music-handbook: TeX Live with `pdflatex`, and `rsvg-convert`).

```sh
gh repo clone indigoape/music-handbook /tmp/music-handbook
scripts/build-book.sh /tmp/music-handbook music-handbook out/book-music-handbook
uv run scripts/books.py assemble books.yml out _site
python3 -m http.server -d _site   # then open http://localhost:8000/
```

Tests: `uv run --no-project --with pyyaml python -m unittest discover -s tests`.
Lint the workflow: `uvx --from actionlint-py actionlint`.
