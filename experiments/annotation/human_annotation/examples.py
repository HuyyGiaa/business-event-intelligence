"""Synthetic (invented) articles and example annotations for practice, tests and public screenshots.

Nothing here comes from the corpus. Companies, people and amounts are fictitious ("Alpha", "Beta", …).

    uv run python -m human_annotation.examples --out-dir human_annotation/examples
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from annotation_tools import spans
from human_annotation.validation import SCHEMA_VERSION, core_event_sha256

ARTICLES = [
    {
        "key": "synthetic-earnings",
        "source": "synthetic",
        "published_at": "2026-10-20 08:00:00",
        "title": "Alpha báo lãi quý III/2026 tăng 20%",
        "clean_content": (
            "Công ty Cổ phần Alpha (mã ALP) vừa công bố báo cáo tài chính quý III/2026.\n"
            "Theo đó, doanh thu quý III đạt 1.200 tỷ đồng, lợi nhuận sau thuế 150 tỷ đồng, "
            "tăng 20% so với cùng kỳ.\n"
            "Lũy kế 9 tháng, doanh thu đạt 3.100 tỷ đồng.\n"
            "Ông Nguyễn Văn An, Tổng giám đốc Alpha, cho biết công ty sẽ mở thêm nhà máy tại Đà Nẵng. 🏭\n"
            "Theo dữ liệu của Công ty Chứng khoán Gamma, cổ phiếu ALP tăng 3% trong phiên."
        ),
    },
    {
        "key": "synthetic-deal",
        "source": "synthetic",
        "published_at": "2026-12-26 09:30:00",
        "title": "Beta và Delta ký hợp đồng cung cấp hệ thống lưu trữ",
        "clean_content": (
            "Ngày 25/12/2026, Beta ký hợp đồng với Delta cung cấp hệ thống lưu trữ "
            "trị giá 100 tỷ đồng tại Hà Nội.\n"
            "Trước đó, Beta và Epsilon công bố thỏa thuận hợp tác.\n"
            "Cùng ngày, Delta ký thêm một hợp đồng bảo trì với Zeta trị giá 5 - 6 triệu USD.\n"
            "Bà Trần Thị Bình, Chủ tịch Delta, nói: “Đây là bước tiến quan trọng 🚀”."
        ),
    },
    {
        "key": "synthetic-zero-event",
        "source": "synthetic",
        "published_at": "2026-11-02 14:00:00",
        "title": "Nhận định thị trường: nhà đầu tư nên thận trọng",
        "clean_content": (
            "Các chuyên gia cho rằng thị trường có thể biến động trong thời gian tới.\n"
            "Nhà đầu tư được khuyên nên thận trọng và đa dạng hóa danh mục.\n"
            "Một số ý kiến dự báo lãi suất có thể giảm vào năm sau."
        ),
    },
    {
        "key": "synthetic-unicode",
        "source": "synthetic",
        "published_at": "2026-12-01 07:15:00",
        "title": "Omega mở cửa hàng mới tại Hoà Bình 😀",
        "clean_content": (
            "Omega khai trương cửa hàng thứ 50 tại tỉnh Hoà Bình 😀 vào sáng nay.\n\n"
            "Omega cũng ra mắt dịch vụ giao hàng nhanh tại TP.HCM.\n"
            "Theo Omega, tổng vốn đầu tư là 20 tỷ đồng."
        ),
    },
]

EXAMPLES: dict[str, dict[str, Any]] = {
    "synthetic-earnings": {
        "entities": [
            ("title", "Alpha", "COMPANY", None),
            ("clean_content", "Công ty Cổ phần Alpha", "COMPANY", None),
            ("clean_content", "ALP", "COMPANY", 1),
            ("clean_content", "1.200 tỷ đồng", "MONEY", None),
            ("clean_content", "150 tỷ đồng", "MONEY", None),
            ("clean_content", "3.100 tỷ đồng", "MONEY", None),
            ("clean_content", "Nguyễn Văn An", "PERSON", None),
            ("clean_content", "Alpha", "COMPANY", 2),
            ("clean_content", "Đà Nẵng", "LOCATION", None),
            ("clean_content", "Công ty Chứng khoán Gamma", "COMPANY", None),
            ("clean_content", "ALP", "COMPANY", 2),
        ],
        "events": [
            {
                "event_type": "earnings",
                "participants": ["Công ty Cổ phần Alpha"],
                "evidence": [
                    "Công ty Cổ phần Alpha (mã ALP) vừa công bố báo cáo tài chính quý III/2026.",
                    "doanh thu quý III đạt 1.200 tỷ đồng, lợi nhuận sau thuế 150 tỷ đồng, "
                    "tăng 20% so với cùng kỳ",
                ],
            }
        ],
        # Argument specs: (field, text, occurrence) = filled slot grounded by that span; None = not_stated.
        "arguments": [
            {
                "event_index": 0,
                "values": {
                    "company": ("clean_content", "Công ty Cổ phần Alpha", 1),
                    "reporting_period": ("title", "quý III/2026", 1),  # outside the event evidence
                    "metrics": [
                        (("clean_content", "doanh thu", 1), ("clean_content", "1.200 tỷ đồng", 1), None),
                        (
                            ("clean_content", "lợi nhuận sau thuế", 1),
                            ("clean_content", "150 tỷ đồng", 1),
                            None,
                        ),
                        (("clean_content", "lợi nhuận sau thuế", 1), ("clean_content", "tăng 20%", 1), None),
                        (
                            ("clean_content", "doanh thu", 2),
                            ("clean_content", "3.100 tỷ đồng", 1),
                            ("clean_content", "Lũy kế 9 tháng", 1),
                        ),
                    ],
                },
            }
        ],
    },
    "synthetic-deal": {
        "entities": [
            ("title", "Beta", "COMPANY", None),
            ("title", "Delta", "COMPANY", None),
            ("clean_content", "Beta", "COMPANY", 1),
            ("clean_content", "Delta", "COMPANY", 1),
            ("clean_content", "100 tỷ đồng", "MONEY", None),
            ("clean_content", "Hà Nội", "LOCATION", None),
            ("clean_content", "Beta", "COMPANY", 2),
            ("clean_content", "Epsilon", "COMPANY", None),
            ("clean_content", "Delta", "COMPANY", 2),
            ("clean_content", "Zeta", "COMPANY", None),
            ("clean_content", "5 - 6 triệu USD", "MONEY", None),
            ("clean_content", "Trần Thị Bình", "PERSON", None),
            ("clean_content", "Delta", "COMPANY", 3),
        ],
        "events": [
            {
                "event_type": "business_deal",
                "participants": ["Beta", "Delta"],
                "evidence": [
                    "Ngày 25/12/2026, Beta ký hợp đồng với Delta cung cấp hệ thống lưu trữ "
                    "trị giá 100 tỷ đồng tại Hà Nội."
                ],
            },
            {
                "event_type": "business_deal",
                "participants": ["Beta", "Epsilon"],
                "evidence": ["Beta và Epsilon công bố thỏa thuận hợp tác."],
            },
            {
                "event_type": "business_deal",
                "participants": ["Delta", "Zeta"],
                "evidence": ["Delta ký thêm một hợp đồng bảo trì với Zeta trị giá 5 - 6 triệu USD."],
            },
        ],
        "arguments": [
            {
                "event_index": 0,
                "values": {
                    "parties": [
                        (("clean_content", "Beta", 1), "actor"),
                        (("clean_content", "Delta", 1), "counterparty"),
                    ],
                    "deal_object": ("clean_content", "hệ thống lưu trữ", 1),
                    "deal_value": ("clean_content", "100 tỷ đồng", 1),
                    "time_expression": ("clean_content", "Ngày 25/12/2026", 1),
                    "event_date": ("2026-12-25", "explicit"),
                },
            },
            {
                "event_index": 1,
                "values": {
                    "parties": [
                        (("clean_content", "Beta", 2), None),
                        (("clean_content", "Epsilon", 1), None),
                    ],
                    "deal_object": None,
                    "deal_value": None,
                    "time_expression": None,
                    "event_date": None,
                },
            },
            {
                "event_index": 2,
                "values": {
                    "parties": [
                        (("clean_content", "Delta", 2), "actor"),
                        (("clean_content", "Zeta", 1), "counterparty"),
                    ],
                    "deal_object": ("clean_content", "bảo trì", 1),
                    "deal_value": ("clean_content", "5 - 6 triệu USD", 1),
                    "time_expression": ("clean_content", "Cùng ngày", 1),
                    "event_date": (
                        "2026-12-25",
                        "explicit",
                    ),  # "Cùng ngày" refers to an exact date in the article
                },
            },
        ],
    },
    "synthetic-zero-event": {"entities": [], "events": [], "arguments": []},
}


def article_id(key: str) -> str:
    return hashlib.sha256(f"se363-synthetic|{key}".encode()).hexdigest()


def build_articles() -> list[dict[str, Any]]:
    rows = []
    for a in ARTICLES:
        rows.append(
            {
                "article_id": article_id(a["key"]),
                "article_version": 1,
                "content_hash": hashlib.sha256(a["clean_content"].encode("utf-8")).hexdigest(),
                "source": a["source"],
                "published_at": a["published_at"],
                "published_date": a["published_at"][:10],
                "canonical_url": None,
                "title": a["title"],
                "clean_content": a["clean_content"],
                "word_count": len(a["clean_content"].split()),
            }
        )
    return rows


def _slot(art: dict[str, Any], spec: tuple | None) -> dict[str, Any]:
    if spec is None:
        return {"status": "not_stated", "value": None, "evidence": []}
    field, text, occ = spec
    span = spans.resolve(art, field, text, occ)
    return {"status": "filled", "value": span["text"], "evidence": [span]}


def argument_example(art: dict[str, Any], core: dict[str, Any], key: str, index: int, values: dict) -> dict:
    event = core["events"][index]
    if event["event_type"] == "earnings":
        metrics = [
            {"metric": _slot(art, m), "value": _slot(art, v), "period": _slot(art, p)}
            for m, v, p in values["metrics"]
        ]
        args = {
            "company": _slot(art, values["company"]),
            "reporting_period": _slot(art, values["reporting_period"]),
            "metrics": {"status": "filled" if metrics else "not_stated", "items": metrics},
        }
    else:
        parties = [{"name": _slot(art, n), "role": r} for n, r in values["parties"]]
        date_spec = values["event_date"]
        args = {
            "parties": {"status": "filled" if parties else "not_stated", "items": parties},
            "deal_object": _slot(art, values["deal_object"]),
            "deal_value": _slot(art, values["deal_value"]),
            "time_expression": _slot(art, values["time_expression"]),
            "event_date": {"status": "filled", "value": date_spec[0], "basis": date_spec[1]}
            if date_spec
            else {"status": "not_stated", "value": None, "basis": None},
        }
    uid = "ev_" + hashlib.sha256(f"{key}|{index}".encode()).hexdigest()[:12]
    return {
        "schema_version": SCHEMA_VERSION,
        "article_id": core["article_id"],
        "event_uid": uid,
        "event_index": index,
        "event_type": event["event_type"],
        "core_event_sha256": core_event_sha256(event),
        "arguments": args,
        "flags": [],
    }


def build_examples(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_key = {a["key"]: r for a, r in zip(ARTICLES, rows, strict=True)}
    out = []
    for key, spec in EXAMPLES.items():
        art = by_key[key]
        entities = []
        for field, text, label, occ in spec["entities"]:
            entities.append({**spans.resolve(art, field, text, occ), "label": label})
        entities.sort(key=lambda e: (0 if e["field"] == "title" else 1, e["start"]))
        core = {"article_id": art["article_id"], "entities": entities, "events": spec["events"]}
        out.append(
            {
                "synthetic": True,
                "note": "Ví dụ giả định, không phải bài báo thật.",
                "core": core,
                "arguments": [
                    argument_example(art, core, key, a["event_index"], a["values"]) for a in spec["arguments"]
                ],
            }
        )
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parent / "examples")
    args = parser.parse_args(argv)
    rows = build_articles()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    with (args.out_dir / "demo_articles.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for r in rows:
            handle.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    with (args.out_dir / "synthetic_examples.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for r in build_examples(rows):
            handle.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"wrote {len(rows)} synthetic articles to {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
