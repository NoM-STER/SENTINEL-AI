# SENTINEL AI ML — Phase 18: Provider Data Requirements Specification

**Document Version**: `1.0.0`  
**Governing Phase**: Phase 18 (Authorized Data Acquisition Strategy & Partner Outreach Preparation)  
**Date**: October 27, 2026  
**Status**: APPROVED PROVIDER-NEUTRAL DATA SPECIFICATION  

---

## 1. Overview & Data Architecture

To support an authorized Option A research pilot, prospective data providers supply data separated into three logical groups:
1. **Group A: Transaction Ledger** (Settled payment transactions).
2. **Group B: Outcome & Dispute Events** (External chargebacks, inquiries, and customer claims).
3. **Group C: Evidence Metadata** (Corroborating documentary evidence, audit provenance, and reviewer adjudications).

```mermaid
graph TD
    subgraph Group A: Transaction Ledger
        A1[tx_id / Salted Pseudonym]
        A2[tx_timestamp in UTC ms]
        A3[amount & currency]
        A4[card_masked & user_id]
        A5[device_hash, ip_address, is_vpn_tor, location]
    end

    subgraph Group B: Dispute Events
        B1[event_id & source]
        B2[source_event_id]
        B3[event_timestamp in UTC ms]
        B4[dispute_amount & currency]
        B5[reason_code & outcome_status]
        B6[Matching Hints: tx_id, card_masked]
    end

    subgraph Group C: Evidence Metadata
        C1[evidence_event_id / Reference]
        C2[source_authenticity_check]
        C3[reviewer_id & decision]
        C4[resolution_metadata & rationale]
        C5[governance_stage_status]
    end

    Group A --> Matcher[Deterministic Matcher]
    Group B --> Matcher
    Matcher --> Reconciler[Label Lifecycle Engine]
    Group C --> Reconciler
    Reconciler --> Database[(SQLite Schema V1)]
```

---

## 2. Group A: Transaction Ledger Specification

The transaction ledger represents baseline payment authorizations. Records must be delivered as standard CSV files conforming to this specification.

### 2.1 Field Definitions & Classification

| Field Name | Type | Requirement Level | Description & Validation Rules | Native Feature Mapping |
|---|---|---|---|---|
| `tx_id` | String | **Mandatory** | Stable, unique pseudonymous identifier. Min 3 chars. | Primary key in `transactions(tx_id)`. |
| `tx_timestamp` | Integer | **Mandatory** | Unix epoch timestamp in milliseconds (UTC). Positive integer. | Used for temporal ordering and velocity calculation. |
| `amount` | Decimal | **Mandatory** | Transaction amount. Positive float rounded to 2 decimal places ($> 0.00$). | Feature 1: `amount`. Base for Feature 2: `amount_zscore_user`. |
| `currency` | String | **Mandatory** | Exactly 3 uppercase letters conforming to ISO 4217 (`USD`, `INR`, `EUR`). | Normalization filter and composite matching criterion. |
| `card_masked` | String | **Mandatory** | Masked PAN showing scheme and last 4 digits only (e.g. `Visa •• 1234`). | Composite fallback matching and velocity aggregation. |
| `user_id` | String | **Mandatory** | Salted, pseudonymous customer account identifier. | Aggregates user profile (historical mean, std dev, transaction counts). |
| `device_hash` | String | **Recommended** | Salted SHA-256 hash of device fingerprint (browser/OS/canvas). | Feature 7: `device_change_count` (unique devices per user in 30d). |
| `ip_address` | String | **Recommended** | Truncated IP address (e.g., `/24` IPv4 subnet `192.168.1.0/24`) or salted hash. | Velocity aggregation across sessions and geographic mapping. |
| `is_vpn_tor` | Integer | **Optional** | Binary flag (`1` = Proxy/VPN/Tor detected; `0` = Clean residential/commercial IP). | Feature 6: `is_vpn_tor`. If omitted, defaults to `0`. |
| `location` | String | **Optional** | High-level geographical location (e.g., `City, Country` or ISO country code). | Feature 8: `location_risk_score`. |
| `session_duration_s` | Float | **Optional** | Elapsed time in seconds from checkout page entry to submission click. | Feature 9: `session_duration_s`. If omitted, defaults to `0.0`. |

> [!NOTE]
> **Proposed Extension Note**:
> While `transactions` schema in SQLite already possesses these columns, the batch parser for this file ([`TransactionLedgerIngestionEngine`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/PHASE18_ARCHITECTURE_GAP_ANALYSIS.md)) is a proposed Phase 19 extension.

---

## 3. Group B: Outcome & Dispute Events Specification

Reuses the versioned, provider-neutral Phase 15 CSV Contract ([`docs/DISPUTE_FEED_INTEGRATION_CONTRACT.md`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/DISPUTE_FEED_INTEGRATION_CONTRACT.md)).

### 3.1 Field Definitions & Classification

