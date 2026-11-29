# SENTINEL AI ML — Phase 18: Decision Log

**Document Version**: `1.0.0`  
**Governing Phase**: Phase 18 (Authorized Data Acquisition Strategy & Partner Outreach Preparation)  
**Date**: October 27, 2026  
**Status**: APPROVED DECISION LOG & ARCHITECTURAL ROADMAP  

---

## 1. Executive Summary: The Central Architectural Question

**Question**: *Can the current SENTINEL AI ingestion architecture accept both an authorized transaction ledger and independently verifiable outcome evidence, or must we implement a separate transaction-ledger import capability before beginning the pilot?*

**Authoritative Answer**: **NO. The current ingestion architecture CANNOT accept an authorized transaction ledger.** A separate transaction-ledger import capability (`TransactionLedgerIngestionEngine`) must be implemented before beginning the partner pilot.

### Summary of Evidence
1. `DisputeBatchIngestionEngine` (`src/ingestion/csv_ingestion.py`) exclusively parses dispute events (`dispute_id`, `chargeback_code`, etc.) into `dispute_events` and matches them against pre-existing rows in `transactions`.
2. Across the entire `src/` codebase, there are zero statements (`INSERT INTO transactions`) that import transaction ledgers in bulk from CSV, Parquet, or JSON.
3. In Java, `TransactionDAO.java` only inserts single simulated transactions generated in the desktop UI.
4. Therefore, without a dedicated transaction-ledger ingestion engine, SENTINEL AI cannot load historical or incremental partner transaction ledgers, leaving dispute events with no underlying ledger records to match against.

---

## 2. Decisions Supported by Repository Evidence

| Decision # | Architectural / Operational Decision | Repository Evidence / Code Artifact | Operational Rationale |
|---|---|---|---|
| **DEC-18-01** | **Mandatory Implementation of `TransactionLedgerIngestionEngine` Prior to Pilot Data Import** | Complete absence of CSV/batch ledger ingestion in `src/ingestion/` (verified via `grep -rn "INSERT INTO transactions"` across `sentinel-ml/src/`). | Before a partner can provide historical disputes, their cleared transaction ledger must reside in `transactions` with properly mapped native features. |
| **DEC-18-02** | **Strict Separation of Ledger Import Engine from Dispute Import Engine** | `src/ingestion/csv_ingestion.py` (`DisputeBatchIngestionEngine`) is tightly coupled to dispute lifecycle rules and schema. | Single Responsibility Principle. Transaction ledger ingestion handles feature parsing, timestamp bounds, and amount scales, whereas dispute ingestion handles chargeback reason codes, representment outcomes, and multi-tier matching. |
| **DEC-18-03** | **Enforcement of Two-File Partner Delivery Model (Group A + Group B)** | Group A specification in `docs/PHASE18_PROVIDER_DATA_REQUIREMENTS.md` and Group B contract in `docs/DISPUTE_FEED_INTEGRATION_CONTRACT.md`. | Separates transaction fact generation from dispute event arrival, matching real-world merchant operations where transactions clear daily but chargebacks arrive 15–90 days later. |
| **DEC-18-04** | **Rejection of Raw PII and Mandate for Salted Hashing (`HMAC-SHA256`)** | Privacy safeguards in `docs/PHASE18_PROVIDER_DATA_REQUIREMENTS.md` and `docs/PHASE18_PILOT_PROPOSAL.md`. | Directly ingesting raw cardholder names, email addresses, or phone numbers violates GDPR/FERPA and creates severe compliance liability. Native features require only behavioral and pseudonymous hashes (`user_id`, `device_hash`). |
| **DEC-18-05** | **Zero Mutation of `sentinel_fraud.db` During Phase 18** | Read-only verification (`PRAGMA query_only = ON`), confirming 2,343 transactions, `user_version = 1`, 0 dispute events, gate status `BLOCKED_NO_VERIFIED_LABELS`. | Maintains baseline data integrity during strategic planning and ensures no unverified synthetic or external records contaminate the production database. |
| **DEC-18-06** | **Retention of Baseline Admission Gates ($\ge 250$ Verified Frauds, $\ge 2,500$ Matured Legitimate)** | Hardcoded thresholds in `src/ingestion/admission_gates.py`. | Prevents premature model training on small, unrepresentative, or high-variance samples. |

---

## 3. Assumptions That Remain Unverified

