"""Build the comparison artifact from evidence/run-*.json (spec 001 contract harness.md)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EVIDENCE = ROOT / "specs" / "001-llm-host-eval" / "evidence"


def load_runs() -> dict[tuple[str, str, int], dict]:
    runs = {}
    for path in sorted(EVIDENCE.glob("run-*.json")):
        rec = json.loads(path.read_text())
        runs[(rec["arm"], rec["domain"], rec.get("repeat", 1))] = rec
    return runs


def main() -> int:
    runs = load_runs()
    if not runs:
        print("no run-*.json evidence found", file=sys.stderr)
        return 1
    domains = sorted({d for _, d, _ in runs})
    arms = sorted({a for a, _, _ in runs})
    missing = []
    lines = ["# Backend comparison — llm-host eval (spec 001)", ""]
    json_out: dict = {"domains": {}, "variance_floor": {}}

    # variance floor: arm A repeat 1 vs 2 per domain
    lines.append("## Noise floor (arm A repeat variance)\n")
    for d in domains:
        a1, a2 = runs.get(("A", d, 1)), runs.get(("A", d, 2))
        if a1 and a2:
            m1 = {c["id"]: c["score"] for c in a1["cases"]}
            m2 = {c["id"]: c["score"] for c in a2["cases"]}
            shared = sorted(set(m1) & set(m2))
            diffs = [abs(m1[k] - m2[k]) for k in shared]
            floor = max(diffs) if diffs else 0.0
            mean1 = sum(m1.values()) / max(len(m1), 1)
            mean2 = sum(m2.values()) / max(len(m2), 1)
            json_out["variance_floor"][d] = {"max_case_delta": floor, "mean_delta": abs(mean1 - mean2)}
            lines.append(f"- **{d}**: max per-case |Δ| = {floor:.2f}, mean score |Δ| = {abs(mean1 - mean2):.3f} (A1 mean {mean1:.3f} vs A2 mean {mean2:.3f})")
        else:
            lines.append(f"- **{d}**: arm A repeat missing — no variance floor")
    lines.append("")

    for d in domains:
        case_ids = sorted({c["id"] for (a, dd, _), r in runs.items() if dd == d for c in r["cases"]})
        lines.append(f"## Domain: {d}\n")
        header = "| case | " + " | ".join(f"{a} score" for a in arms) + " | ΔB−A | ΔC−A | B attempts | A attempts |"
        lines.append(header)
        lines.append("|" + "---|" * (len(arms) + 4))
        domain_json = {}
        for cid in case_ids:
            row = {}
            for a in arms:
                rec = runs.get((a, d, 1))
                case = next((c for c in rec["cases"] if c["id"] == cid), None) if rec else None
                row[a] = case
            scores = {a: (c["score"] if c else None) for a, c in row.items()}
            delta_ba = round(scores.get("B", 0) - scores.get("A", 0), 2) if scores.get("A") is not None and scores.get("B") is not None else None
            delta_ca = round(scores.get("C", 0) - scores.get("A", 0), 2) if scores.get("A") is not None and scores.get("C") is not None else None
            att = {a: (c.get("correction_attempts") if c else None) for a, c in row.items()}
            flag = ""
            floor = json_out["variance_floor"].get(d, {}).get("max_case_delta", 0.0)
            if delta_ba is not None and delta_ba < 0 and abs(delta_ba) > max(floor, 0.05):
                flag = " ⚠ regression beyond noise"
            lines.append(
                f"| {cid} | " + " | ".join(f"{scores[a]:.2f}" if scores[a] is not None else "—" for a in arms)
                + f" | {delta_ba if delta_ba is not None else '—'} | {delta_ca if delta_ca is not None else '—'}"
                + f" | {att.get('B') if att.get('B') is not None else '—'} | {att.get('A') if att.get('A') is not None else '—'} |{flag}"
            )
            domain_json[cid] = {"scores": scores, "delta_B_minus_A": delta_ba, "delta_C_minus_A": delta_ca, "attempts": att}
            for a in arms:
                if row[a] is None:
                    missing.append((a, d, cid))
        lines.append("")
        # means + timing
        for a in arms:
            rec = runs.get((a, d, 1))
            if rec:
                n = len(rec["cases"])
                mean = sum(c["score"] for c in rec["cases"]) / max(n, 1)
                wall = sum(c["wall_s"] for c in rec["cases"])
                passed = sum(1 for c in rec["cases"] if c["passed"])
                lines.append(f"- arm **{a}** {d}: mean {mean:.3f}, passed {passed}/{n}, total wall {wall:.0f}s, crashes {rec['crashes']}")
        lines.append("")
        json_out["domains"][d] = domain_json

    if missing:
        lines.append("## Missing pairings\n")
        for a, d, cid in missing:
            lines.append(f"- arm {a} / {d}: case `{cid}` missing")
        lines.append("")

    (EVIDENCE / "comparison.md").write_text("\n".join(lines) + "\n")
    (EVIDENCE / "comparison.json").write_text(json.dumps(json_out, indent=2))
    print("wrote evidence/comparison.md + comparison.json")
    if missing:
        print(f"WARNING: {len(missing)} missing arm×case pairings", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
