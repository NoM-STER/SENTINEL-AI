"""
SENTINEL AI ML — Evidence & Label Governance Engine (Phase 15)
Defines and enforces the 5-Stage Evidence Governance Lifecycle:
- Stage 1: Evidence Reference Received (presence of non-placeholder identifier)
- Stage 2: Source Authenticity Checked (verified external feed or authenticated reviewer)
- Stage 3: Evidence Reviewed (human or automated compliance review logged)
- Stage 4: Outcome Independently Verified (corroborated fraud or affirmative legitimate;
           dispute reversals do NOT automatically constitute verified legitimate)
- Stage 5: Label Eligible for Training (strict gatekeeper for supervised ML dataset export)

Guarantees:
- Never treats rule alerts, manual overrides, missing disputes, or synthetic records
  as independently verified training labels.
- Prevents merchant representment reversal wins from automatically creating verified-legitimate labels.
- Preserves complete immutable event history for full regulatory auditability.
"""

import sqlite3
import json
import time
from enum import Enum
from typing import Dict, Any, List, Optional, Tuple, Set


class GovernanceStage(str, Enum):
    STAGE_1_EVIDENCE_RECEIVED = "STAGE_1_EVIDENCE_RECEIVED"
    STAGE_2_SOURCE_AUTHENTICATED = "STAGE_2_SOURCE_AUTHENTICATED"
    STAGE_3_EVIDENCE_REVIEWED = "STAGE_3_EVIDENCE_REVIEWED"
    STAGE_4_OUTCOME_VERIFIED = "STAGE_4_OUTCOME_VERIFIED"
    STAGE_5_TRAINING_ELIGIBLE = "STAGE_5_TRAINING_ELIGIBLE"


DISALLOWED_GENERIC_EVIDENCE = {
    "", "none", "n/a", "na", "unknown", "null", "test", "pending", "default",
    "undefined", "0", "false", "mock", "placeholder", "nil"
}

AUTHORIZED_DISPUTE_SOURCES = {
    "visa_tc40", "mc_safe", "mastercard_safe", "issuer_chargeback",
    "amex_dispute", "discover_chargeback", "two_sided_analyst_review",
    "external_dispute_feed", "two_sided_audit", "maturation_engine"
}

PROHIBITED_UNVERIFIED_SOURCES = {
    "legacy_app_telemetry", "heuristic_rule_alert", "manual_ui_override",
    "unverified_chargeback_notice", "mock_synthetic", "unverified_representment",
    "synthetic_test", "mock"
}


