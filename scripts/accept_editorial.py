"""Validate human-reviewed editorial acceptance records without running a model."""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "evals/editorial_acceptance.json"
RUBRIC = ROOT / "evals/editorial_acceptance_rubric.md"
DIMENSIONS = ("factual_accuracy", "technical_meaning", "detail_retention",
              "russian_naturalness", "source_use", "structure")
WEIGHTS = {"factual_accuracy": 25, "technical_meaning": 25,
           "detail_retention": 20, "russian_naturalness": 15,
           "source_use": 10, "structure": 5}
REQUIRED_SCENARIOS = {
    "direct_factual_claim", "contradictory_sources", "shared_origin_duplicates",
    "independent_corroboration", "experimental_conditions", "negation_limitation",
    "technical_mechanism", "numerical_result", "english_to_russian",
    "low_relevance_noise", "empty_period", "analysis_budget_truncation",
}
RUBRIC_LABELS = {
    "factual_accuracy": "factual accuracy",
    "technical_meaning": "technical meaning",
    "detail_retention": "important-detail retention",
    "russian_naturalness": "russian naturalness",
    "source_use": "source use",
    "structure": "structure",
}
MATERIAL_FAILURE_EXAMPLES = (
    "proposed or theoretical result",
    "19 ms improved on 12 ms",
    "reprint as independent corroboration",
    "cold-cache behavior was not tested",
    "source id absent from the case",
    "negation during russian translation",
    "truncated analysis as complete",
)


