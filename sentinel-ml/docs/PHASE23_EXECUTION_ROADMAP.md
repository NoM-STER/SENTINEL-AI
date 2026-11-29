# SENTINEL AI ML — Phase 23: Pilot Execution Roadmap & Gate Governance
**Sequential Operational Milestones & Objective Verification Gates**

**Document Version**: `1.0.0`  
**Governing Phase**: Phase 23 (Operational Readiness & Pilot Execution Planning)  
**Date**: October 28, 2026  
**Status**: APPROVED EXECUTION ROADMAP  

> [!CAUTION]
> **Sequential Gatekeeper Mandate**:
> Every gate in this roadmap represents an immutable prerequisite for the next operational stage. 
> 
> **Core Operating Rules**:
> 1. **Zero Speculative Progression**: A gate cannot be marked complete merely because a protocol or document has been drafted.
> 2. **Fail-Closed Execution**: If any objective requirement is missing, unverified, or ambiguous, **all operational activities must stop immediately**.
> 3. **Separation of Pilot Operations from ML Training**: Successful completion of Gates A through F authorizes data ingestion and matching, but **does NOT unlock ML model training** (which remains locked until Gate H passes).

---

## 1. End-to-End Execution Gate Architecture

```
[ Gate A: Candidate Provider Identified ]
                  │
                  ▼
[ Gate B: Legal & Institutional Authorizations Executed ]
                  │
                  ▼
[ Gate C: Secure Transfer & Field Contract Provisioned ]
                  │
                  ▼
[ Gate D: Ephemeral Preflight & Dry-Run Approved ]
                  │
                  ▼
[ Gate E: Multi-Party Written Clearance Signed ]
                  │
                  ▼
[ Gate F: First Authorized Ledger Imported & Reconciled ]
                  │
                  ▼
[ Gate G: Recurring Evidence Collection & Review Active ]
                  │
                  ▼
[ Gate H: Label Maturation & Admission Gates Passed (>=250 / >=2500) ]
                  │
                  ▼
[ Gate I: Supervised Native ML Research & Shadow Trial Approved ]
```

---

## 2. Gate-by-Gate Specification & Verification Requirements

### Gate A: Candidate Provider Identified
- **Milestone Objective**: Select and categorize an authentic operating merchant or institutional commerce group.
- **Required Objective Evidence**:
  - Entity legal registration, jurisdiction, and authorized signatory verified.
  - Merchant categorized according to Phase 18 evaluation tiers (e.g., Campus Auxiliary Services, Bookstore, Dining).
  - Written confirmation from partner operational sponsor expressing intent to collaborate on academic fraud research.
- **Current Status**: **BLOCKED (Pending Outreach Authorization)**.
- **Fail-Closed Stop Condition**: Proceeding with outreach without designated faculty or project leadership approval.

---

### Gate B: Legal & Institutional Authorizations Executed
- **Milestone Objective**: Establish lawful basis, privacy covenants, and institutional research ethics approval.
- **Required Objective Evidence**:
  - Bilateral Data Protection Agreement (DPA) formally executed by partner legal counsel and university leadership.
  - Institutional Review Board (IRB) approval letter or formal research exemption protocol certificate.
  - Partner cardholder privacy policy review confirming permission for secondary analytics on pseudonymized records.
  - Non-reidentification covenant and 180-day retention/destruction clause incorporated into executed agreements.
- **Current Status**: **BLOCKED (Depends on Gate A)**.
- **Fail-Closed Stop Condition**: Any transfer of data prior to countersigned DPA and formal IRB clearance.

---

### Gate C: Transfer Security & Data Contract Validated
- **Milestone Objective**: Provision encrypted transit and verify provider field mapping alignment.
- **Required Objective Evidence**:
  - Dedicated SFTP endpoint or encrypted cloud vault provisioned with static IP allowlisting.
  - 4096-bit GPG public keys exchanged and verified out-of-band.
  - Provider header mapping specification finalized in `field_mapping` dictionary.
  - Partner formal certification of zero-credential export (PAN masking, CVV stripping, PII exclusion).
- **Current Status**: **BLOCKED (Depends on Gate B)**.
- **Fail-Closed Stop Condition**: Use of unencrypted channels, email attachments, or ad-hoc shared cloud folders.

---

### Gate D: Provider Sample Passes Isolated Preflight
- **Milestone Objective**: Execute pre-import validation on a sample batch without modifying production storage.
- **Required Objective Evidence**:
  - Sample export ($\le 100$ rows) transferred across provisioned SFTP and verified via SHA-256 digest.
  - Pre-import runbook Steps 03, 04, and 05 execute cleanly with **zero** forbidden sensitive headers detected.
  - Execution of `TransactionLedgerIngestionEngine(dry_run=True)` on an ephemeral test database:
    * Zero rows written to SQLite.
    * Quarantine rate $\le 0.5\%$.
    * Balanced row accounting: $\text{total} = \text{accepted} + \text{duplicate} + \text{rejected}$.
- **Current Status**: **BLOCKED (Depends on Gate C)**.
- **Fail-Closed Stop Condition**: Any unmasked PAN, forbidden credential header, or unhandled syntax error.

---

### Gate E: Explicit Human Authorization for First Import
- **Milestone Objective**: Enforce multi-stakeholder human accountability prior to initial production writes.
- **Required Objective Evidence**:
  - Pre-import dry-run accounting report from Gate D archived.
  - Pilot Authorization Manifest countersigned by all three designated authorities:
    1. **Lead ML / Systems Engineer** (Technical clearance).
    2. **Risk & Compliance Lead** (Legal and governance clearance).
    3. **Operations / Project Lead** (Production write clearance).