| Assumption # | Statement of Assumption | Operational Risk if Invalid | Mitigation / Verification Action Required |
|---|---|---|---|
| **ASSUMP-18-01** | **Partner possesses sufficient transaction and dispute volume** ($\ge 25,000$ transactions and $\ge 250$ disputes). | Inability to satisfy `NativeDatasetAdmissionGates` within the planned 90-day pilot horizon. | Perform candidate screening using Partner Evaluation Criteria (Section 4 of `docs/PHASE18_PILOT_PROPOSAL.md`) before executing DPA. |
| **ASSUMP-18-02** | **Partner logs device and session signals** (`is_vpn_tor`, `device_hash`, `session_duration_s`). | Native feature vectors will contain higher rates of null/default values, degrading ML classifier feature richness. | Documented fallback mapping in `docs/PHASE18_PROVIDER_DATA_REQUIREMENTS.md` (e.g. hashing `User-Agent + IP subnet` for `device_hash`, using duration defaults if unlogged). |
| **ASSUMP-18-03** | **Partner's payment processor dispute exports contain stable transaction identifiers** (`transaction_id` or `payment_intent_id`). | Ingestion would be forced to rely entirely on Tier 2 fuzzy matching (`amount`, `timestamp_window`, `card_prefix`), increasing manual reviewer adjudication workload. | Require Group B CSV to include either `transaction_id` or a consistent processor reference (`processor_ref`). |
| **ASSUMP-18-04** | **Dispute reversal codes reflect genuine merchant victories rather than unverified chargeback drops**. | `DISPUTE_REVERSED` might be erroneously treated as non-fraud. | Maintained DEC-17-04: Reversal events require Stage 4 human review before admitting as legitimate training labels. |

---

## 4. Questions Requiring Partner or Institutional Input

| Inquiry # | Core Question | Addressed Stakeholder | Decision Impact |
|---|---|---|---|
| **INQ-18-01** | **Can the partner execute a standard academic/research Data Protection Agreement (DPA)?** | Partner Legal / Compliance Counsel | Legal prerequisite. If the partner cannot sign within 30 days, outreach must pivot to alternative candidates (e.g. university campus commerce). |
| **INQ-18-02** | **What is the empirical dispute/chargeback rate on the partner's payment rail?** | Partner Risk / Fraud Operations Lead | Determines required transaction sample size. If dispute rate is $0.2\%$, reaching 250 verified frauds requires 125,000 cleared transactions. If dispute rate is $1.0\%$, only 25,000 transactions are needed. |
| **INQ-18-03** | **Can the partner provide an export of cleared transactions spanning a historical window (e.g., past 90–180 days)?** | Partner Data Engineering Lead | Historical exports allow immediate retrospective matching of already-matured chargebacks, dramatically shortening the waiting time to reach 250 verified frauds. |
| **INQ-18-04** | **What is the institutional IRB / Data Governance review requirement for the research team?** | Faculty Sponsor / Institutional Review Board | Clarifies whether campus transaction data (e.g. student dining/parking) requires explicit IRB exemption before pilot dataset receipt. |

---

## 5. Implementation Changes Proposed for Later Phases

To transition from planning (Phase 18) to operational execution, the following technical components are scheduled for **Phase 19 (Authorized Ledger Ingestion Implementation & Validation)**:

```
+---------------------------------------------------------------------------------------+
|                                      PHASE 19 SCOPE                                   |
+---------------------------------------------------------------------------------------+
|  1. src/ingestion/ledger_ingestion.py                                                |
|     - TransactionLedgerIngestionEngine class                                          |
|     - SHA-256 batch checksumming and ingestion_batches tracking                      |
|     - Strict column validation (9 native feature mapping + schema v1 fields)          |
|     - Dry-run validation mode (dry_run=True) returning ProposedLedgerSummary          |
|     - Quarantine handling for corrupt, duplicate, or out-of-bounds records            |
|                                                                                       |
|  2. src/ingestion/quarantine_manager.py                                               |
|     - Quarantine table initialization and error logging for unparseable records       |
|                                                                                       |
|  3. tests/test_ledger_ingestion.py                                                    |
|     - Full test suite covering valid batch parsing, idempotency, duplicate           |
|       rejection, schema compliance, missing columns, and quarantine routing          |
|                                                                                       |
|  4. End-to-End Synthetic Import Integration Test                                      |
|     - Ingest mock ledger -> Ingest mock disputes -> Reconcile labels ->               |
|       Verify admission gate evaluation on isolated SQLite database                   |
+---------------------------------------------------------------------------------------+
```

### Proposed Phase 19 Implementation Blueprint
- **File**: `src/ingestion/ledger_ingestion.py`
- **Class**: `TransactionLedgerIngestionEngine`
- **Methods**:
  - `validate_csv_schema(file_path: Path) -> ValidationReport`
  - `compute_file_checksum(file_path: Path) -> str`
  - `ingest_transaction_ledger(file_path: Path, dry_run: bool = True) -> IngestionResult`
  - `_parse_and_map_record(row: Dict[str, str]) -> Dict[str, Any]`
  - `_quarantine_record(row: Dict[str, str], reason: str, batch_id: str)`
- **Safety Guarantee**: Ingestion must operate under an atomic database transaction (`BEGIN IMMEDIATE`) with automatic rollback on unhandled exceptions and full `dry_run` support.

---

## 6. Phase 18 Approval & Sign-Off

- **Lead Engineer / Author**: SENTINEL AI ML Architecture Agent
- **Verification Status**: Read-only verification complete. Database intact (`user_version = 1`, 2,343 rows). Test suites: 116/116 Python unit tests passed; 20/20 Java contract/shadow tests passed.
- **Next Mandatory Step**: Await user approval of Phase 18 recommendations and decision log before initiating Phase 19 implementation.
