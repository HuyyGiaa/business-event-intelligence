"""Manual leakage review decisions for split v1, keyed by candidate line index.

Decisions were made by the Claude agent (an LLM, not a human annotator) after reading titles, publication
times and the opening paragraphs of both articles, with full-text keyword checks where the lead was not
decisive (e.g. the 15/12 banking seminar). Pairs not listed explicitly were judged from title and lead to
share only a topic, company or market (``related_distinct``) or nothing substantive (``unrelated``).

Rule applied: ``same_event`` requires that the same central happening (same deal, announcement, meeting,
session, ceremony or price adjustment) is the main subject of both articles. Articles about different
participants of a multi-participant ceremony or expo, different trading sessions, different stages of a
policy (draft vs. issued), or follow-up consequences are ``related_distinct``.

Run: python review/review_decisions_v1.py  (writes data/phase3/splits/v1/leakage_review_decisions.jsonl)
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT_DIR = ROOT / "data/phase3/splits/v1"

EXACT = {2: "identical content_hash and text, cross-source republication"}
NEAR = {
    1: "near-identical body text (cosine 1.00), same route announcement",
    4: "near-identical body text (cosine 1.00), T&T biocarbon agreement",
    5: "same two tax procedures, near-identical body (cosine 0.98)",
    14: "same V-Green charging-station opening, same facts and figures",
}
SAME = {
    0: "same VietinBank credit-programme story published the same day",
    3: "Viet Nam-US joint statement ending reciprocal trade negotiations",
    6: "PVEP/Petrovietnam agreement signed in Russia",
    7: "Vikki at CXP Most Trusted Brand Awards 9/12",
    8: "T&T Savan 2 wind agreement signed 8/10 in Vientiane",
    9: "MoF Viet Nam-US business roundtable on double-taxation agreement, Miami 14/12",
    11: "Sun Group customer conference 2026-2027, 2027 plan",
    12: "Jotun 30th anniversary ceremony",
    15: "AkzoNobel sells SEA decorative paints to Nippon Paint",
    16: "T&T biocarbon agreement, Miami 13/12",
    20: "Eric Trump meeting with General Secretary on Trump projects, 14/12",
    21: "Vietnam Airlines agreements exchanged in Miami 13/12",
    22: "T&T biocarbon agreement, Miami 13/12",
    24: "T&T biocarbon agreement, Miami 13/12",
    25: "Vikki year-end spending promotion campaign",
    27: "T&T biocarbon agreement, Miami 13/12",
    28: "defence expo closing figures: >1 bn USD contracts",
    31: "Sun PhuQuoc Airways 2027 plan at Sun Group customer conference",
    32: "Sun PhuQuoc Airways 777X purchase agreement 13/12",
    33: "Techcombank contract with AI Platform One Nexus",
    34: "Tesla-SpaceX merger talks terminated 7/12 (second article reports its immediate market effect)",
    44: "T&T biocarbon agreement, Miami 13/12",
    49: "HoSE trading rules for stocks moving from HNX",
    62: "Saigon river pedestrian bridge closure 21/10 and worker bonus",
    64: "MoC council on high-speed rail technology task (Hoa Phat)",
    78: "Thu Thiem land auction winner",
    79: "Viet Nam-US joint statement ending reciprocal trade negotiations",
    80: "Viet Nam-US joint statement ending reciprocal trade negotiations",
    82: "Masan High-Tech Materials Q3 earnings (roundup headline item)",
    88: "Hoa Sen buyback proposal of up to 100 m shares",
    89: "Aeon plan to invest a further 2 bn USD, announced 14/12",
    92: "Sun PhuQuoc Airways 777X purchase agreement 13/12",
    94: "Warren Buffett's death announced 1/12 and immediate tributes",
    99: "VLA/ITL safe-driving contest 13/12",
    102: "fuel price adjustment 8/10",
    105: "National Brand 2026 announcement ceremony 16/10",
    107: "Dang Le Trung Nguyen appointed deputy CEO of TNI Group",
    108: "PNJ completes divestment of An Tin",
    111: "Buon Ma Thuot coffee festival 2027 press conference",
    112: "HoSE provisional Prime Board list of 131 stocks",
    113: "Da Nang master-plan and investment-promotion conference 15/12",
    115: "Trump Tower Hanoi investment approval handed over in Miami 13/12",
    117: "US exchanges start 23/5 trading 6/12",
    118: "Ho Chi Minh City Golden Brand 2026 programme articles, same day",
    123: "Sun PhuQuoc Airways 777X purchase agreement 13/12",
    127: "Vietnam Airlines agreements exchanged in Miami 13/12",
    136: "DCL 18th consecutive limit-down session 14/12",
    138: "OAG 2026 busiest routes ranking",
    144: "USTR preliminary Section 301 conclusion 25/11",
    145: "FPT Q3 earnings (included in roundup)",
    149: "MoF proposal of 0.2% tax on idle land",
    159: "Da Nang master-plan and investment-promotion conference 15/12",
    166: "MoF proposal of 0.2% tax on idle land",
    170: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    172: "Asia SOE network conference with OECD 25/11",
    173: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    174: "Ho Chi Minh City Golden Brand 2026 programme articles, same day",
    180: "Petrovietnam-CIP offshore wind agreement, Copenhagen 20/10",
    181: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    183: "fuel price adjustment 8/10",
    186: "VETC (Tasco) recognised as National Brand 2026",
    188: "Da Nang master-plan and investment-promotion conference 15/12",
    189: "Vietlott Mega 6/45 jackpot won 13/12",
    192: "Vietnam Airlines agreements exchanged in Miami 13/12",
    195: "tax-sector green lane for overseas Vietnamese tax debts, same day",
    196: "MoIT quarterly press conference 7/10 on power-sector restructuring",
    197: "Vietnam Airlines agreements exchanged in Miami 13/12",
    198: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    213: "MoF proposal of 0.2% tax on idle land",
    218: "Acecook Pho De Nhat at Pho Day 2026",
    224: "Green SM suspends food delivery from 11/1/2027",
    228: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    232: "Vietnam Airlines agreements exchanged in Miami 13/12",
    236: "MoF proposal of 0.2% tax on idle land",
    243: "VFF presidential candidacy of Nguyen Duc Thuy",
    248: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    250: "Thai Cong 365,000 VND coffee membership card",
    253: "Sun PhuQuoc Airways 777X purchase agreement 13/12 (roundup covers it)",
    254: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    258: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    265: "Prime Minister's remarks on the US trade agreement at Da Nang conference 15/12",
    268: "Central Retail Viet Nam 9-month revenue",
    270: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    276: "MoF proposal of 0.2% tax on idle land",
    278: "Vietnam Airlines agreements exchanged in Miami 13/12",
    283: "Ho Chi Minh City Golden Brand 2026 programme articles, same day",
    286: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    289: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    292: "Thoi bao Ngan hang banking modernisation seminar 15/12 (same speaker)",
    293: "PNJ extraordinary general meeting 21/10",
    296: "Sun Group customer conference 2026-2027, 2027 plan",
    297: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    304: "Thaco industrial-park proposal at Da Nang conference 15/12",
    307: "PNJ extraordinary general meeting 21/10",
    309: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    311: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    312: "Sun Group customer conference 2026-2027, 2027 plan",
    316: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    331: "MoF proposal of 0.2% tax on idle land",
    337: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    339: "Sun Group customer conference 2026-2027, 2027 plan",
    340: "Sun Group customer conference 2026-2027, 2027 plan",
    342: "Quang Tri-T&T working session 19/10",
    343: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    377: "Da Nang master-plan and investment-promotion conference 15/12",
    407: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    412: "Techcombank 1.45 bn USD syndicated loan",
    419: "Sun PhuQuoc Airways 777X purchase agreement 13/12 (roundup covers it)",
    425: "Sun PhuQuoc Airways 777X purchase agreement 13/12 (roundup covers it)",
    427: "Thoi bao Ngan hang banking modernisation seminar 15/12",
    434: "PNJ extraordinary general meeting 21/10",
}
UNCERTAIN = {
    95: "Sun Group contractor commitment signing vs. APEC construction-site feature; "
    "may describe the same visit",
    101: "analysis of the Savan wind cluster three days after the Savan 2 signing; may restate the signing",
    109: "NHNN Region 15 appointment vs. Mekong regional appointments ceremony on the same day; unclear "
    "whether it is one ceremony",
    110: "NHNN Region 15 appointment vs. Mekong regional appointments ceremony on the same day; unclear "
    "whether it is one ceremony",
    151: "analysis of the Savan wind cluster three days after the Savan 2 signing; may restate the signing",
}
UNRELATED = {
    40,
    58,
    96,
    156,
    263,
    299,
    354,
    368,
    387,
    394,
    399,
    416,
    431,
    440,
    442,
    449,
    456,
    462,
    463,
    465,
    467,
    470,
    471,
    473,
    474,
    475,
    476,
    477,
    478,
    479,
    480,
    483,
    484,
}
REVIEWER = "claude-agent (LLM); not human-verified"


def decisions() -> list[dict[str, str]]:
    rows = [
        json.loads(line) for line in (OUT_DIR / "leakage_candidates.jsonl").read_text("utf-8").splitlines()
    ]
    tables = [
        (EXACT, "exact_duplicate"),
        (NEAR, "near_duplicate"),
        (SAME, "same_event"),
        (UNCERTAIN, "uncertain"),
    ]
    seen: set[int] = set()
    for table, _ in tables:
        overlap = seen & set(table)
        if overlap:
            raise SystemExit(f"pair indices decided twice: {sorted(overlap)}")
        seen |= set(table)
    if seen & UNRELATED:
        raise SystemExit(f"pair indices decided twice: {sorted(seen & UNRELATED)}")
    if max(seen | UNRELATED) >= len(rows):
        raise SystemExit("decision index beyond candidate list")
    out = []
    for i, row in enumerate(rows):
        relation, note, basis = "related_distinct", "shared topic, company or market only", "title_and_lead"
        for table, name in tables:
            if i in table:
                relation, note, basis = name, table[i], "title_lead_and_body"
        if i in UNRELATED:
            relation, note = "unrelated", "no substantive overlap beyond retrieval signal"
        out.append(
            {
                "pair_id": row["pair_id"],
                "candidate_index": i,
                "article_a": row["article_a"],
                "article_b": row["article_b"],
                "relation": relation,
                "note": note,
                "review_basis": basis,
                "reviewer": REVIEWER,
            }
        )
    return out


if __name__ == "__main__":
    rows = decisions()
    path = OUT_DIR / "leakage_review_decisions.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), "utf-8")
    from collections import Counter

    print(len(rows), Counter(r["relation"] for r in rows))
