"""On-disk snapshot layout and per-URL state, used for change detection and the admin dashboard.

data/
  raw/html/<doc_id>.html     latest raw page
  raw/pdf/<doc_id>.pdf       latest raw PDF
  docs/<doc_id>.json         extracted document (blocks, links, metadata)
  runs/<run_id>/manifest.jsonl   one line per URL fetched in that run
  runs/<run_id>/summary.json     counts, failures, timings
  state.json                 latest known state per URL
  latest_run.txt             id of the last finished run
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        for sub in ("raw/html", "raw/pdf", "docs", "runs"):
            (self.root / sub).mkdir(parents=True, exist_ok=True)
        self.state_path = self.root / "state.json"
        self.state: dict[str, dict[str, Any]] = (
            json.loads(self.state_path.read_text(encoding="utf-8")) if self.state_path.exists() else {}
        )

    # raw content
    def save_raw(self, doc_id: str, content: bytes, pdf: bool) -> Path:
        path = self.root / "raw" / ("pdf" if pdf else "html") / f"{doc_id}.{'pdf' if pdf else 'html'}"
        path.write_bytes(content)
        return path

    def load_raw(self, doc_id: str, pdf: bool) -> bytes | None:
        path = self.root / "raw" / ("pdf" if pdf else "html") / f"{doc_id}.{'pdf' if pdf else 'html'}"
        return path.read_bytes() if path.exists() else None

    def save_doc(self, doc_id: str, doc: dict[str, Any]) -> None:
        _atomic_write(self.root / "docs" / f"{doc_id}.json", json.dumps(doc, ensure_ascii=False))

    def has_doc(self, doc_id: str) -> bool:
        return (self.root / "docs" / f"{doc_id}.json").exists()

    def load_doc(self, doc_id: str) -> dict[str, Any] | None:
        path = self.root / "docs" / f"{doc_id}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    # runs
    def new_run(self) -> tuple[str, Path]:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_dir = self.root / "runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_id, run_dir

    def finish_run(self, run_id: str, run_dir: Path, summary: dict[str, Any]) -> None:
        _atomic_write(run_dir / "summary.json", json.dumps(summary, indent=2, ensure_ascii=False))
        _atomic_write(self.state_path, json.dumps(self.state, ensure_ascii=False))
        if summary.get("status") in ("ok", "partial"):
            _atomic_write(self.root / "latest_run.txt", run_id)

    def checkpoint(self) -> None:
        _atomic_write(self.state_path, json.dumps(self.state, ensure_ascii=False))
