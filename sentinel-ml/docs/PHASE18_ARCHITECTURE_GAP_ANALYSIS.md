# SENTINEL AI ML — Phase 18: Ingestion Architecture Gap Analysis

**Document Version**: `1.0.0`  
**Governing Phase**: Phase 18 (Authorized Data Acquisition Strategy & Partner Outreach Preparation)  
**Date**: October 27, 2026  
**Status**: APPROVED SOURCE-BACKED ARCHITECTURAL AUDIT  

---

## 1. Executive Summary & Central Architectural Question

The primary technical inquiry of Phase 18 is:

> **"Can the current SENTINEL AI ingestion architecture accept both an authorized transaction ledger and independently verifiable outcome evidence, or must we implement a separate transaction-ledger import capability before beginning the pilot?"**

### Definitive Finding:
**NO. The current SENTINEL AI ingestion architecture CANNOT import an authorized transaction ledger.**

A rigorous inspection of all source code in [`src/ingestion/`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion) confirms that the existing pipeline implements an ingestion engine **exclusively for dispute events** ([`DisputeBatchIngestionEngine`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/csv_ingestion.py)). The codebase currently contains **zero** classes, CLI scripts, or functions capable of parsing, validating, and batch-importing a partner's transaction ledger into the SQLite `transactions` table.

Before an authorized Option A pilot can proceed, SENTINEL AI **must design and implement a dedicated Transaction Ledger Ingestion Engine** (proposed for Phase 19).

---

## 2. Comprehensive Architectural Capability Audit

The table below traces the seven operational capabilities specified in Phase 18, citing exact repository file paths, schema tables, and function calls:

