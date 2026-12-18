#!/bin/sh
# First start: unpack the page snapshot and build the search index into /app/data (a volume, so it is kept).
set -e
cd /app
if [ ! -f data/index/CURRENT ]; then
  if [ -z "$(ls -A data/docs 2>/dev/null)" ]; then
    echo "No pages in data/docs: unpacking snapshot/au-pages-2026-12-16.tar.gz"
    tar -xzf snapshot/au-pages-2026-12-16.tar.gz
  fi
  echo "No search index: building it (about 2 minutes, uses the embedding model in EMBED_MODEL)"
  python -m indexer build --model "${EMBED_MODEL:-Qwen/Qwen3-Embedding-8B}"
fi
exec python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --proxy-headers --timeout-graceful-shutdown 25
