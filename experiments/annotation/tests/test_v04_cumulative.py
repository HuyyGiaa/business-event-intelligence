import json

import pytest

from annotation_tools.v04_cumulative import merge


def _write_part(path, ids):
    path.mkdir()
    (path / "annotations.jsonl").write_text(
        "".join(json.dumps({"article_id": i, "entities": [], "events": []}) + "\n" for i in ids), encoding="utf-8")
    (path / "record_manifest.jsonl").write_text(
        "".join(json.dumps({"article_id": i, "content_hash": "h", "annotation_run_id": path.name}) + "\n"
                for i in ids), encoding="utf-8")


def _root(tmp_path):
    snap = tmp_path / "data/phase3/dataset"
    snap.mkdir(parents=True)
    rows = [{"article_id": i, "source": "s", "title": "t", "clean_content": "c", "content_hash": "h"} for i in "abc"]
    (snap / "articles.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return tmp_path


def test_merge_refuses_overlapping_parts(tmp_path):
    root = _root(tmp_path)
    _write_part(tmp_path / "p1", ["a", "b"])
    _write_part(tmp_path / "p2", ["b", "c"])
    with pytest.raises(SystemExit, match="overlapping"):
        merge([tmp_path / "p1", tmp_path / "p2"], tmp_path / "out", root)


def test_merge_is_deterministic_concatenation(tmp_path):
    root = _root(tmp_path)
    _write_part(tmp_path / "p1", ["a"])
    _write_part(tmp_path / "p2", ["c", "b"])
    merge([tmp_path / "p1", tmp_path / "p2"], tmp_path / "o1", root)
    merge([tmp_path / "p1", tmp_path / "p2"], tmp_path / "o2", root)
    first = (tmp_path / "o1/annotations.jsonl").read_bytes()
    assert first == (tmp_path / "o2/annotations.jsonl").read_bytes()
    assert [json.loads(x)["article_id"] for x in first.decode().splitlines()] == ["a", "c", "b"]
