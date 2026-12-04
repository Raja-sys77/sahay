#!/usr/bin/env python3
"""Validate hardware/BOM.csv, total each section and reconcile it with the KiCad BOM.

    python3 tools/bom_totals.py            # print the report
    python3 tools/bom_totals.py --write    # also refresh the block in BOM_NOTES.md

Exit code 1 if a row breaks a BOM rule or the refs differ from BOM_kicad.csv.
Refresh the KiCad export first:
    kicad-cli sch export bom --fields 'Reference,Value,Footprint,QUANTITY,DNP' \
        --group-by 'Value,Footprint,DNP' --ref-range-delimiter '' \
        -o hardware/BOM_kicad.csv hardware/sahay.kicad_sch
"""
import csv
import sys
from decimal import Decimal
from pathlib import Path

HW = Path(__file__).resolve().parents[1] / "hardware"
SECTIONS = ("PROTOTYPE", "OPTIONAL", "PHASE 2", "OWNED")
BEGIN, END = "<!-- totals:begin -->", "<!-- totals:end -->"


def read(name):
    with (HW / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def check(rows):
    errors = []
    for n, r in enumerate(rows, start=2):
        unit, total = r["unit price ₹"], r["total ₹"]
        if r["section"] not in SECTIONS:
            errors.append(f"line {n}: unknown section {r['section']!r}")
        if r["price status"] == "VERIFIED":
            if not (unit and total and r["link or bill reference"] and r["date"]):
                errors.append(f"line {n}: VERIFIED needs unit, total, link and date")
            elif Decimal(unit) * int(r["qty"]) != Decimal(total):
                errors.append(f"line {n}: qty x unit != total")
        elif r["price status"] != "UNVERIFIED" or unit or total:
            errors.append(f"line {n}: a row that is not VERIFIED must carry no price")
    return errors


def amount(rows):
    return sum((Decimal(r["total ₹"]) for r in rows if r["total ₹"]), Decimal("0"))


def totals_table(rows):
    out = ["| Section | Lines | Priced | UNVERIFIED | Priced total (₹) |", "|---|---:|---:|---:|---:|"]

    def line(label, sel):
        priced = sum(1 for r in sel if r["total ₹"])
        out.append(f"| {label} | {len(sel)} | {priced} | {len(sel) - priced} | {amount(sel):,.2f} |")

    by = {s: [r for r in rows if r["section"] == s] for s in SECTIONS}
    for s in SECTIONS:
        line(s, by[s])
    line("PHASE 2, only lines not already in OPTIONAL", [r for r in by["PHASE 2"] if r["reuses optional"] != "yes"])
    line("PROTOTYPE + OPTIONAL", by["PROTOTYPE"] + by["OPTIONAL"])
    return "\n".join(out)


def reconcile(rows, kicad):
    sch = [ref for k in kicad for ref in k["Reference"].replace(" ", "").split(",") if ref]
    bom = [ref for r in rows for ref in r["refs"].split()]
    out = [f"KiCad references: {len(sch)}. References listed in BOM.csv: {len(bom)}."]
    problems = [f"in KiCad, missing from BOM.csv: {x}" for x in sorted(set(sch) - set(bom))]
    problems += [f"in BOM.csv, not in KiCad: {x}" for x in sorted(set(bom) - set(sch))]
    problems += [f"listed twice in BOM.csv: {x}" for x in sorted({x for x in bom if bom.count(x) > 1})]
    out += problems or ["Reference match: every KiCad part is on exactly one BOM.csv line."]
    extra = [f"- {r['section']}: {r['item']}" for r in rows if not r["refs"]]
    out += ["", "BOM.csv lines with no schematic symbol:", *extra]
    return "\n".join(out), problems


def main():
    rows = read("BOM.csv")
    errors = check(rows)
    report, problems = reconcile(rows, read("BOM_kicad.csv"))
    block = f"{totals_table(rows)}\n\n{report}"
    print(block)
    for e in errors:
        print("ERROR:", e)
    if "--write" in sys.argv and not errors:
        notes = HW / "BOM_NOTES.md"
        head, rest = notes.read_text(encoding="utf-8").split(BEGIN)
        tail = rest.split(END)[1]
        notes.write_text(f"{head}{BEGIN}\n{block}\n{END}{tail}", encoding="utf-8")
    return 1 if errors or problems else 0


if __name__ == "__main__":
    sys.exit(main())
