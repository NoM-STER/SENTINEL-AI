# SENTINEL AI ML — Phase 17: Minimum Viable Pilot Plan (Option A)

**Plan Specification**: Version `1.0.0`  
**Governing Phase**: Phase 17 (Operational Integration Feasibility & Minimum Viable Evidence Pipeline)  
**Date**: October 27, 2026  
**Status**: APPROVED OPERATIONAL PILOT BLUEPRINT (PRE-EXECUTION STAGE)  

---

## 1. Executive Summary & Purpose

This document specifies the operational plan, governance protocols, data minimization rules, and acceptance criteria for executing **Option A: Authorized CSV Evidence Import**.

> [!IMPORTANT]
> **Safety Invariant**:
> This pilot plan is a **procedural blueprint**. It does not authorize immediate execution or live database modification. No data collection or database writes may commence until all required authorizations, agreements, and pre-import checks are formally completed.

---

## 2. Operational Roles & Governance Responsibilities

To maintain rigorous independence and auditability in a student-led project, roles must be clearly assigned and segregated:

```mermaid
graph TD
    DP[1. Authorized Data Provider<br/>External Partner / Merchant]
    DA[2. Data Access Approver<br/>Legal Owner / Compliance Officer]
    TO[3. Technical Operator<br/>Lead ML / Systems Engineer]
    ER[4. Evidence Reviewer<br/>Independent Risk Analyst]
    AA[5. Dataset Admission Approver<br/>Faculty Sponsor / Project Lead]

    DA -->|Authorizes DPA & Scope| DP
    DP -->|Supplies Masked CSVs| TO
    TO -->|Dry-Run & Import| ER
    ER -->|Adjudicates Evidence| AA
    AA -->|Evaluates Admission Gates| OUT[Supervised Dataset Export]
```

### 2.1 Role Definitions & Separation of Duties

| Operational Role | Primary Responsibilities | Student-Led Pilot Assignment | Independence Rule |
|---|---|---|---|
| **1. Authorized Data Provider** | Extracts settled transaction records and dispute notices; applies data minimization (PAN masking, PII stripping). | Cooperating commercial partner, campus merchant, or academic fintech lab. | Must be the authentic operational owner of the transactions. |
| **2. Data Access Approver** | Formally signs Data Protection Agreement (DPA); approves scope and security controls. | Merchant General Counsel, Business Owner, or Institutional Compliance Officer. | Must be independent of the ML modeling team. |
| **3. Technical Operator** | Executes cryptographic checksums, database backups, dry-run simulations, and atomic imports. | Student Lead Engineer / Pipeline Developer. | May be combined with ML modeling duties. |
| **4. Evidence Reviewer** | Manually reviews quarantined ambiguous matches and audit samples; corroborates evidence. | Designated Project Co-Researcher or Risk Analyst. | Must not fabricate outcomes; must supply non-generic evidence citations. |
| **5. Dataset Admission Approver** | Validates admission gate metrics; authorizes dataset promotion from `BLOCKED` to `ELIGIBLE`. | Faculty Advisor, Principal Investigator, or Project Lead. | Holds final veto over model training activation. |

---

## 3. Mandatory Authorizations & Legal Agreements

Before any transaction data is transferred or ingested:

1. **Mutual Non-Disclosure Agreement (NDA)**: Protects commercial and operational confidentiality of the data provider.
2. **Data Protection & Transfer Agreement (DPA)**:
   - Establishes that data is transferred solely for academic research and model evaluation.
   - Forbids re-identification of cardholders or commercial exploitation.
   - Enforces immediate revocation and data-destruction protocols upon pilot completion.
3. **Data Minimization Attestation**:
   - The data provider formally certifies that all Primary Account Numbers (PANs) are truncated/masked (`•••• •••• •••• 1234`), all CVV/CVC codes are discarded, and all cardholder contact details (names, phone numbers, home addresses) are stripped prior to transmission.

---

## 4. Minimum Data & Evidence Contract Requirements

Reuses the versioned Phase 15 Provider-Neutral Contract ([`docs/DISPUTE_FEED_INTEGRATION_CONTRACT.md`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/DISPUTE_FEED_INTEGRATION_CONTRACT.md)).

### 4.1 Ingestion Headers (8 Mandatory Columns)
- `event_id`: Unique external dispute event identifier.
- `source`: Authorized provider identifier (e.g., `partner_merchant_acq`).
- `source_event_id`: Provider's internal reference number.
- `event_timestamp`: UTC Unix epoch in milliseconds.
- `dispute_amount`: Positive decimal ($> 0.00$), 2 decimal places.
- `currency`: ISO 4217 standard 3-letter code (`USD`, `INR`, `EUR`).
- `reason_code`: Scheme dispute reason code or standardized category.
- `outcome_status`: Enum (`CONFIRMED_FRAUD`, `DISPUTED_PENDING`, `DISPUTE_REVERSED`, `CONFIRMED_LEGITIMATE`).