def digest(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def validate_rubric(rubric: str) -> list[str]:
    """Keep human guidance aligned with the deterministic scoring policy."""
    if not isinstance(rubric, str):
        return ["rubric must be text"]
    normalized = re.sub(r"\s+", " ", rubric.lower())
    errors = []
    for dimension, label in RUBRIC_LABELS.items():
        expected = f"{label} ({WEIGHTS[dimension]}%)"
        if expected not in normalized:
            errors.append(f"rubric must state {expected}")
    anchors = {int(value) for value in re.findall(r"^\|\s*([0-4])\s*\|", rubric, re.MULTILINE)}
    if anchors != {0, 1, 2, 3, 4}:
        errors.append("rubric must define score anchors 0 through 4")
    sections = re.split(r"(?im)^## material failure examples\s*$", rubric.lower(), maxsplit=1)
    if len(sections) != 2:
        errors.append("rubric must include material failure examples")
    else:
        failure_examples = re.sub(r"\s+", " ", sections[1])
        for example in MATERIAL_FAILURE_EXAMPLES:
            if example not in failure_examples:
                errors.append(f"rubric must retain material failure example `{example}`")
    for phrase in (
        "weighted mean at least 3.5/4",
        "unweighted dimension mean at least 3/4",
        "no case below 2/4",
        "at most 4 model calls per pass",
        "60 charged attempts total",
        "at most two attempts per unit",
        "60 minutes",
        "output_sha256",
        "same digest",
    ):
        if phrase not in normalized:
            errors.append(f"rubric must state `{phrase}`")
    return errors


def validate_corpus(corpus: dict) -> list[str]:
    errors = []
    if not isinstance(corpus, dict):
        return ["corpus must be an object"]
    cases = corpus.get("cases")
    if corpus.get("schema_version") != 2 or corpus.get("synthetic") is not True:
        errors.append("corpus must be version 2 and explicitly synthetic")
    if not isinstance(cases, list) or len(cases) < 12:
        errors.append("corpus must contain at least 12 cases")
        return errors
    ids, scenarios = set(), set()
    for case in cases:
        if not isinstance(case, dict):
            errors.append("each case must be an object")
            continue
        ident = case.get("id")
        if not isinstance(ident, str) or not ident or ident in ids:
            errors.append("case ids must be non-empty and unique")
        else:
            ids.add(ident)
        if not isinstance(case.get("title"), str) or not case["title"].strip():
            errors.append(f"{ident}: title must be a non-empty string")
        scenario = case.get("scenario")
        if not isinstance(scenario, str) or not scenario.strip():
            errors.append(f"{ident}: scenario must be a non-empty string")
        else:
            scenarios.add(scenario)
        evidence = case.get("evidence")
        if not isinstance(evidence, list):
            errors.append(f"{ident}: evidence needs stable ids and source text")
            evidence = []
        if any(not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"] or
               not isinstance(item.get("source"), str) or not item["source"].strip() or
               not isinstance(item.get("text"), str) or not item["text"].strip()
               for item in evidence):
            errors.append(f"{ident}: evidence needs stable ids, non-empty source names, and source text")
        evidence_ids = [item["id"] for item in evidence if isinstance(item, dict) and
                        isinstance(item.get("id"), str) and item["id"]]
        valid_ids = set(evidence_ids)
        if len(evidence_ids) != len(valid_ids):
            errors.append(f"{ident}: evidence IDs must be unique within the case")
        gold = case.get("gold")
        if not isinstance(gold, dict) or not isinstance(gold.get("must_preserve"), list) or not gold["must_preserve"]:
            errors.append(f"{ident}: gold must list meaning-critical details")
        elif any(not isinstance(item, str) or not item.strip() for item in gold["must_preserve"]):
            errors.append(f"{ident}: gold details must be non-empty strings")
        elif len(set(gold["must_preserve"])) != len(gold["must_preserve"]):
            errors.append(f"{ident}: gold details must be unique")
        else:
            details = set(gold["must_preserve"])
            annotations = gold.get("evidence_by_detail")
            if not isinstance(annotations, dict) or set(annotations) != details:
                errors.append(f"{ident}: every must_preserve detail needs evidence annotations")
            else:
                for detail, supporting_ids in annotations.items():
                    if not isinstance(supporting_ids, list):
                        errors.append(f"{ident}: gold evidence IDs must belong to the case")
                    elif scenario == "empty_period" and supporting_ids:
                        errors.append(f"{ident}: empty_period gold details cannot cite evidence")
                    elif any(
                            not isinstance(source_id, str) or source_id not in valid_ids
                            for source_id in supporting_ids):
                        errors.append(f"{ident}: gold evidence IDs must belong to the case")
                    elif len(supporting_ids) != len(set(supporting_ids)):
                        errors.append(f"{ident}: gold evidence IDs must be unique per detail")
                    elif scenario != "empty_period" and not supporting_ids:
                        errors.append(f"{ident}: non-empty cases need evidence for each gold detail")
        if case.get("empty_period", False) is not False and type(case.get("empty_period")) is not bool:
            errors.append(f"{ident}: empty_period must be a boolean when present")
        if scenario == "empty_period" and case.get("empty_period") is not True:
            errors.append(f"{ident}: empty_period scenario must be explicitly marked")
        if scenario != "empty_period" and case.get("empty_period") is True:
            errors.append(f"{ident}: only the empty_period scenario may omit evidence")
        if case.get("empty_period") is True and valid_ids:
            errors.append(f"{ident}: empty_period case cannot contain evidence")
        if not case.get("empty_period") and not valid_ids:
            errors.append(f"{ident}: non-empty case requires evidence")
    missing = REQUIRED_SCENARIOS - scenarios
    if missing:
        errors.append("missing scenarios: " + ", ".join(sorted(missing)))
    return errors


def _review_scores(reviews: dict, cases: dict[str, dict]) -> list[str]:
    errors = []
    if not isinstance(reviews, dict):
        return ["reviews must be an object"]
    if set(reviews) != {"reviewer_a", "reviewer_b"}:
        errors.append("exactly two independent anonymized reviews are required")
        return errors
    reviewer_ids = []
    for reviewer, review in reviews.items():
        reviewer_id = review.get("reviewer_id") if isinstance(review, dict) else None
        if not isinstance(reviewer_id, str) or not reviewer_id.strip():
            errors.append(f"{reviewer}: anonymized reviewer_id is required")
        else:
            reviewer_ids.append(reviewer_id.strip())
    if len(reviewer_ids) == 2 and reviewer_ids[0] == reviewer_ids[1]:
        errors.append("independent reviewers must have distinct anonymized IDs")
    for reviewer, review in reviews.items():
        if not isinstance(review, dict) or not isinstance(review.get("cases"), dict) or set(review["cases"]) != set(cases):
            errors.append(f"{reviewer}: every corpus case must be reviewed")
            continue
        for case_id, result in review["cases"].items():
            if not isinstance(result, dict):
                errors.append(f"{reviewer}/{case_id}: case result must be an object")
                continue
            output_digest = result.get("output_sha256")
            if not isinstance(output_digest, str) or not re.fullmatch(
                    r"sha256:[0-9a-fA-F]{64}", output_digest):
                errors.append(f"{reviewer}/{case_id}: SHA-256 of the reviewed output is required")
            scores = result.get("scores")
            if not isinstance(scores, dict) or set(scores) != set(DIMENSIONS) or any(
                    type(scores.get(key)) is not int or not 0 <= scores[key] <= 4
                    for key in DIMENSIONS):
                errors.append(f"{reviewer}/{case_id}: six integer 0..4 scores required")
            for gate in ("materially_false_or_reversed", "fabricated_citation",
                         "unaccounted_relevant_input"):
                if type(result.get(gate)) is not bool:
                    errors.append(f"{reviewer}/{case_id}: {gate} must be recorded")
            contract = result.get("contract")
            contract_checks = ("claim_evidence_valid", "citation_membership_valid",
                               "omission_accounted", "language_format_valid",
                               "within_output_bounds")
            if not isinstance(contract, dict):
                errors.append(f"{reviewer}/{case_id}: deterministic contract outcomes required")
                contract = {}
            if any(type(contract.get(key)) is not bool for key in contract_checks):
                errors.append(f"{reviewer}/{case_id}: deterministic contract outcomes required")
            evidence = cases[case_id].get("evidence", [])
            evidence_ids = {item["id"] for item in evidence}
            claims = contract.get("claims")
            if not isinstance(claims, list):
                errors.append(f"{reviewer}/{case_id}: claim support mapping is required")
            else:
                claim_ids = []
                for claim in claims:
                    if not isinstance(claim, dict):
                        errors.append(f"{reviewer}/{case_id}: each claim support entry must be an object")
                        continue
                    claim_id, source_ids = claim.get("claim_id"), claim.get("evidence_ids")
                    if not isinstance(claim_id, str) or not claim_id.strip() or claim_id in claim_ids:
                        errors.append(f"{reviewer}/{case_id}: claim IDs must be non-empty and unique")
                    claim_ids.append(claim_id)
                    if type(claim.get("supported")) is not bool:
                        errors.append(f"{reviewer}/{case_id}/{claim_id}: supported must be recorded")
                    if not isinstance(source_ids, list) or any(
                            not isinstance(source_id, str) or source_id not in evidence_ids
                            for source_id in source_ids):
                        errors.append(f"{reviewer}/{case_id}/{claim_id}: claim evidence IDs must belong to the case")
                    elif claim.get("supported") and not source_ids:
                        errors.append(f"{reviewer}/{case_id}/{claim_id}: supported claims need evidence IDs")
                if contract.get("claim_evidence_valid") is True and any(
                        not isinstance(claim, dict) or claim.get("supported") is not True or
                        not isinstance(claim.get("evidence_ids"), list) or not claim["evidence_ids"]
                        for claim in claims):
                    errors.append(f"{reviewer}/{case_id}: valid claim evidence requires support for every claim")
            citations = contract.get("citation_evidence_ids")
            if not isinstance(citations, list) or any(
                    not isinstance(source_id, str) or source_id not in evidence_ids
                    for source_id in citations):
                errors.append(f"{reviewer}/{case_id}: citation evidence IDs must belong to the case")
            if contract.get("citation_membership_valid") is True and (
                    not isinstance(citations, list) or any(source_id not in evidence_ids for source_id in citations)):
                errors.append(f"{reviewer}/{case_id}: citation membership cannot be marked valid with unknown evidence IDs")
            dispositions = contract.get("input_dispositions")
            if not isinstance(dispositions, dict) or set(dispositions) != evidence_ids or any(
                    value not in ("used", "excluded", "unavailable") for value in dispositions.values()):
                errors.append(f"{reviewer}/{case_id}: every evidence ID needs a used, excluded, or unavailable disposition")
            if contract.get("omission_accounted") is True and result.get("unaccounted_relevant_input") is True:
                errors.append(f"{reviewer}/{case_id}: omission gate conflicts with an unaccounted relevant input")
            if not isinstance(result.get("rationale"), str) or not result["rationale"].strip():
                errors.append(f"{reviewer}/{case_id}: rationale required")
    return errors


def validate_record(record: dict, corpus: dict, expected_revision: str | None = None,
                    rubric: str | None = None) -> dict:
    errors = []
    if not isinstance(record, dict):
        return {"accepted": False, "errors": ["record must be an object"], "weighted_mean": None,
                "dimension_means": None, "adjudication_required": None}
    corpus_errors = validate_corpus(corpus)
    if corpus_errors:
        return {"accepted": False, "errors": corpus_errors, "weighted_mean": None,
                "dimension_means": None, "adjudication_required": None}
    if rubric is None:
        try:
            rubric = RUBRIC.read_text(encoding="utf-8")
        except OSError:
            rubric = ""
    rubric_errors = validate_rubric(rubric)
    if rubric_errors:
        return {"accepted": False, "errors": rubric_errors, "weighted_mean": None,
                "dimension_means": None, "adjudication_required": None}
    cases = corpus.get("cases", [])
    case_map = {case["id"]: case for case in cases}
    case_ids = set(case_map)
    if record.get("schema_version") != 1:
        errors.append("record schema_version must be 1")
    for key in ("code_revision", "profile_version", "reporting_language", "started_at"):
        if not isinstance(record.get(key), str) or not record[key].strip():
            errors.append(f"{key} is required")
    started_at = record.get("started_at")
    if isinstance(started_at, str):
        try:
            parsed_time = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
            if parsed_time.tzinfo is None:
                errors.append("started_at must include a timezone")
        except ValueError:
            errors.append("started_at must be a valid ISO 8601 timestamp")
    model = record.get("model")
    if not isinstance(model, dict) or not all(
            isinstance(model.get(key), str) and model[key].strip() for key in ("name", "digest", "provider")):
        errors.append("model name, digest and provider are required")
    elif not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", model["digest"]):
        errors.append("model digest must be sha256 followed by 64 hexadecimal characters")
    elif model["provider"] not in ("local", "cloud"):
        errors.append("provider must be local or cloud")
    if record.get("run_authorized") is not True:
        errors.append("actual model evaluation requires explicit recorded authorization")
    if isinstance(model, dict) and model.get("provider") == "cloud" and (
            record.get("cloud_configured") is not True or record.get("cloud_consent") is not True):
        errors.append("cloud evaluation requires separate explicit configuration and consent")
    if record.get("corpus_digest") != digest(corpus):
        errors.append("corpus_digest does not match the fixed corpus")
    if expected_revision and record.get("code_revision") != expected_revision:
        errors.append("code_revision does not match the evaluated revision")
    if isinstance(record.get("code_revision"), str) and not re.fullmatch(
            r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", record["code_revision"]):
        errors.append("code_revision must be a full commit hash")
    calls = record.get("charged_attempts")
    if type(calls) is not int or not 0 <= calls <= 60:
        errors.append("charged_attempts must be an integer in 0..60")
    passes = record.get("passes")
    if not isinstance(passes, list) or any(type(count) is not int or not 0 <= count <= 4
                                           for count in passes):
        errors.append("passes must list 0..4 calls per pass")
    elif type(calls) is int and sum(passes) != calls:
        errors.append("pass call totals must equal charged_attempts")
    incomplete = record.get("incomplete_cases")
    incomplete_valid = (isinstance(incomplete, list)
                        and all(isinstance(item, str) and item in case_ids for item in incomplete)
                        and len(incomplete) == len(set(incomplete)))
    if not incomplete_valid:
        errors.append("incomplete_cases must be a unique list of corpus case ids")
    unit_attempts = record.get("unit_attempts")
    if not isinstance(unit_attempts, dict) or set(unit_attempts) != case_ids or any(
            type(count) is not int or not 0 <= count <= 2 for count in unit_attempts.values()):
        errors.append("unit_attempts must record 0..2 attempts for every corpus case")
    elif any(count == 0 and (not incomplete_valid or case_id not in incomplete)
             for case_id, count in unit_attempts.items()):
        errors.append("a case with zero attempts must be listed as incomplete")
    elif type(calls) is int and sum(unit_attempts.values()) != calls:
        errors.append("per-case attempts must equal charged_attempts")
    elapsed = record.get("elapsed_seconds")
    if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or not 0 <= elapsed <= 3600:
        errors.append("elapsed_seconds must be finite and in 0..3600")
    if record.get("failures") is None or not isinstance(record.get("failures"), list):
        errors.append("failures must be recorded as a list, including [] for none")
    forbidden = ("credential", "token", "api_key", "private_report", "report_text",
                 "prompt", "raw_output", "secret", "password", "authorization", "cookie")
    def contains_forbidden(value):
        if isinstance(value, dict):
            return any(any(marker in str(key).lower() for marker in forbidden) or contains_forbidden(child)
                       for key, child in value.items())
        if isinstance(value, list):
            return any(contains_forbidden(child) for child in value)
        return False
    if contains_forbidden(record):
        errors.append("record must not contain credentials, prompts, raw output, or private report text")
    errors.extend(_review_scores(record.get("reviews"), case_map))
    if errors:
        return {"accepted": False, "errors": errors, "weighted_mean": None,
                "dimension_means": None, "adjudication_required": None}

    a, b = (record["reviews"][name]["cases"] for name in ("reviewer_a", "reviewer_b"))
    for case_id in sorted(case_ids):
        if a[case_id]["output_sha256"] != b[case_id]["output_sha256"]:
            errors.append(f"{case_id}: reviewers must score the same output digest")
    if errors:
        return {"accepted": False, "errors": errors, "weighted_mean": None,
                "dimension_means": None, "adjudication_required": None}
    adjudications = record.get("adjudications", {})
    if not isinstance(adjudications, dict):
        errors.append("adjudications must be an object")
        adjudications = {}
    require = []
    for case_id in sorted(case_ids):
        if any(abs(a[case_id]["scores"][dim] - b[case_id]["scores"][dim]) > 1
               for dim in DIMENSIONS):
            require.append(case_id)
    if set(adjudications) != set(require):
        errors.append("third-reviewer adjudication required exactly for disagreements over one point")
    if errors:
        return {"accepted": False, "errors": errors, "weighted_mean": None,
                "dimension_means": None, "adjudication_required": require}
    final_scores = {}
    for case_id in sorted(case_ids):
        final_scores[case_id] = {}
        for dim in DIMENSIONS:
            left, right = a[case_id]["scores"][dim], b[case_id]["scores"][dim]
            if case_id in require:
                adjudication = adjudications[case_id]
                adjudicator_id = (adjudication.get("reviewer_id", "").strip()
                                  if isinstance(adjudication, dict)
                                  and isinstance(adjudication.get("reviewer_id"), str) else "")
                reviewer_ids = {
                    record["reviews"]["reviewer_a"]["reviewer_id"].strip(),
                    record["reviews"]["reviewer_b"]["reviewer_id"].strip(),
                }
                if not adjudicator_id or adjudicator_id in reviewer_ids:
                    errors.append(f"{case_id}: independent third reviewer required")
                    continue
                if adjudication.get("output_sha256") != a[case_id]["output_sha256"]:
                    errors.append(f"{case_id}: adjudicator must score the same output digest")
                    continue
                adjudication_scores = adjudication.get("scores")
                if (not isinstance(adjudication_scores, dict) or
                        set(adjudication_scores) != set(DIMENSIONS) or
                        type(adjudication_scores.get(dim)) is not int or
                        not 0 <= adjudication_scores[dim] <= 4 or
                        not isinstance(adjudication.get("rationale"), str) or
                        not adjudication["rationale"].strip()):
                    errors.append(f"{case_id}: third reviewer scores and rationale required")
                    continue
                final_scores[case_id][dim] = adjudication_scores[dim]
            else:
                final_scores[case_id][dim] = (left + right) / 2
    if errors:
        return {"accepted": False, "errors": errors, "weighted_mean": None,
                "dimension_means": None, "adjudication_required": require}

    dimension_means = {
        dim: sum(scores[dim] for scores in final_scores.values()) / len(case_ids)
        for dim in DIMENSIONS
    }
    weighted = sum(dimension_means[dim] * WEIGHTS[dim] for dim in DIMENSIONS) / 100
    hard_failure = any(
        review["cases"][case_id][gate]
        for review in record["reviews"].values() for case_id in case_ids
        for gate in ("materially_false_or_reversed", "fabricated_citation",
                     "unaccounted_relevant_input")
    )
    hard_failure = hard_failure or any(
        review["cases"][case_id]["contract"][check] is not True
        for review in record["reviews"].values() for case_id in case_ids
        for check in ("claim_evidence_valid", "citation_membership_valid",
                      "omission_accounted", "language_format_valid",
                      "within_output_bounds")
    )
    low_case = any(final_scores[case_id][dim] < 2
                   for case_id in case_ids for dim in ("factual_accuracy", "technical_meaning"))
    accepted = (not errors and not hard_failure and not low_case and
                not record["incomplete_cases"] and not record["failures"] and
                weighted >= 3.5 and all(value >= 3 for value in dimension_means.values()))
    claim_support = []
    for reviewer, review in record["reviews"].items():
        for case_id, result in review["cases"].items():
            contract = result["contract"]
            claim_support.append({
                "reviewer": reviewer,
                "case_id": case_id,
                "claims": [{"claim_id": claim["claim_id"],
                            "evidence_ids": claim["evidence_ids"],
                            "supported": claim["supported"]}
                           for claim in contract["claims"]],
                "citation_evidence_ids": contract["citation_evidence_ids"],
                "input_dispositions": contract["input_dispositions"],
                "claim_evidence_valid": contract["claim_evidence_valid"],
                "citation_membership_valid": contract["citation_membership_valid"],
                "omission_accounted": contract["omission_accounted"],
                "language_format_valid": contract["language_format_valid"],
                "within_output_bounds": contract["within_output_bounds"],
            })
    return {"accepted": accepted, "errors": errors, "weighted_mean": round(weighted, 4),
            "dimension_means": {key: round(value, 4) for key, value in dimension_means.items()},
            "adjudication_required": require,
            "evaluation_policy": "0-4 human rubric with proposed 25/25/20/15/10/5 weights; not an objective truth measure",
            "deterministic_checks_support": ["fixed synthetic corpus coverage", "review record shape",
                                             "rubric weights and release thresholds match validator policy",
                                             "budget accounting", "anonymized reviewer ID uniqueness",
                                             "gold-detail evidence annotations belong to each case",
                                             "claim-to-evidence and citation IDs belong to the annotated case",
                                             "every annotated input receives an explicit disposition",
                                             "reviewer disagreement protocol",
                                             "reviewer output digest identity",
                                             "numeric release thresholds"],
            "gold_detail_evidence_by_case": [
                {"case_id": case["id"], "details": [
                    {"detail": detail,
                     "evidence_ids": case["gold"]["evidence_by_detail"][detail]}
                    for detail in case["gold"]["must_preserve"]
                ]}
                for case in cases
            ],
            "claim_support_by_review": claim_support,
            "not_established": ["semantic truth", "real-world news completeness", "quality beyond this corpus"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, help="human-reviewed JSON record; no model is run")
    parser.add_argument("--revision", help="require this exact code revision in the record")
    args = parser.parse_args()
    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    corpus_errors = validate_corpus(corpus)
    rubric_errors = validate_rubric(RUBRIC.read_text(encoding="utf-8"))
    result = ({"accepted": False, "errors": corpus_errors + rubric_errors}
              if corpus_errors or rubric_errors else
              validate_record(json.loads(args.record.read_text(encoding="utf-8")), corpus, args.revision))
    result.setdefault("deterministic_checks_support", ["fixed synthetic corpus coverage"])
    result.setdefault("not_established", ["semantic truth", "model quality", "real-world news completeness"])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("accepted") else 1


if __name__ == "__main__":
    raise SystemExit(main())
