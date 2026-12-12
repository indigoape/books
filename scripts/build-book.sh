#!/usr/bin/env bash
# Render one Quarto book for https://indigoape.dev/books/<slug>/.
#
# Usage: scripts/build-book.sh BOOK_DIR SLUG OUT_DIR
#
# BOOK_DIR is a checkout of the book's repo (it gets one untracked file, the Quarto profile
# below). Writes OUT_DIR/site/ (the rendered book: web pages plus any PDF/EPUB downloads) and
# OUT_DIR/book.json (title and subtitle, for the /books/ index). Needs quarto on the PATH, and
# uv when the book has a uv.lock.
set -euo pipefail

if [[ $# -ne 3 ]]; then
  echo "usage: $0 BOOK_DIR SLUG OUT_DIR" >&2
  exit 2
fi

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
book_dir="$(cd "$1" && pwd)"
slug="$2"
mkdir -p "$3"
out_dir="$(cd "$3" && pwd)"
base_url="${BOOKS_BASE_URL:-https://indigoape.dev/books}"
profile="indigoape-books"
render_dir="_indigoape-books"

# A Quarto profile sets the site URL and a separate output folder without editing the book's
# own _quarto.yml: Quarto merges _quarto-<profile>.yml over it when rendering with --profile.
cat >"${book_dir}/_quarto-${profile}.yml" <<EOF
project:
  output-dir: ${render_dir}
book:
  site-url: ${base_url}/${slug}/
EOF

# --profile replaces the book's own `profile: default:` list, so pass those first, then ours.
defaults="$(uv run --quiet "${here}/books.py" profiles "${book_dir}")"
profiles="${defaults:+${defaults},}${profile}"

cd "${book_dir}"
rm -rf "${render_dir}"
if [[ -f uv.lock ]]; then
  # The book's locked Python environment (Jupyter kernel and its own packages).
  uv sync --locked
  uv run --locked quarto render --profile "${profiles}"
else
  quarto render --profile "${profiles}"
fi

if [[ ! -f "${render_dir}/index.html" ]]; then
  echo "error: ${render_dir}/index.html was not rendered" >&2
  exit 1
fi

rm -rf "${out_dir}/site"
cp -R "${render_dir}" "${out_dir}/site"
uv run --quiet "${here}/books.py" meta "${book_dir}" >"${out_dir}/book.json"
echo "Rendered ${slug} into ${out_dir}/site"
