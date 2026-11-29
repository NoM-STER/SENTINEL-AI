# SENTINEL AI ML — Provider-Neutral Dispute Feed Integration Contract

**Contract Specification**: Version `1.0.0`  
**Governing Phase**: Phase 15 (Dispute Feed Integration Readiness & Operational Validation)  
**Date**: October 27, 2026  
**Status**: APPROVED PROVIDER-NEUTRAL OPERATIONAL CONTRACT  

---

## 1. Provider-Neutrality & Authorized Integration Notice

> [!WARNING]
> **Provider-Neutrality Safeguard**:
> SENTINEL AI does **not** claim certified or verified compatibility with Visa (TC40), Mastercard (SAFE), American Express, Discover, or any specific acquiring processor until an authorized, technical data-exchange agreement and verified formal export specification are established with that entity.
> 
> Any references to payment schemes or feed formats in documentation, comments, or synthetic tests are **purely illustrative architectural archetypes**. No external connections, live credentials, or unauthorized data imports may be initiated without formal organizational authorization and explicit stakeholder approval.

---

## 2. Ingestion Feed Contract Specification

External dispute feeds must be formatted as UTF-8 (or UTF-8 with BOM) CSV batch files conforming to this versioned specification.

### 2.1 Required Fields (Mandatory Columns)

Every CSV batch must supply the following 8 standardized header columns:

| Column Name | Type | Constraints | Description | Archetype Example |
|---|---|---|---|---|
| `event_id` | String | Non-empty, $\ge 3$ chars, unique per event | Primary identifier for the dispute event | `DISP-2026-10-881` |
| `source` | String | Non-empty, lowercase alpha-numeric/underscore | Entity or system generating the dispute report | `external_dispute_feed` |
| `source_event_id` | String | Non-empty, $\ge 3$ chars | Provider's internal reference number | `REF-99214-TC` |
| `event_timestamp` | Integer | Positive integer, Unix epoch in milliseconds | UTC timestamp when the dispute was logged | `1760851200000` |
| `dispute_amount` | Decimal | Positive numeric ($> 0.00$), 2 decimal places | Disputed transaction amount | `149.50` |
| `currency` | String | Exactly 3 uppercase alphabetical chars | ISO 4217 standard currency code | `USD`, `INR`, `EUR` |
| `reason_code` | String | Non-empty string ($\ge 1$ char) | Dispute reason code or standardized category | `10.4_FRAUD` |
| `outcome_status` | String | Enum: `CONFIRMED_FRAUD`, `DISPUTED_PENDING`, `DISPUTE_REVERSED`, `CONFIRMED_LEGITIMATE` | Legal / operational state of the dispute claim | `CONFIRMED_FRAUD` |

### 2.2 Optional Hint Fields (Matching Aids)

To enable deterministic matching across diverse banking feeds where direct primary keys may be omitted:

| Column Name | Type | Matching Tier | Description | Example |
|---|---|---|---|---|
| `tx_id` / `matched_tx_id` | String | Tier 1 (Exact) | Core banking transaction identifier | `TX-SYN-101` |
| `acquirer_reference_number` (`arn`) | String | Tier 1 (Exact) | 23-digit card scheme reference number | `74512345678901234567890` |
| `retrieval_reference_number` (`rrn`) | String | Tier 1 (Exact) | 12-digit ISO 8583 retrieval reference | `012345678901` |
| `card_masked` | String | Tier 2 (Composite) | Masked PAN matching transaction record | `Visa •• 1111` |
| `user_id` | String | Tier 2 (Composite) | Customer identifier in core banking | `USR-8812` |
| `tx_timestamp_hint` | Integer | Tier 2 (Composite) | Estimated authorization timestamp (ms) | `1760851190000` |

---

## 3. Deterministic Matching & Quarantine Hierarchy

Incoming dispute rows are evaluated by [`DeterministicTransactionMatcher`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/matching.py):

