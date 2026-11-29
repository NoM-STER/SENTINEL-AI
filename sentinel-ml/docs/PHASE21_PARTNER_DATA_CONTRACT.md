# SENTINEL AI ML — Phase 21: Partner Data Contract
**Technical Specification & Provider Field Mapping Contract**

**Document Version**: `1.0.0`  
**Governing Phase**: Phase 21 (Partner Pilot Readiness & Controlled Onboarding)  
**Date**: October 27, 2026  
**Status**: APPROVED TECHNICAL CONTRACT  

---

## 1. Scope & Implementation Source of Truth

This contract defines the authoritative data exchange specification between prospective data providers and SENTINEL AI. It reflects the exact implementation of:
- `TransactionLedgerIngestionEngine` ([`src/ingestion/ledger_ingestion.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/ledger_ingestion.py))
- `DisputeBatchIngestionEngine` ([`src/ingestion/csv_ingestion.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/csv_ingestion.py))
- `DeterministicTransactionMatcher` ([`src/ingestion/matching.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/matching.py))
- `EvidenceGovernanceEngine` ([`src/ingestion/evidence_governance.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/evidence_governance.py))

> [!CAUTION]
> **Strict Anti-PII & Zero-Credential Enforcement**:
> Under no circumstances does SENTINEL AI collect, ingest, or store full credit card numbers (PANs), card security codes (CVV/CVC/CID), banking passwords, PINs, social security numbers, or unencrypted cardholder names. The presence of forbidden credential fields triggers an immediate `PRIVACY VIOLATION` termination of the ingestion batch.

---

## 2. File Format & Delivery Specifications

1. **Format**: UTF-8 encoded, comma-separated values (CSV) with mandatory header row.
2. **Naming Convention**:
   - Transaction Ledger: `ledger_<partner_id>_<YYYYMMDD>_<batch_id>.csv`
   - Dispute Events Feed: `disputes_<partner_id>_<YYYYMMDD>_<batch_id>.csv`
3. **Cryptographic Checksum**: Every delivered file must be accompanied by an external SHA-256 digest (`.sha256`) to verify transit integrity.
4. **Timezone Standard**: All timestamps must be represented as Unix epoch timestamps in **milliseconds** (UTC).

---

## 3. Group A: Transaction Ledger Contract

The transaction ledger contains cleared payment authorizations.

### 3.1 Field Specification Table

| Column Name | Type | Constraint Level | Validation & Normalization Rules | Destination Schema Column | Matching & Native Feature Role |
|---|---|---|---|---|---|
| `tx_id` | String | **Mandatory** | Min length 3; non-empty; rejects generic placeholders (`""`, `"none"`, `"unknown"`, `"null"`, `"test"`). | `transactions.tx_id` (PRIMARY KEY) | Tier 1 Direct Exact Match. Stripped for ML inference. |
| `tx_timestamp` | Integer | **Mandatory** | Positive 64-bit integer Unix epoch milliseconds (UTC). Rejects non-integers, strings, and $\le 0$. | `transactions.tx_timestamp` | Tier 2 window matching ($\pm 300$s). Feature 8 (`utc_hour`) and Feature 9 (`utc_dow`). |
| `amount` | Float | **Mandatory** | Positive numeric $> 0.00$ and $\ge 0.01$. Rounded to cent precision (2 decimal places). Rejects NaN. | `transactions.amount` | Tier 2 cent-exact match ($\pm 0.005$). Native Feature 1 (`amount`) and Feature 2 (`amount_zscore`). |
| `currency` | String | **Mandatory** | Exactly 3 uppercase alphabetic characters conforming to ISO 4217 (e.g., `USD`, `INR`, `EUR`, `GBP`). | `transactions.currency` | Tier 2 Currency matching filter. Normalized for ML preprocessing. |
| `card_masked` | String | **Mandatory** | Masked card representation showing scheme/bullets and last 4 digits (e.g. `Visa •• 1234`, `MC •• 5678`). Must NOT contain 13–19 contiguous unmasked digits. | `transactions.card_masked` | Tier 2 composite fallback match. Native Feature 7 (`card_network_code`). |
| `user_id` | String | **Mandatory** | Salted, pseudonymous account identifier. Min length 1; rejects generic placeholders. | `transactions.user_id` | Historical profile lookup; velocity aggregation; device trust context. |
| `ip_address` | String | **Optional** | Truncated IP subnet (e.g., `192.168.1.0/24`) or network identifier. Defaults to `"0.0.0.0"`. | `transactions.ip_address` | Geolocation and IP velocity. |
| `location` | String | **Optional** | High-level geographical location (e.g., `"US"`, `"New York, US"`). Defaults to `"UNKNOWN"`. | `transactions.location` | Native Feature 6 (`impossible_travel_flag`). |
| `device_hash` | String | **Optional** | Salted SHA-256 fingerprint hash of customer device. Defaults to `"DEV_UNASSIGNED"`. | `transactions.device_hash` | Native Feature 5 (`device_trust_match`). |
| `is_vpn_tor` | Integer | **Optional** | Binary flag (`1` = Proxy/VPN/Tor; `0` = Residential/Commercial). Defaults to `0`. | `transactions.is_vpn_tor` | Native Feature 4 (`is_vpn_tor`). |
| `user_name` | String | **Optional** | Pseudonymous name. Defaults to `f"User_{user_id[:8]}"` to protect PII. | `transactions.user_name` | Legacy display field. Stripped for ML inference. |
| `bank` | String | **Optional** | Issuer or acquiring institution. Defaults to `'Chase'`. | `transactions.bank` | Informational metadata. |
| `session_duration_s` | Float | **Optional** | Total checkout elapsed seconds. Defaults to `0.0`. | Auxiliary | Auxiliary behavioral signal. |

