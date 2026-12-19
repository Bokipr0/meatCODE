"""Backfill expert -> organization links from existing affiliation fields.

Default mode is a read-only preview. ``--apply`` inserts only conservative,
clearly classified organization candidates and fills only NULL
``experts.organization_id`` / ``experts.org_type`` fields. Ambiguous, noisy,
multi-organization, or unclassified values are held for review.

Last updated: 2026-11-21 21:08 UTC · Codex · initial guarded production/dev backfill.
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import re
import unicodedata
from pathlib import Path

import psycopg2
from dotenv import dotenv_values
from psycopg2.extras import RealDictCursor


COMPANY_LEGAL_RE = re.compile(
    r"\b(company|co\.?|ltd\.?|limited|inc\.?|corporation|corp\.?|gmbh|llc|"
    r"plc|s\.a\.?)\b|\b(AS|AG)$",
    re.I,
)
COMPANY_WEAK_RE = re.compile(r"\b(group|industr(?:y|ies)|biotech)\b", re.I)
NGO_GOV_RE = re.compile(
    r"\b(ministry|government|bureau|authority|administration|council|agency|"
    r"association|federation|foundation|commission|secretariat|cooperative extension|"
    r"department of primary industries)\b",
    re.I,
)
ACADEMY_RE = re.compile(
    r"\b(university|universit[aäàéy]|université|universidad|universidade|università|"
    r"universiteit|institut(?:e|o)?|academy|academia|college|school|hospital|clinic|"
    r"laborator|research cent(?:er|re)|research service|research station|"
    r"research organisation|research organization|scientific research|"
    r"medical cent(?:er|re)|tu |ku |inrae|usda-ars|csiro|rothamsted research)\b",
    re.I,
)
NOISY_RE = re.compile(r"@|;|electronic address|\b\d{5,}\b|\s/\s", re.I)


def normalize(value: str | None) -> str:
    ascii_value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", ascii_value.lower())


def clean_candidate(value: str | None) -> tuple[str | None, str | None]:
    if not value or not value.strip():
        return None, "missing"
    cleaned = " ".join(value.split()).strip(" .")
    if len(cleaned) > 120:
        return None, "too_long"
    if NOISY_RE.search(cleaned):
        return None, "noisy_or_multiple"
    if len(normalize(cleaned)) < 3:
        return None, "too_short"
    return cleaned, None


def infer_type(name: str) -> str | None:
    # Legal company suffixes beat institutional words; otherwise public/academic
    # indicators beat weak commercial words such as "industry".
    if COMPANY_LEGAL_RE.search(name):
        return "company"
    if NGO_GOV_RE.search(name):
        return "ngo_gov"
    if ACADEMY_RE.search(name):
        return "academy"
    if COMPANY_WEAK_RE.search(name):
        return "company"
    return None


def mode_or_none(values: list[str]) -> str | None:
    counts = collections.Counter(v.strip() for v in values if v and v.strip())
    if not counts:
        return None
    ordered = counts.most_common()
    if len(ordered) > 1 and ordered[0][1] == ordered[1][1]:
        return None
    return ordered[0][0]


def run(env_path: Path, apply: bool, review_output: Path | None = None) -> dict:
    url = dotenv_values(env_path).get("DATABASE_URL")
    if not url:
        raise RuntimeError(f"DATABASE_URL is missing from {env_path}")
    conn = psycopg2.connect(url, connect_timeout=20, application_name="expert_org_backfill")
    conn.autocommit = False
    if not apply:
        conn.set_session(readonly=True)
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SET LOCAL statement_timeout='60s'")
            if apply:
                cur.execute("SET LOCAL lock_timeout='10s'")
                cur.execute("LOCK TABLE organizations, experts IN SHARE ROW EXCLUSIVE MODE")

            cur.execute("SELECT * FROM experts ORDER BY id")
            before = {row["id"]: dict(row) for row in cur.fetchall()}
            cur.execute("SELECT * FROM organizations ORDER BY id")
            orgs_before = {row["id"]: dict(row) for row in cur.fetchall()}
            org_by_norm = {normalize(row["name"]): row for row in orgs_before.values()}

            held = collections.Counter()
            held_rows: list[dict] = []
            candidates: dict[str, dict] = {}
            eligible_by_expert: dict[int, str] = {}
            already_linked = 0

            for expert in before.values():
                if expert["organization_id"] is not None:
                    already_linked += 1
                    continue
                raw, reason = clean_candidate(expert.get("current_org"))
                if raw is None:
                    raw, fallback_reason = clean_candidate(expert.get("affiliation"))
                    reason = fallback_reason if raw is None else None
                if raw is None:
                    held[reason or "missing"] += 1
                    held_rows.append({
                        "expert_id": expert["id"], "expert_name": expert["name"],
                        "reason": reason or "missing", "current_org": expert.get("current_org") or "",
                        "affiliation": expert.get("affiliation") or "",
                    })
                    continue
                key = normalize(raw)
                record = candidates.setdefault(
                    key,
                    {"names": [], "countries": [], "declared_types": [], "expert_ids": []},
                )
                record["names"].append(raw)
                if expert.get("country"):
                    record["countries"].append(expert["country"])
                if expert.get("org_type"):
                    record["declared_types"].append(str(expert["org_type"]))
                record["expert_ids"].append(expert["id"])
                eligible_by_expert[expert["id"]] = key

            planned: dict[str, dict] = {}
            for key, record in candidates.items():
                canonical_name = collections.Counter(record["names"]).most_common(1)[0][0]
                declared = set(record["declared_types"])
                if len(declared) > 1:
                    held["conflicting_declared_types"] += len(record["expert_ids"])
                    for expert_id in record["expert_ids"]:
                        expert = before[expert_id]
                        held_rows.append({"expert_id": expert_id, "expert_name": expert["name"],
                                          "reason": "conflicting_declared_types", "current_org": expert.get("current_org") or "",
                                          "affiliation": expert.get("affiliation") or ""})
                    continue
                org_type = next(iter(declared), None) or infer_type(canonical_name)
                existing = org_by_norm.get(key)
                if existing:
                    org_type = str(existing["org_type"])
                if not org_type:
                    held["unclassified"] += len(record["expert_ids"])
                    for expert_id in record["expert_ids"]:
                        expert = before[expert_id]
                        held_rows.append({"expert_id": expert_id, "expert_name": expert["name"],
                                          "reason": "unclassified", "current_org": expert.get("current_org") or "",
                                          "affiliation": expert.get("affiliation") or ""})
                    continue
                if declared and existing and next(iter(declared)) != str(existing["org_type"]):
                    held["existing_type_conflict"] += len(record["expert_ids"])
                    for expert_id in record["expert_ids"]:
                        expert = before[expert_id]
                        held_rows.append({"expert_id": expert_id, "expert_name": expert["name"],
                                          "reason": "existing_type_conflict", "current_org": expert.get("current_org") or "",
                                          "affiliation": expert.get("affiliation") or ""})
                    continue
                planned[key] = {
                    "name": existing["name"] if existing else canonical_name,
                    "org_type": org_type,
                    "country": existing["country"] if existing else mode_or_none(record["countries"]),
                    "expert_ids": record["expert_ids"],
                    "existing_id": existing["id"] if existing else None,
                }

            inserted_ids: list[int] = []
            linked_ids: list[int] = []
            types_filled = 0
            if apply:
                for key in sorted(planned):
                    item = planned[key]
                    org_id = item["existing_id"]
                    if org_id is None:
                        cur.execute(
                            """INSERT INTO organizations(name,org_type,country,description)
                               VALUES (%s,%s::expert_org_type,%s,%s) RETURNING id""",
                            (
                                item["name"], item["org_type"], item["country"],
                                "Imported from expert affiliation data; organization identity and metadata "
                                "should be verified before external use.",
                            ),
                        )
                        org_id = cur.fetchone()["id"]
                        inserted_ids.append(org_id)
                    ids = item["expert_ids"]
                    cur.execute(
                        """UPDATE experts
                           SET organization_id=%s,
                               org_type=COALESCE(org_type,%s::expert_org_type),
                               updated_at=now()
                           WHERE id=ANY(%s) AND organization_id IS NULL
                           RETURNING id, (org_type=%s::expert_org_type) AS type_matches""",
                        (org_id, item["org_type"], ids, item["org_type"]),
                    )
                    updated = cur.fetchall()
                    linked_ids.extend(row["id"] for row in updated)
                    types_filled += sum(1 for row in updated if before[row["id"]]["org_type"] is None)

                cur.execute("SELECT * FROM experts ORDER BY id")
                after = {row["id"]: dict(row) for row in cur.fetchall()}
                cur.execute("SELECT * FROM organizations ORDER BY id")
                orgs_after = {row["id"]: dict(row) for row in cur.fetchall()}
                assert len(after) == len(before), "Expert row count changed"
                assert len(orgs_after) == len(orgs_before) + len(inserted_ids), "Organization count mismatch"
                for expert_id, old in before.items():
                    new = after[expert_id]
                    if expert_id not in linked_ids:
                        assert new == old, f"Unrelated expert {expert_id} changed"
                        continue
                    assert old["organization_id"] is None and new["organization_id"] is not None
                    for column, old_value in old.items():
                        if column in ("organization_id", "org_type", "updated_at"):
                            continue
                        assert new[column] == old_value, f"Unexpected change to experts.{column}"
                cur.execute(
                    """SELECT count(*) FROM experts e LEFT JOIN organizations o ON o.id=e.organization_id
                       WHERE e.organization_id IS NOT NULL AND o.id IS NULL"""
                )
                assert cur.fetchone()["count"] == 0, "Dangling organization link"
                conn.commit()
            else:
                conn.rollback()

            planned_links = sum(len(item["expert_ids"]) for item in planned.values())
            if review_output:
                review_output.parent.mkdir(parents=True, exist_ok=True)
                with review_output.open("w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(handle, fieldnames=("expert_id", "expert_name", "reason", "current_org", "affiliation"))
                    writer.writeheader()
                    writer.writerows(sorted(held_rows, key=lambda row: (row["reason"], int(row["expert_id"]))))

            return {
                "environment_file": str(env_path),
                "mode": "apply" if apply else "preview",
                "experts_total": len(before),
                "organizations_before": len(orgs_before),
                "already_linked": already_linked,
                "planned_links": planned_links,
                "planned_new_organizations": sum(1 for item in planned.values() if item["existing_id"] is None),
                "held_experts": sum(held.values()),
                "held_reasons": dict(sorted(held.items())),
                "review_output": str(review_output) if review_output else None,
                "linked": len(linked_ids) if apply else 0,
                "inserted_organizations": len(inserted_ids) if apply else 0,
                "expert_types_filled": types_filled if apply else 0,
            }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", type=Path, required=True, help=".env file holding DATABASE_URL")
    parser.add_argument("--apply", action="store_true", help="Commit the verified backfill")
    parser.add_argument("--review-output", type=Path, help="Write held records to a CSV review queue")
    args = parser.parse_args()
    print(json.dumps(run(args.env, args.apply, args.review_output), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
