"""Draw a fixed sample of written sentences for the author to review against the judge.

    python scripts/make_review_sample.py ibuprofeno --size 30

Every sentence the judge rejected goes in, plus a stratified random sample of accepted ones (seeded,
so the sample is reproducible). The file keeps each sentence, the judge's verdict and the content of the
facts it cites, so the review does not depend on out/ (which is not in git).
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bula.models import Fact  # noqa: E402
from bula.writing.briefs import fact_payload  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("drug")
    parser.add_argument("--size", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    facts = {f["id"]: Fact(**f) for f in json.loads((ROOT / "out" / f"{args.drug}.facts.json").read_text())["facts"]}
    sections = json.loads((ROOT / "out" / f"{args.drug}.sections.json").read_text())

    judged_out, accepted = [], defaultdict(list)
    for section in sections["sections"]:
        for n, s in enumerate(section["accepted"]):
            accepted[section["key"]].append((section["key"], f"a{n}", s, "supported", None))
        for n, r in enumerate(section["rejected"]):
            if r["reasons"] == ["unsupported"]:  # only judge rejections; rule rejections are not the judge's
                verdict = r["note"].split(":", 1)[0] if r.get("note") else "unsupported"
                judged_out.append((section["key"], f"r{n}", r["sentence"], verdict, r.get("note")))

    rng = random.Random(args.seed)
    remaining = args.size - len(judged_out)
    total = sum(len(v) for v in accepted.values())
    picked = []
    for key, items in accepted.items():  # proportional per section, at least one each
        k = max(1, round(remaining * len(items) / total))
        picked += rng.sample(items, min(k, len(items)))
    if len(picked) < remaining:  # rounding left a gap: top up from what was not picked
        rest = [item for items in accepted.values() for item in items if item not in picked]
        picked += rng.sample(rest, min(remaining - len(picked), len(rest)))
    picked = rng.sample(picked, min(remaining, len(picked)))

    items, used = [], {}
    for key, local, s, verdict, note in judged_out + picked:
        items.append({"id": f"{args.drug}:{key}:{local}", "section": key, "text": s["text"],
                      "fact_ids": s["fact_ids"], "judge": {"verdict": verdict, "note": note}})
        for fid in s["fact_ids"]:
            used[fid] = fact_payload(facts[fid])
    rng.shuffle(items)  # sections mixed, rejected ones not first

    sample = {"drug": args.drug, "version": 1, "seed": args.seed, "size": len(items),
              "source_run": {"usage": sections["usage"]}, "items": items, "facts": used}
    out = ROOT / "eval" / "samples" / f"{args.drug}-judge-v1.json"
    out.write_text(json.dumps(sample, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(items)} sentences ({len(judged_out)} rejected by the judge), {len(used)} facts -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