- **Current Status**: **BLOCKED (Depends on Gate D)**.
- **Fail-Closed Stop Condition**: Single-person authorization, verbal approval, or missing countersignatures.

---

### Gate F: Authorized Import Reconciled Successfully
- **Milestone Objective**: Commit the initial baseline transaction ledger batch to isolated pilot storage.
- **Required Objective Evidence**:
  - Verified pre-import backup created: `backup_database()` executed and SHA-256 digest recorded.
  - `ingest_csv_file(dry_run=False)` executed within atomic transaction.
  - Post-import accounting audit verified: database row count equals pre-import count plus accepted rows.
  - Label states successfully initialized to `UNMATURED` with provenance `PROVIDER_LEDGER`.
- **Current Status**: **BLOCKED (Depends on Gate E)**.
- **Fail-Closed Stop Condition**: Database write exception or accounting discrepancy between CSV and database.

---

### Gate G: Independent Evidence Collection Operational
- **Milestone Objective**: Operationalize recurring dispute feed ingestion and two-sided review workflows.
- **Required Objective Evidence**:
  - First recurring dispute batch received via SFTP from acquirer or scheme feed.
  - `DeterministicTransactionMatcher` achieves $\ge 90\%$ resolved match rate and $\le 2.0\%$ ambiguity rate.
  - Quarantined records and audit samples reviewed and countersigned by designated independent reviewers.
  - All state transitions logged with full audit provenance in `label_lifecycle_history`.
- **Current Status**: **BLOCKED (Depends on Gate F)**.
- **Fail-Closed Stop Condition**: Uncorroborated single-reviewer labels or dispute ambiguity rate $> 2\%$.

---

### Gate H: Label Maturation & Admission Gates Passed
- **Milestone Objective**: Accumulate sufficient independently verified outcomes to meet project admission criteria.
- **Required Objective Evidence**:
  - Continuous pilot operation for $\ge 90$ calendar days to allow clean transactions to mature.
  - `evaluate_database()` from `src/ingestion/admission_gates.py` asserts all criteria **PASSED**:
    1. **Verified Fraud Cases**: $\ge 250$ confirmed fraud transactions with scheme evidence references.
    2. **Matured Legitimate Cases**: $\ge 2,500$ non-disputed transactions exceeding 90-day horizon.
    3. **Evidence Authenticity**: 100% of training labels pass Stage 4 evidence governance.
    4. **Synthetic Exclusion**: Zero `SYNTHETIC_TEST` records included.
- **Current Status**: **STRICTLY BLOCKED (Current: 0 / 250 fraud, 0 / 2,500 legitimate)**.
- **Fail-Closed Stop Condition**: Attempting to bypass, lower, or modify admission thresholds.

---

### Gate I: Native ML Research & Shadow Trial Approved
- **Milestone Objective**: Authorize supervised model training and non-interfering shadow evaluation.
- **Required Objective Evidence**:
  - `VersionedDatasetExporter` exports cryptographically manifest-verified Parquet partitions (`v1.0.0`).
  - Baseline XGBoost / LightGBM models trained using 9 Sentinel-Native features with zero lookahead bias.
  - `ShadowModeManager` activated in isolated shadow mode:
    * Predictions logged to `shadow_inference_events`.
    * Live Java fraud engine decisions remain 100% deterministic rules.
    * 30-day shadow trial demonstrates zero latency impact and verified AUC-PR / FPR metrics.
- **Current Status**: **STRICTLY BLOCKED (Depends on Gate H)**.
- **Fail-Closed Stop Condition**: Shadow predictions affecting live decisions or modifying transaction verdicts.

---

## 3. Execution Governance Summary Table

| Gate | Focus Domain | Primary Authority | Technical Component | Current Operational Status |
|---|---|---|---|---|
| **Gate A** | Partner Identification | Faculty Sponsor / Project Lead | Partner Evaluation Matrix | **BLOCKED (Pending Outreach)** |
| **Gate B** | Contractual Agreements | Partner Legal & Institutional IRB | Bilateral DPA / IRB Exemption | **BLOCKED (Pending Gate A)** |
| **Gate C** | Secure Infrastructure | Systems Operator & Data Lead | SFTP / GPG Keyring | **BLOCKED (Pending Gate B)** |
| **Gate D** | Preflight Simulation | Lead ML Engineer | `ingest_csv_file(dry_run=True)` | **BLOCKED (Pending Gate C)** |
| **Gate E** | Multi-Party Sign-off | Lead Eng, Risk Lead, Ops Lead | Pilot Authorization Manifest | **BLOCKED (Pending Gate D)** |
| **Gate F** | Initial Database Import | Systems Operator | `ingest_csv_file(dry_run=False)` | **BLOCKED (Pending Gate E)** |
| **Gate G** | Evidence Collection | Reviewer Roster & Risk Lead | `matcher.py`, `reviewer_workflow.py` | **BLOCKED (Pending Gate F)** |
| **Gate H** | Admission Gate Clearance | Automated Gatekeeper Engine | `admission_gates.py` ($\ge 250 / \ge 2,500$) | **STRICTLY BLOCKED (0 / 250 Deficit)** |
| **Gate I** | ML Model Training & Shadow | Academic Advisory Board | `dataset_exporter.py`, Shadow Trial | **STRICTLY BLOCKED (Pending Gate H)** |