### 3.2 Forbidden Sensitive Fields
The presence of any of the following column headers triggers an immediate `ValueError` and terminates file reading:
`{"cvv", "cvv2", "cvc", "cid", "pin", "ssn", "social_security", "password", "secret", "pan", "card_number", "full_pan", "unmasked_pan", "unmasked_card", "security_code"}`.

---

## 4. Group B: Outcome & Dispute Events Contract

The dispute feed contains external chargeback notifications, merchant inquiries, representment outcomes, and customer fraud claims.

### 4.1 Field Specification Table

| Column Name | Type | Constraint Level | Description & Validation Rules | Destination Schema Column | Matching & Lifecycle Role |
|---|---|---|---|---|---|
| `event_id` | String | **Mandatory** | Unique dispute identifier assigned by provider. Min 3 chars. | `dispute_events.event_id` (PRIMARY KEY) | Primary key for dispute evidence. |
| `source` | String | **Mandatory** | External feed or scheme identifier (e.g., `visa_tc40`, `mc_safe`, `merchant_acq_feed`). Must match authorized source whitelist. | `dispute_events.source` | Evidence governance authenticity check (Stage 2). |
| `source_event_id`| String | **Mandatory** | Acquirer or scheme dispute case reference. | `dispute_events.source_event_id` | Unique constraint on `(source, source_event_id)`. |
| `event_timestamp`| Integer | **Mandatory** | Unix epoch milliseconds (UTC) when claim was lodged. | `dispute_events.event_timestamp` | Evaluates claim order and maturation causality. |
| `dispute_amount` | Float | **Mandatory** | Contested amount ($> 0.00$), rounded to 2 decimal places. | `dispute_events.dispute_amount` | Cent-exact composite match ($\pm 0.005$). |
| `currency` | String | **Mandatory** | ISO 4217 3-letter code. Must match transaction authorization currency. | `dispute_events.currency` | Composite matching filter. |
| `reason_code` | String | **Mandatory** | Scheme reason code (e.g., `10.4_FRAUD`, `4837_FRAUD`). | `dispute_events.reason_code` | Audit classification in `label_lifecycle_history`. |
| `outcome_status`| String | **Mandatory** | Conclusive or provisional status: `CONFIRMED_FRAUD`, `DISPUTED_PENDING`, `DISPUTE_REVERSED`, `CONFIRMED_LEGITIMATE`. | `dispute_events.outcome_status` | Triggers label state transitions in `transaction_labels`. |
| `tx_id` | String | **Matching Hint**| Direct transaction reference matching Group A ledger. | `dispute_events.matched_tx_id` | Enables Tier 1 direct exact matching. |
| `card_masked` | String | **Matching Hint**| Masked card number matching authorization record. | Matching input | Enables Tier 2 composite fallback matching. |

---

## 5. Ingestion Engine Behaviors & Guarantees

### 5.1 Deduplication & Idempotency Rules
1. **Intra-Batch Duplicate**:
   - *Identical Attributes*: Idempotently skipped (`duplicate_transactions += 1`).
   - *Conflicting Attributes* (e.g. differing amount or timestamp): Quarantined under `CONFLICTING_BATCH_DUPLICATE`.
2. **Database-Level Duplicate**:
   - *Identical Attributes*: Skipped without mutation (`duplicate_transactions += 1`).
   - *Conflicting Attributes*: Quarantined under `CONFLICTING_DATABASE_DUPLICATE`. Under no circumstances is an existing record overwritten.
3. **Batch-Level Idempotency**:
   - Input files are hashed using SHA-256 upon ingestion.
   - Re-running an identical file returns `DUPLICATE_BATCH_SKIPPED` with zero database writes.

### 5.2 Quarantine & Sanitized Error Logging
- Malformed rows, non-numeric amounts, negative timestamps, or unmasked PANs are routed to `quarantined_records`.
- Quarantined payloads are sanitized via `mask_sensitive_string()`, masking any credit card details or account identifiers.
- Plain application logs record row numbers and error categories; raw card details are never written to log files.

### 5.3 Atomic Write Transactions
- Ingestion operates inside a single SQLite transaction (`conn.cursor()`).
- On any database constraint violation or unhandled exception, `conn.rollback()` executes immediately.
- Partial imports cannot leave orphaned records in `transactions`, `transaction_labels`, or `batch_ingestion_records`.

---

## 6. Unsupported Fields & Future Extensions

The following fields are explicitly **unsupported** by the current engine:
- Multi-currency conversion adjustments (e.g. authorization in GBP disputed in EUR routes to manual review).
- Full 16-digit card numbers and CVV codes (strictly barred).
- Real-time streaming webhooks (ingestion is batch CSV-first).
- In-memory concurrent multi-writer database access (SQLite single-writer model enforced).