| # | Capability Area | Implementation Status | Repository Evidence & Function Trace | Architectural Findings & Gaps |
|---|---|---|---|---|
| **1** | **Importing an Authorized Transaction Ledger** | **MISSING (CRITICAL GAP)** | *No implementation in `src/`.* Only unit test `setUp()` methods execute `INSERT INTO transactions ...` ([`tests/test_dispute_feed_integration.py#L48-L60`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/tests/test_dispute_feed_integration.py#L48-L60)). In Java, only the desktop GUI inserts via `TransactionDAO.java`. | **Gap**: No batch CSV parser, schema validator, or SHA-256 deduplicator exists for transaction records. The pipeline assumes transactions already pre-exist in the database. |
| **2** | **Importing Independently Verifiable Dispute Events** | **IMPLEMENTED & TESTED** | [`src/ingestion/csv_ingestion.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/csv_ingestion.py): [`DisputeBatchIngestionEngine.ingest_csv_file()`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/csv_ingestion.py#L66). Tables: `batch_ingestion_records`, `dispute_events`. | Parses 8 mandatory headers, computes SHA-256 batch hash, prevents duplicate batch ingestion, validates field constraints, and supports `dry_run=True` simulation. |
| **3** | **Matching Dispute Events to Previously Imported Transactions** | **IMPLEMENTED & TESTED** | [`src/ingestion/matching.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/matching.py): [`DeterministicTransactionMatcher.match_event()`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/matching.py#L38). | Tier 1 exact matching (`tx_id`, ARN, RRN). Tier 2 composite fallback (masked card, currency, cent amount, $\pm 3$ days window). Quarantines ambiguous and unmatched events without modifying transaction labels. |
| **4** | **Preserving Evidence Provenance & Reviewer Decisions** | **IMPLEMENTED & TESTED** | [`src/ingestion/reviewer_workflow.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/reviewer_workflow.py): [`ReviewerWorkflowEngine.record_audit_review_decision()`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/reviewer_workflow.py#L136). Table: `label_lifecycle_history`. | Logs forensic evidence event in `dispute_events`, updates `audit_sampling_records`, records non-generic documentary evidence reference, and logs reviewer ID and timestamp. |
| **5** | **Handling Unmatched, Ambiguous, Duplicate, Reversed & Out-of-Order Events** | **IMPLEMENTED & TESTED** | [`src/ingestion/csv_ingestion.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/csv_ingestion.py), [`src/ingestion/label_lifecycle.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/label_lifecycle.py): [`LabelLifecycleEngine.reconcile_dispute_event()`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/label_lifecycle.py#L183). | - Ambiguous: Quarantined with `candidate_tx_ids` JSON.<br/>- Unmatched: Quarantined with `matched_tx_id = NULL`.<br/>- Duplicate: SHA-256 batch skip & `(source, source_event_id)` constraint.<br/>- Out-of-order: Stale interim claims do not regress terminal outcomes. |
| **6** | **Preventing Unverified Labels from Becoming Training-Eligible** | **IMPLEMENTED & TESTED** | [`src/ingestion/evidence_governance.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/evidence_governance.py): [`EvidenceGovernanceEngine.evaluate_label_governance()`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/evidence_governance.py#L51). | 5-stage verification model. Rejects synthetic records (`is_synthetic=True`), legacy UI flags (`LEGACY_APP_TELEMETRY`), heuristic alert verdicts, uncorroborated representment wins, and non-terminal states from Stage 5. |
| **7** | **Exporting Admitted Dataset with Versioning & Manifest** | **IMPLEMENTED & TESTED** | [`src/ingestion/dataset_exporter.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/dataset_exporter.py): [`VersionedDatasetExporter.export_dataset()`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/dataset_exporter.py#L57). | Exports train/val/test Parquet partitions, strips PII and post-outcome fields, applies salted SHA-256 pseudonyms, and generates `dataset_manifest.json` with partition record counts and SHA-256 checksums. |

---

## 3. Deep-Dive on the Missing Transaction-Ledger Ingestion Capability

### 3.1 Why the Gap Exists
In Phases 8 through 16, pipeline development focused on the **dispute ingestion and evidence governance layer**. It was assumed that settled transaction records were already populated in SQLite by the Java application or database seeders. 

However, in an operational Option A pilot:
1. The partner provides two distinct data feeds:
   - Feed 1: **Transaction Ledger CSV** (the baseline settled transactions).
   - Feed 2: **Dispute / Outcome Event CSV** (the chargebacks, inquiries, and customer claims).
2. While Feed 2 is fully supported by `DisputeBatchIngestionEngine`, Feed 1 has no ingestion mechanism. 

### 3.2 Consequences If Left Unaddressed
If a partner delivers an authorized transaction export today:
- SENTINEL AI would have to manually execute custom SQL insert scripts, bypassing schema validation, deduplication, and audit logging.
- Manual insertion risks foreign-key integrity failures, missing feature fields, and unrecorded provenance.
- Ingestion would lack cryptographic SHA-256 batch tracking and non-mutating dry-run verification.

---

## 4. Proposed Transaction Ledger Ingestion Engine (Phase 19 Blueprint)

To close this gap cleanly without disturbing existing components, a dedicated `TransactionLedgerIngestionEngine` should be designed and implemented in a subsequent phase:

```mermaid
flowchart TD
    CSV[Partner Transaction Ledger CSV] --> VAL[Row-Level & Schema Validator]
    VAL --> HASH[Compute File SHA-256 Checksum]
    HASH --> DEDUP{Batch Already Ingested?}
    DEDUP -- Yes (SUCCESS) --> SKIP[DUPLICATE_BATCH_SKIPPED]
    DEDUP -- No --> DRY{dry_run == True?}
    DRY -- Yes --> REP[Generate Dry-Run Telemetry & Rollback]
    DRY -- No --> ATOMIC[Atomic SQLite Transaction]
    
    ATOMIC --> BATCH_REC[Insert batch_ingestion_records]
    ATOMIC --> TX_INS[Insert transactions Table]
    ATOMIC --> LBL_INIT[Initialize transaction_labels: UNMATURED]
    ATOMIC --> HIST_INIT[Log label_lifecycle_history: BATCH_INITIALIZATION]
    ATOMIC --> COMMIT[Commit Transaction]
```

### 4.1 Required Component Specifications:
- **Module Name**: `src/ingestion/transaction_ledger_ingestion.py`.
- **Target Table**: `transactions` (and initializing `transaction_labels` with `current_state = 'UNMATURED'`, `numeric_label = NULL`, `provenance_source = provider_code`).
- **Cryptographic Tracking**: Log file hash and row counts in `batch_ingestion_records`.
- **Pre-flight Validation**: Verify positive amounts, ISO 4217 currency, valid timestamps, masked PANs (`Visa •• 1234`), and required native feature attributes.
- **Dry-Run Mode**: Support `dry_run=True` returning proposed inserts and row validation errors with zero database writes.

---

## 5. Architectural Readiness Summary

```
[Dispute Event Ingestion]   --> 100% OPERATIONAL (DisputeBatchIngestionEngine, Matching, Governance)
[Transaction Matching]      --> 100% OPERATIONAL (DeterministicTransactionMatcher)
[Label State Machine]       --> 100% OPERATIONAL (LabelLifecycleEngine)
[Evidence Governance]       --> 100% OPERATIONAL (EvidenceGovernanceEngine)
[Dataset Export]            --> 100% OPERATIONAL (VersionedDatasetExporter)
--------------------------------------------------------------------------------------------------
[Transaction Ledger Import] --> 0% IMPLEMENTED (CRITICAL PREREQUISITE GAP FOR PILOT)
```

**Conclusion**: SENTINEL AI is fully prepared to match, govern, and export verified fraud outcomes, but **requires the implementation of a dedicated Transaction Ledger Ingestion Engine before executing an authorized data pilot.**