```mermaid
flowchart TD
    A[Dispute Row Ingested] --> B{Tier 1: Exact Key Match?<br/>tx_id, ARN, RRN}
    B -- Yes (1 match) --> C[EXACT_MATCH: Resolved]
    B -- No --> D{Tier 2: Composite Fallback?<br/>card_masked + currency + amount + time window}
    D -- Exactly 1 Match --> E[COMPOSITE_MATCH: Resolved]
    D -- >1 Matches --> F[AMBIGUOUS_MATCH: Quarantined]
    D -- 0 Matches --> G[UNMATCHED: Quarantined]
    
    C & E --> H[Reconcile Lifecycle State]
    F & G --> I[(dispute_events)]
    I --> J[Reviewer Manual Adjudication Queue]
```

### Quarantine Invariants:
1. **Ambiguous Matches (`AMBIGUOUS_MATCH`)**:
   - Quarantined in `dispute_events` with `candidate_tx_ids` stored as a JSON array.
   - **Zero label modification**: Candidate transactions remain in their existing state (`UNMATURED` or `MATURING`).
   - Requires manual analyst resolution via [`ReviewerWorkflowEngine.resolve_ambiguous_dispute()`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/reviewer_workflow.py).
2. **Unmatched Disputes (`UNMATCHED`)**:
   - Quarantined in `dispute_events` with `matched_tx_id = NULL`.
   - Preserved for auditability, reconciliation with offline ledger exports, or delayed transaction settlement.

---

## 4. Five-Stage Evidence & Label Governance Lifecycle