| Field Name | Type | Requirement Level | Description & Validation Rules | Ingestion Engine Field |
|---|---|---|---|---|
| `event_id` | String | **Mandatory** | Unique dispute identifier assigned by provider. Min 3 chars. | `dispute_events(event_id)` primary key. |
| `source` | String | **Mandatory** | Provider or system code (e.g., `merchant_acq_feed`, `visa_tc40`). | `dispute_events(source)`. Checked against whitelist. |
| `source_event_id` | String | **Mandatory** | Acquirer or scheme dispute case reference number. | Unique constraint on `(source, source_event_id)`. |
| `event_timestamp` | Integer | **Mandatory** | Unix epoch milliseconds (UTC) when dispute was lodged. | `dispute_events(event_timestamp)`. Evaluates maturation. |
| `dispute_amount` | Decimal | **Mandatory** | Contested amount ($> 0.00$), rounded to 2 decimal places. | `dispute_events(dispute_amount)`. Cent-level matching ($\pm 0.005$). |
| `currency` | String | **Mandatory** | ISO 4217 3-letter code. Must match authorization currency. | `dispute_events(currency)`. |
| `reason_code` | String | **Mandatory** | Scheme dispute reason code (e.g., `10.4_FRAUD`, `4837`, `RECOG_FRAUD`). | `dispute_events(reason_code)`. |
| `outcome_status` | String | **Mandatory** | Enum: `CONFIRMED_FRAUD`, `DISPUTED_PENDING`, `DISPUTE_REVERSED`, `CONFIRMED_LEGITIMATE`. | Triggers state transitions in `transaction_labels`. |
| `tx_id` | String | **Matching Hint** | Internal transaction identifier matching Group A ledger. | Enables Tier 1 direct exact matching. |
| `card_masked` | String | **Matching Hint** | Masked card number matching authorization record. | Enables Tier 2 composite fallback matching. |
| `user_id` | String | **Matching Hint** | Pseudonymous customer ID. | Matching verification aid. |
| `tx_timestamp_hint`| Integer | **Matching Hint** | Estimated authorization timestamp (UTC ms). | Bounds composite matching window ($\pm 3$ calendar days). |

---

## 4. Group C: Evidence Metadata Specification

Evidence metadata establishes the documentary corroboration and auditability of the label. Captured automatically during ingestion or recorded by human reviewers during triage.

### 4.1 Metadata Attributes

| Metadata Attribute | Type | Storage Location | Governance Requirement |
|---|---|---|---|
| `evidence_event_id` | String | `transaction_labels(evidence_event_id)` | Mandatory for conclusive states. Non-generic string ($\ge 4$ chars). Rejects `"none"`, `"n/a"`, `"unknown"`. |
| `source_authenticity` | String | `dispute_events(source)` | Must match an authorized external feed or verified two-sided reviewer channel. Rejects `LEGACY_APP_TELEMETRY`. |
| `reviewer_id` | String | `label_lifecycle_history(actor)` | Mandatory for manual review decisions. Identifies the analyst adjudicating the claim. |
| `reviewed_timestamp` | Integer | `dispute_events(resolution_metadata)` | UTC epoch ms when documentary review was completed. |
| `resolution_metadata` | JSON String | `dispute_events(resolution_metadata)` | Serialized JSON containing reviewer notes, corroborating document citations, and representment proof. |
| `governance_stage` | Enum | Evaluated dynamically | Reflects progress through 5-stage lifecycle (`STAGE_1` through `STAGE_5_TRAINING_ELIGIBLE`). |

---

## 5. Schema Mapping: Provider Fields to Native Feature Vectors

SENTINEL AI requires exactly 9 native features for machine learning inference and training. The table below illustrates how provider ledger fields map to the feature extraction pipeline ([`src/features/native_features.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/features/native_features.py)):

| Feature # | Native Feature Name | Mathematical / Logical Derivation | Derived From Provider Fields | Cold-Start Fallback |
|---|---|---|---|---|
| **1** | `amount` | Transaction monetary magnitude. | `amount` | None (mandatory field). |
| **2** | `amount_zscore_user` | $z = \frac{\text{amount} - \mu_{\text{user}}}{\sigma_{\text{user}}}$ based on user history. | `amount`, `user_id`, historical amounts | $0.0$ if user has $< 2$ prior transactions. |
| **3** | `velocity_1m` | Count of transactions by `user_id` in past 60s. | `tx_timestamp`, `user_id` | $1.0$ (current transaction). |
| **4** | `velocity_1h` | Count of transactions by `user_id` in past 3600s. | `tx_timestamp`, `user_id` | $1.0$ (current transaction). |
| **5** | `velocity_24h` | Count of transactions by `user_id` in past 86400s. | `tx_timestamp`, `user_id` | $1.0$ (current transaction). |
| **6** | `is_vpn_tor` | Binary flag for proxy, VPN, or Tor exit node. | `is_vpn_tor` | $0$ (assumed non-proxy). |
| **7** | `device_change_count`| Count of distinct `device_hash` values for `user_id` in 30d. | `device_hash`, `user_id`, `tx_timestamp` | $1$ (current device). |
| **8** | `location_risk_score`| Normalized risk weight ($0\text{--}100$) based on country/city. | `location` | $10.0$ (baseline domestic risk). |
| **9** | `session_duration_s` | Total checkout interaction seconds before submission. | `session_duration_s` | $0.0$ (instantaneous checkout). |

---

## 6. Data Integrity & Rejection Rules

Incoming batch files are evaluated against automated validation rules prior to database persistence:

1. **Header Validation**: Files missing any mandatory header in Group A or Group B are rejected immediately before reading data rows.
2. **Cryptographic Deduplication**: Batches with identical SHA-256 hashes are idempotently skipped (`DUPLICATE_BATCH_SKIPPED`).
3. **Cent-Level Monetary Precision**: Negative amounts, non-numeric strings, or values exceeding 2 decimal places are flagged as rejected rows.
4. **Temporal Ordering & Positive Timestamps**: Non-positive or future timestamps exceeding $\pm 24$ hours of system clock trigger validation warnings.
5. **Masking Verification**: If unmasked 16-digit card numbers or CVVs are detected, the ingestion pipeline terminates immediately, rejects the file, and alerts operators to an immediate privacy violation.