class EvidenceGovernanceEngine:
    """
    Evaluates, enforces, and audits evidence integrity and training-eligibility
    across transaction labels, dispute events, and review records.
    """

    def __init__(self, authorized_sources: Optional[Set[str]] = None):
        self.authorized_sources = set(s.lower() for s in (authorized_sources or AUTHORIZED_DISPUTE_SOURCES))

    def evaluate_label_governance(
        self,
        label_record: Dict[str, Any],
        dispute_event: Optional[Dict[str, Any]] = None,
        is_synthetic: bool = False,
    ) -> Dict[str, Any]:
        """
        Evaluates a single transaction label record against the 5 governance stages.

        Returns an evaluation report detailing which stages are passed or failed,
        the highest stage achieved, and explicit failure reasons.
        """
        tx_id = label_record.get("tx_id", "UNKNOWN")
        current_state = label_record.get("current_state", "UNMATURED")
        numeric_label = label_record.get("numeric_label")
        provenance = str(label_record.get("provenance_source", "")).strip().lower()
        evidence_event_id = label_record.get("evidence_event_id")

        passed_stages = []
        failed_stage = None
        failure_reasons = []

        # -------------------------------------------------------------
        # STAGE 1: Evidence Reference Received
        # -------------------------------------------------------------
        # For MATURATION_ENGINE without dispute, the evidence is the elapsed liability horizon.
        # For all other conclusive labels, an explicit evidence reference is required.
        has_evidence_ref = False
        evidence_ref_val = None

        if provenance == "maturation_engine" and current_state == "CONFIRMED_LEGITIMATE":
            has_evidence_ref = True
            evidence_ref_val = "MATURATION_HORIZON_ELAPSED"
        elif evidence_event_id:
            cleaned_ref = str(evidence_event_id).strip()
            if cleaned_ref.lower() not in DISALLOWED_GENERIC_EVIDENCE and len(cleaned_ref) >= 3:
                has_evidence_ref = True
                evidence_ref_val = cleaned_ref
            else:
                failure_reasons.append(f"Stage 1 failed: Evidence reference '{cleaned_ref}' is a disallowed generic placeholder.")
        else:
            failure_reasons.append("Stage 1 failed: Missing evidence reference (evidence_event_id is NULL).")

        if has_evidence_ref:
            passed_stages.append(GovernanceStage.STAGE_1_EVIDENCE_RECEIVED.value)
        else:
            failed_stage = GovernanceStage.STAGE_1_EVIDENCE_RECEIVED.value

        # -------------------------------------------------------------
        # STAGE 2: Source Authenticity Checked
        # -------------------------------------------------------------
        # Source must be authorized and not an uncorroborated legacy/heuristic source.
        is_source_authenticated = False
        if failed_stage is None:
            if provenance in PROHIBITED_UNVERIFIED_SOURCES or provenance.startswith("synthetic") or provenance.startswith("mock"):
                failure_reasons.append(
                    f"Stage 2 failed: Provenance '{provenance}' is an uncorroborated internal source "
                    "(legacy telemetry, heuristic alert, synthetic fixture, or manual UI click without external evidence)."
                )
            elif provenance in self.authorized_sources or provenance.startswith("visa_") or provenance.startswith("mc_") or provenance.startswith("dispute_"):
                is_source_authenticated = True
            elif dispute_event and dispute_event.get("source", "").lower() in self.authorized_sources:
                is_source_authenticated = True
            else:
                failure_reasons.append(f"Stage 2 failed: Provenance '{provenance}' is not an authorized external dispute or audit feed.")

            if is_source_authenticated:
                passed_stages.append(GovernanceStage.STAGE_2_SOURCE_AUTHENTICATED.value)
            else:
                failed_stage = GovernanceStage.STAGE_2_SOURCE_AUTHENTICATED.value

        # -------------------------------------------------------------
        # STAGE 3: Evidence Reviewed
        # -------------------------------------------------------------
        # The evidence must have been reviewed by a human reviewer or verified automated batch pipeline.
        is_evidence_reviewed = False
        if failed_stage is None:
            if provenance == "maturation_engine" and current_state == "CONFIRMED_LEGITIMATE":
                is_evidence_reviewed = True
            elif dispute_event:
                # Ingested through verified batch or reviewer
                matching_status = dispute_event.get("matching_status", "")
                if matching_status in ("EXACT_MATCH", "COMPOSITE_MATCH", "RESOLVED_BY_REVIEWER", "MANUALLY_RESOLVED"):
                    is_evidence_reviewed = True
                else:
                    failure_reasons.append(f"Stage 3 failed: Dispute event matching status '{matching_status}' has not been resolved.")
            elif provenance in ("two_sided_audit", "dispute_reversal"):
                is_evidence_reviewed = True
            else:
                # If there is an evidence reference but no dispute event record or review record
                failure_reasons.append("Stage 3 failed: Evidence reference has no corresponding reviewed dispute event or audit record.")

            if is_evidence_reviewed:
                passed_stages.append(GovernanceStage.STAGE_3_EVIDENCE_REVIEWED.value)
            else:
                failed_stage = GovernanceStage.STAGE_3_EVIDENCE_REVIEWED.value

        # -------------------------------------------------------------
        # STAGE 4: Outcome Independently Verified
        # -------------------------------------------------------------
        # Critical Anti-Fabrication Rule:
        # A merchant winning a dispute or receiving a representment reversal (DISPUTE_REVERSED)
        # must NOT automatically create a verified-legitimate label.
        is_outcome_verified = False
        if failed_stage is None:
            if current_state == "CONFIRMED_FRAUD":
                if numeric_label == 1:
                    is_outcome_verified = True
                else:
                    failure_reasons.append("Stage 4 failed: CONFIRMED_FRAUD state has inconsistent numeric_label != 1.")
            elif current_state == "CONFIRMED_LEGITIMATE":
                if numeric_label == 0:
                    is_outcome_verified = True
                else:
                    failure_reasons.append("Stage 4 failed: CONFIRMED_LEGITIMATE state has inconsistent numeric_label != 0.")
            elif current_state == "DISPUTE_REVERSED":
                # REPRESENTMENT RULE:
                # Winning a dispute / representment reversal alone does not prove non-fraud.
                # Must have explicit corroboration metadata (e.g. cardholder confirmation).
                reversal_corroborated = False
                if dispute_event and dispute_event.get("resolution_metadata"):
                    try:
                        meta = json.loads(dispute_event["resolution_metadata"]) if isinstance(dispute_event["resolution_metadata"], str) else dispute_event["resolution_metadata"]
                        if meta.get("cardholder_affirmed_legitimate") or meta.get("verified_non_fraud"):
                            reversal_corroborated = True
                    except Exception:
                        pass

                if reversal_corroborated:
                    is_outcome_verified = True
                else:
                    failure_reasons.append(
                        "Stage 4 failed: Representment reversal (DISPUTE_REVERSED) won by merchant "
                        "does not automatically verify non-fraud without affirmative cardholder corroboration."
                    )
            else:
                failure_reasons.append(f"Stage 4 failed: Current state '{current_state}' is not a conclusive terminal state.")

            if is_outcome_verified:
                passed_stages.append(GovernanceStage.STAGE_4_OUTCOME_VERIFIED.value)
            else:
                failed_stage = GovernanceStage.STAGE_4_OUTCOME_VERIFIED.value

        # -------------------------------------------------------------
        # STAGE 5: Label Eligible for Training
        # -------------------------------------------------------------
        # Synthetic test data is strictly barred from training eligibility.
        is_training_eligible = False
        if failed_stage is None:
            if is_synthetic:
                failure_reasons.append("Stage 5 failed: Synthetic test fixture data cannot enter real training sets.")
            elif numeric_label not in (0, 1):
                failure_reasons.append(f"Stage 5 failed: Numeric label '{numeric_label}' is not binary (0 or 1).")
            elif current_state in ("UNMATURED", "MATURING", "UNRESOLVED_INSUFFICIENT_EVIDENCE", "DISPUTED_PENDING"):
                failure_reasons.append(f"Stage 5 failed: State '{current_state}' is non-terminal or unresolved.")
            elif current_state == "DISPUTE_REVERSED":
                failure_reasons.append("Stage 5 failed: DISPUTE_REVERSED requires formal re-adjudication to CONFIRMED_LEGITIMATE before training.")
            else:
                is_training_eligible = True

            if is_training_eligible:
                passed_stages.append(GovernanceStage.STAGE_5_TRAINING_ELIGIBLE.value)
            else:
                failed_stage = GovernanceStage.STAGE_5_TRAINING_ELIGIBLE.value

        highest_stage = passed_stages[-1] if passed_stages else "STAGE_0_UNGOVERNED"

        return {
            "tx_id": tx_id,
            "current_state": current_state,
            "numeric_label": numeric_label,
            "provenance_source": provenance,
            "evidence_reference": evidence_ref_val,
            "passed_stages": passed_stages,
            "highest_stage": highest_stage,
            "is_training_eligible": is_training_eligible,
            "failed_stage": failed_stage,
            "failure_reasons": failure_reasons,
        }

    def audit_database_governance(
        self,
        conn: sqlite3.Connection,
        is_synthetic_environment: bool = False,
    ) -> Dict[str, Any]:
        """
        Audits all records in transaction_labels and returns comprehensive governance metrics.
        Operates cleanly in read-only mode with zero mutations.
        """
        cur = conn.cursor()

        # Check tables
        tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "transaction_labels" not in tables:
            return {
                "error": "transaction_labels table not found.",
                "total_records": 0,
                "stages_breakdown": {},
                "training_eligible_count": 0,
            }

        query = """
            SELECT l.tx_id, l.current_state, l.numeric_label, l.provenance_source,
                   l.evidence_event_id, d.source, d.matching_status, d.outcome_status,
                   d.resolution_metadata
            FROM transaction_labels l
            LEFT JOIN dispute_events d ON l.evidence_event_id = d.event_id
        """
        rows = cur.execute(query).fetchall()

        stage_counts = {
            "STAGE_0_UNGOVERNED": 0,
            GovernanceStage.STAGE_1_EVIDENCE_RECEIVED.value: 0,
            GovernanceStage.STAGE_2_SOURCE_AUTHENTICATED.value: 0,
            GovernanceStage.STAGE_3_EVIDENCE_REVIEWED.value: 0,
            GovernanceStage.STAGE_4_OUTCOME_VERIFIED.value: 0,
            GovernanceStage.STAGE_5_TRAINING_ELIGIBLE.value: 0,
        }

        blocked_by_reason: Dict[str, int] = {}
        training_eligible_frauds = 0
        training_eligible_legits = 0
        unverified_representments = 0
        uncorroborated_legacy = 0

        for r in rows:
            tx_id, state, num_lbl, prov, evid_id, d_source, d_match, d_outcome, d_res_meta = r
            lbl_dict = {
                "tx_id": tx_id,
                "current_state": state,
                "numeric_label": num_lbl,
                "provenance_source": prov,
                "evidence_event_id": evid_id,
            }
            d_dict = None
            if d_source:
                d_dict = {
                    "source": d_source,
                    "matching_status": d_match,
                    "outcome_status": d_outcome,
                    "resolution_metadata": d_res_meta,
                }

            eval_res = self.evaluate_label_governance(lbl_dict, d_dict, is_synthetic=is_synthetic_environment)
            highest = eval_res["highest_stage"]
            stage_counts[highest] = stage_counts.get(highest, 0) + 1

            if eval_res["is_training_eligible"]:
                if num_lbl == 1:
                    training_eligible_frauds += 1
                elif num_lbl == 0:
                    training_eligible_legits += 1

            if state == "DISPUTE_REVERSED" and not eval_res["is_training_eligible"]:
                unverified_representments += 1

            if prov == "LEGACY_APP_TELEMETRY":
                uncorroborated_legacy += 1

            for rsn in eval_res["failure_reasons"]:
                short_rsn = rsn.split(":")[0]
                blocked_by_reason[short_rsn] = blocked_by_reason.get(short_rsn, 0) + 1

        return {
            "total_records_evaluated": len(rows),
            "stage_distribution": stage_counts,
            "training_eligible_total": training_eligible_frauds + training_eligible_legits,
            "training_eligible_frauds": training_eligible_frauds,
            "training_eligible_legits": training_eligible_legits,
            "uncorroborated_legacy_records": uncorroborated_legacy,
            "unverified_representment_reversals": unverified_representments,
            "blocked_reasons_summary": blocked_by_reason,
        }