Implemented in [`src/ingestion/evidence_governance.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/evidence_governance.py):

```mermaid
flowchart LR
    S1[Stage 1:<br/>Evidence Reference<br/>Received] --> S2[Stage 2:<br/>Source Authenticity<br/>Checked]
    S2 --> S3[Stage 3:<br/>Evidence<br/>Reviewed]
    S3 --> S4[Stage 4:<br/>Outcome<br/>Independently Verified]
    S4 --> S5[Stage 5:<br/>Label Eligible<br/>for Training]
```

| Stage | Name | Verification Requirements | Disallowed / Blocked Conditions |
|---|---|---|---|
| **Stage 1** | **Evidence Reference Received** | Non-empty, non-generic identifier present (`evidence_event_id` or external reference ID). | Rejects `"none"`, `"n/a"`, `"unknown"`, `"null"`, `"test"`, `"pending"`, or whitespace strings. |
| **Stage 2** | **Source Authenticity Checked** | Source must be an authorized dispute feed provider, certified issuer channel, or authenticated two-sided audit. | Strictly rejects `LEGACY_APP_TELEMETRY`, uncorroborated manual UI clicks, heuristic rule alerts (`APPROVED`, `SUSPICIOUS`, `BLOCKED`). |
| **Stage 3** | **Evidence Reviewed** | Evidence underwent human reviewer adjudication or automated batch matching without pending quarantine. | Blocked if matching status is `AMBIGUOUS_MATCH`, `UNMATCHED`, or review is uncompleted. |
| **Stage 4** | **Outcome Independently Verified** | **Fraud**: Corroborated external chargeback.<br/>**Legitimate**: Elapsed maturation horizon without dispute OR affirmative dual-sided cardholder verification. | **Representment Reversal Rule**: A merchant representment win (`DISPUTE_REVERSED`) alone does **NOT** satisfy Stage 4 as verified-legitimate without affirmative cardholder corroboration. |
| **Stage 5** | **Label Eligible for Training** | Must satisfy Stages 1–4, binary numeric label (0 or 1), terminal state. | **Synthetic Data Rule**: Synthetic test data is strictly barred from Stage 5. Uncorroborated reversals and unmatured records blocked. |

---

## 5. Event Sequencing, Out-of-Order Protection & Idempotency

### 5.1 Out-of-Order Protection
When processing distributed banking dispute files, notices may arrive out of chronological order:
- If a transaction has already achieved a definitive terminal outcome (`CONFIRMED_FRAUD`, `DISPUTE_REVERSED`, `CONFIRMED_LEGITIMATE`), an incoming event with an **earlier timestamp** and an interim status (`DISPUTED_PENDING`) is logged to `label_lifecycle_history` as an out-of-order event, but **does not regress** the conclusive label state.
- Secondary chargebacks or post-reversal arbitration notices arriving with a **later timestamp** supersede prior states and update the ground truth accordingly.

### 5.2 Cryptographic Batch Idempotency
- Every incoming CSV batch is hashed using SHA-256 before processing.
- If the exact hash exists in `batch_ingestion_records` with status `SUCCESS`, the batch is skipped with status `DUPLICATE_BATCH_SKIPPED`.
- Re-processing requires explicit administrative override (`force_reprocess=True`).

### 5.3 Intra-Batch and Cross-Batch Event Deduplication
- Natural key `(source, source_event_id)` is enforced via SQLite `UNIQUE` constraints and in-memory tracking.
- Duplicate events within a batch are flagged in `row_errors` and excluded from double-counting.

---

## 6. First Real Batch Controlled Import Procedure (SOP)

Before any external dispute file may be imported into the live SENTINEL AI database:

### Step 1: Governance & Authorization Sign-Off
1. Verify that formal legal and data protection authorization exists to process the data feed.
2. Confirm that the file originated from an authorized payment network or merchant acquirer.
3. Securely transfer the file via TLS/SFTP with access restricted to authorized risk engineers.

### Step 2: Format & Pre-Import Validation
1. Verify that the file complies with this CSV contract specification.
2. Inspect column delimiters, date formats, and currency codes.

### Step 3: Verified Pre-Import Database Backup
1. Execute an online database backup using [`backup_database()`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/migration.py):
   ```python
   from src.ingestion.migration import backup_database, verify_database_integrity
   backup_path = backup_database("sentinel_fraud.db", backup_dir="backups")
   valid, msg = verify_database_integrity(backup_path)
   assert valid, f"Backup failed integrity verification: {msg}"
   ```

### Step 4: Dry-Run Execution & Telemetry Review
1. Execute [`DisputeBatchIngestionEngine.ingest_csv_file(conn, csv_path, dry_run=True)`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/csv_ingestion.py).
2. Review the generated dry-run report:
   - Verify `total_rows`, `accepted_events`, `rejected_rows`.
   - Inspect `proposed_inserts_dispute_events` and `proposed_label_updates`.
   - Review all `ambiguous_matches` and `unmatched_events`.
   - Confirm that the dry run performed **zero mutations** on the database.

### Step 5: Explicit Operational Approval
1. Present the dry-run summary to the designated Risk Operations Lead.
2. Obtain written/logged operational approval prior to live execution.

### Step 6: Atomic Live Ingestion
1. Execute live ingestion:
   ```python
   engine = DisputeBatchIngestionEngine()
   summary = engine.ingest_csv_file(conn, csv_path, dry_run=False)
   assert summary["status"] in ("SUCCESS", "PARTIAL_SUCCESS")
   ```

### Step 7: Post-Import Integrity & Reconciliation Audit
1. Run SQLite integrity check: `PRAGMA integrity_check`.
2. Execute [`VerifiedDataOperationsReporter.generate_operational_audit(conn)`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/operations_reporter.py) to audit updated counts.
3. Execute [`EvidenceGovernanceEngine.audit_database_governance(conn)`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/evidence_governance.py) to confirm label governance classifications.

### Step 8: Rollback Procedure (If Anomalies Detected)
If corrupted records, inconsistent matching, or unrecoverable batch errors are detected:
1. Terminate all active connections to the database.
2. Restore from the pre-import verified backup using [`restore_database()`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/migration.py).
3. Validate database integrity post-restoration.
4. Quarantine the source CSV file and log an operational incident report.
