# SENTINEL AI ML — Phase 17: Operational Decision Log

**Document Version**: `1.0.0`  
**Governing Phase**: Phase 17 (Operational Integration Feasibility & Minimum Viable Evidence Pipeline)  
**Date**: October 27, 2026  
**Status**: APPROVED OPERATIONAL DECISION LOG  

---

## 1. Decisions Supported by Repository Evidence

| Decision # | Architectural / Operational Decision | Repository Evidence / Implementation | Operational Rationale |
|---|---|---|---|
| **DEC-17-01** | **Selection of Option A (Authorized CSV Import) as Recommended Pilot Path** | Existing implementations in `src/ingestion/csv_ingestion.py`, `matching.py`, `label_lifecycle.py`, validated via 116 unit tests. | Reuses existing provider-neutral ingestion contract without architectural rework; avoids extreme enterprise bank procurement delays (Option C) and synthetic training disqualification (Option B). |
| **DEC-17-02** | **Disqualification of Payment Sandboxes (Option B) as Training Data Sources** | Enforced by `EvidenceGovernanceEngine` (`is_synthetic = True` strictly barred from Stage 5 training eligibility). | Sandbox transactions are generated using known test card numbers and simulated dispute webhooks; representing simulated data as genuine financial crime evidence violates anti-fabrication safeguards. |
| **DEC-17-03** | **Preservation of Project Planning Admission Thresholds ($\ge 250$ Fraud, $\ge 2,500$ Legit)** | Hardcoded in `NativeDatasetAdmissionGates` (`min_verified_frauds=250`, `min_matured_legitimate=2500`). | Ensures supervised classifiers have sufficient minority-class positive examples in validation and test partitions ($\ge 35$ each) to measure generalization without severe overfitting. |
| **DEC-17-04** | **Rejection of Automatic Legitimacy for Merchant Representment Wins (`DISPUTE_REVERSED`)** | Enforced in `admission_gates.py` (tracks `unverified_reversal_count` separately) and `EvidenceGovernanceEngine` (fails Stage 4 without affirmative corroboration). | Merchants frequently win chargeback representments on procedural grounds (e.g., missed issuer deadlines or proof of billing match) even in genuine account-takeover fraud; representment wins cannot be assumed non-fraud. |
| **DEC-17-05** | **Out-of-Order Dispute Notice Protection** | Enforced in `LabelLifecycleEngine.reconcile_dispute_event()` via timestamp checks against `last_updated_timestamp`. | Prevents stale interim notices (`DISPUTED_PENDING`) arriving late from regressing conclusive terminal states (`CONFIRMED_FRAUD`, `DISPUTE_REVERSED`, `CONFIRMED_LEGITIMATE`). |
| **DEC-17-06** | **Enforcement of Non-Mutating Dry-Run Mode (`dry_run=True`)** | Implemented in `DisputeBatchIngestionEngine.ingest_csv_file(dry_run=True)`. | Guarantees that operators can inspect proposed inserts, label updates, and quarantines with zero live database mutations before committing. |

---

## 2. Decisions Requiring User or External-Provider Input

| Decision ID | Pending Operational Decision | Stakeholder / Authority | Required Input / Action |
|---|---|---|---|
| **PEND-17-01** | **Selection of Specific Partner Organization** | Faculty Sponsor / Project Lead | Identify and select candidate commercial merchant, campus platform, or research fintech partner willing to provide authorized transaction exports. |
| **PEND-17-02** | **Execution of Data Protection Agreement (DPA)** | Partner Legal Counsel & Project Lead | Formally negotiate and sign DPA specifying permitted research scope, non-reidentification covenants, and data minimization attestations. |
| **PEND-17-03** | **Appointment of Designated Human Evidence Reviewer** | Project Lead / Research Team | Formally assign an independent co-researcher or analyst to adjudicate ambiguous dispute matches and sampled transactions. |
| **PEND-17-04** | **Selection of Target Payment Rail & Observation Horizon** | Risk Operations Lead | Confirm default dispute observation horizon (e.g., 90 days for e-commerce card-not-present vs 45 days for chip-present POS). |
| **PEND-17-05** | **Approval of Live Database Mutation for Pilot Execution** | Faculty Sponsor / Lead ML Engineer | Grant explicit operational approval to execute Step 6 of the Pilot Plan (`dry_run=False`) on `sentinel_fraud.db` once pre-flight gates pass. |

---

## 3. Unresolved Questions

1. **Partner Dispute Volume & Maturation Timeline**:
   - *Question*: What is the empirical dispute/chargeback rate of the prospective data provider?
   - *Implication*: If the partner processes 10,000 transactions/month with a typical $0.5\%$ chargeback rate, accumulating 250 verified frauds will require approximately 5–6 months of observation. Accelerating this requires actively sampling approved traffic and conducting two-sided customer verification audits.
2. **Secure Documentary Evidence Vault Provisioning**:
   - *Question*: Where will supporting documentary evidence files (signed customer affidavits, police report PDFs, courier POD receipts) be stored?
   - *Implication*: SQLite currently stores only sanitized reference strings (`evidence_event_id`). An encrypted, access-controlled enterprise bucket (e.g. AWS S3 with KMS or Google Cloud Storage) must be provisioned if raw documents must be archived for regulatory compliance.
3. **Cross-Border Currency Conversion Skews**:
   - *Question*: Does the candidate partner process multi-currency transactions where authorization currency differs from settlement currency?
   - *Implication*: If conversion rate fluctuations occur between authorization and chargeback, Tier 2 composite matching may require a configurable currency-conversion tolerance.

---

## 4. Conditions That Would Alter Recommendations

| Current Baseline | Potential Changed Condition | Resulting Strategic Pivot |
|---|---|---|
| **Option A (CSV Batch Import) is Recommended** | A tier-1 commercial banking partner offers immediate access to an authorized, cleared transaction API with historical chargeback ground truth under an existing institutional grant. | **Pivot immediately to Option C (Institutional Partner)**. While legal lead times are normally prohibitive, an existing active grant would bypass procurement delays and provide enterprise-scale data. |
| **Option B (Sandbox) is Barred from Training** | The user or project stakeholders prioritize rapid end-to-end UI and runtime integration demonstrations over statistical model accuracy. | **Expand Option B for Demonstration Only**. Use sandbox webhooks to demonstrate real-time Java/Python shadow infrastructure, while explicitly maintaining that all models evaluated on sandbox data are "synthetic test benchmarks" rather than production fraud classifiers. |
| **Option A is Recommended** | No prospective merchant partner is willing to execute a Data Protection Agreement or supply real-world transaction exports. | **Extend Observation on Existing Simulation Traffic**. Accelerate two-sided audits on local simulated traffic, while maintaining a strict disclaimer that the resulting models evaluate pipeline mechanics rather than genuine cardholder fraud behavior. |