### 4.2 Matching Hints
- `tx_id` / `matched_tx_id`: Internal transaction ID (for Tier 1 exact matching).
- `card_masked`: Masked PAN matching transaction records.
- `user_id`: Salted customer identifier.
- `tx_timestamp_hint`: Estimated authorization timestamp (ms).

---

## 5. End-to-End Pilot Workflow

```mermaid
sequenceDiagram
    autonumber
    actor DP as Data Provider
    actor TO as Technical Operator
    participant DB as SQLite Database
    actor ER as Evidence Reviewer
    actor AA as Admission Approver

    DP->>TO: 1. Secure SFTP Transfer (Masked CSV Batch)
    TO->>TO: 2. SHA-256 Checksum & File Validation
    TO->>DB: 3. Online Verified Backup (backup_database)
    TO->>DB: 4. Dry-Run Ingestion (dry_run=True)
    TO->>ER: 5. Dry-Run Inspection Report Review
    Note over TO,ER: Operational Approval Sign-Off
    TO->>DB: 6. Atomic Live Ingestion (dry_run=False)
    DB-->>ER: 7. Ambiguous Matches & Audit Samples Queue
    ER->>DB: 8. Adjudicate Decisions with Evidence Refs
    Note over DB: 9. 90-Day Maturation Window Elapses
    AA->>DB: 10. Evaluate NativeDatasetAdmissionGates
    AA->>TO: 11. Unlock Dataset Exporter (if >=250F / >=2500L)
```

### Detailed Workflow Stages:

1. **Step 1: Secure Batch Delivery**: Data provider uploads encrypted CSV files via secure SFTP or authenticated storage bucket.
2. **Step 2: Checksum & Pre-flight Inspection**: Technical operator verifies SHA-256 hash and validates mandatory column headers against contract schema.
3. **Step 3: Verified Pre-Import Backup**: Technical operator executes `backup_database("sentinel_fraud.db")` and validates SQLite PRAGMA integrity.
4. **Step 4: Non-Mutating Dry Run**: Technical operator runs `ingest_csv_file(conn, csv_path, dry_run=True)` to generate proposed insert/update/quarantine metrics with **zero database writes**.
5. **Step 5: Operational Review & Sign-Off**: Technical operator and Evidence Reviewer inspect the dry-run report. Written operational sign-off is logged.
6. **Step 6: Atomic Database Ingestion**: Live ingestion executes within an atomic transaction. Database integrity is verified post-import.
7. **Step 7: Reviewer Queue Adjudication**: Evidence Reviewer processes quarantined ambiguous matches and audit samples, recording non-generic evidence citations.
8. **Step 8: Horizon Maturation**: Uncontested transactions mature across the 90-day observation window into `CONFIRMED_LEGITIMATE`.
9. **Step 9: Admission Gate Audit**: Admission Approver audits database holdings against project planning thresholds ($\ge 250$ verified fraud, $\ge 2,500$ matured legit).
10. **Step 10: Approved Dataset Export**: If gates pass, `VersionedDatasetExporter` generates versioned Parquet partitions.

---

## 6. Pilot Acceptance Criteria

The pilot run shall be deemed successful only if all of the following conditions are met:

1. **Cryptographic Integrity**: 100% of ingested files match expected SHA-256 checksums; re-running identical files triggers `DUPLICATE_BATCH_SKIPPED` without record duplication.
2. **Zero PII Leakage**: Audit of database confirms zero unmasked PANs, zero cardholder names, and zero phone numbers or email addresses.
3. **Evidence Governance Compliance**: 100% of newly admitted fraud and legitimate training labels pass `EvidenceGovernanceEngine` Stages 1–4.
4. **Zero Synthetic Contamination**: Zero test fixtures or synthetic sandbox rows are admitted into production tables or counted toward admission thresholds.
5. **Accurate State Machine Transitions**: All transitions produce an immutable audit trail in `label_lifecycle_history`.
6. **Gate Enforcement**: `NativeDatasetAdmissionGates` accurately calculates deficit metrics and keeps supervised training locked if thresholds are unmet.

---

## 7. Explicit Next Steps to Commence Pilot

To transition from Phase 17 readiness to an active Option A pilot:

1. **Identify Candidate Partner**: Solicit and evaluate potential institutional or merchant partners (e.g., campus merchant, e-commerce partner, or fintech research group).
2. **Draft & Execute DPA**: Complete the Data Protection Agreement and data minimization protocol.
3. **Establish Secure Delivery Channel**: Set up encrypted storage bucket or SFTP drop with strict access controls.
4. **Appoint Independent Reviewer**: Assign a designated project co-researcher to fulfill the Evidence Reviewer role.
5. **Run Pre-Pilot Dry-Run**: Test the partner's sample export using `dry_run=True` to confirm schema alignment.
