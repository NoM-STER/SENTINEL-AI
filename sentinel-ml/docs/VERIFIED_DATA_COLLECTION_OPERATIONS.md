# SENTINEL AI ML — Verified Data Collection Operations Manual

**Document Version**: `1.0.0`  
**Governing Phase**: Phase 14 (Verified Data Collection Operations)  
**Date**: October 19, 2026  
**Status**: APPROVED STANDARD OPERATING PROCEDURE (SOP)  

---

## 1. Executive Summary & Purpose

The purpose of this operational manual is to establish a rigorous, auditable, and verifiable pipeline for collecting independently corroborated fraud and legitimate transaction labels in SENTINEL AI.

> [!IMPORTANT]
> **Core Anti-Fabrication Safeguard**:
> Machine learning models cannot learn authentic fraud patterns from uncorroborated heuristic alerts or simulated labels. In SENTINEL AI:
> 1. Heuristic verdicts (`APPROVED`, `CHALLENGED`, `SUSPICIOUS`, `BLOCKED`) are **detector outputs**, never training labels.
> 2. Manual analyst UI actions without independent external evidence are **selection-biased triage**, not ground-truth labels.
> 3. Approved transactions that never receive a dispute **cannot** be treated as legitimate until the liability window has fully elapsed (90–120 days) or they have undergone rigorous two-sided audit verification.
> 4. All training labels must trace directly to external dispute feeds (Visa TC40, Mastercard SAFE, bank chargebacks) or randomized two-sided cardholder audits backed by documented forensic evidence.

---

## 2. Ingestion Pipeline Architecture

The verified label ingestion framework bridges operational payment rail events with the ML feature store and training dataset exporter:

```mermaid
flowchart TD
    subgraph External Dispute Sources
        E1[Visa TC40 Feed]
        E2[Mastercard SAFE Feed]
        E3[Issuer Bank Chargebacks]
    end

    subgraph Settled Production Traffic
        T1[Approved Transactions]
    end

    subgraph Ingestion & Sampling Engine
        B1[CSV Ingestion Engine<br/>SHA-256 Checksum & Dedup]
        M1[Deterministic Matcher<br/>Tier 1: Exact / Tier 2: Composite]
        S1[Randomized Audit Sampler<br/>1% Low-Value / 3% High-Value]
    end

    subgraph Reviewer & Quarantine
        Q1[Quarantine Queue<br/>Ambiguous & Unmatched]
        R1[Reviewer Workflow Engine<br/>Mandatory Evidence Validation]
    end

    subgraph SQLite Storage Schema V1
        D1[(dispute_events)]
        D2[(transaction_labels)]
        D3[(label_lifecycle_history)]
        D4[(audit_sampling_records)]
    end

    E1 & E2 & E3 --> B1
    B1 --> M1
    M1 -- Exact Match --> D1
    M1 -- Ambiguous Match --> Q1
    Q1 --> R1
    
    T1 --> S1
    S1 --> D4
    D4 -- Sampled (Draw <= p) --> R1
    
    R1 -- Forensic Decision --> D1
    D1 & R1 --> D2
    D2 --> D3
```

---

## 3. CSV Dispute Batch Ingestion Procedure

External dispute feeds are ingested via structured CSV batch files processed by `DisputeBatchIngestionEngine` (`src/ingestion/csv_ingestion.py`).

### 3.1 Mandatory CSV Headers

Every dispute file must provide at least the following 8 standardized columns:

| Header Name | Type | Description | Example |
|---|---|---|---|
| `event_id` | String | Unique external identifier for the dispute event | `DISP-2026-10-881` |
| `source` | String | Name or code of the dispute reporting entity | `visa_tc40`, `mc_safe`, `issuer_chargeback` |
| `source_event_id` | String | Reporting system's internal reference number | `TC40-REF-99214` |
| `event_timestamp` | Integer | Unix epoch timestamp in milliseconds when dispute was logged | `1760851200000` |
| `dispute_amount` | Decimal | Monetary amount under dispute (positive numeric) | `249.50` |
| `currency` | String | ISO 4217 three-letter currency code | `USD`, `INR`, `EUR` |
| `reason_code` | String | Scheme dispute reason code or narrative category | `10.4` (Other Fraud - Card-Absent), `4837` |
| `outcome_status` | String | Legal state of the dispute claim | `CONFIRMED_FRAUD`, `DISPUTED_PENDING`, `DISPUTE_REVERSED` |

### 3.2 Optional Matching Hint Fields

To ensure accurate transaction resolution across diverse banking feeds, files may supply additional hint attributes:
- `tx_id` / `matched_tx_id`: Direct internal transaction identifier (enables Tier 1 direct matching).
- `card_masked`: Masked primary account number (e.g., `Visa •• 9999`).
- `user_id`: Customer identifier in the core banking system.
- `tx_timestamp_hint`: Estimated authorization timestamp (Unix epoch ms).
- `acquirer_reference_number` (`arn`): 23-digit network transaction reference.
- `retrieval_reference_number` (`rrn`): 12-digit ISO 8583 retrieval reference.

### 3.3 Batch Validation & Idempotency Rules

1. **Header Validation**: Files missing any required header are rejected before reading data rows.
2. **Cryptographic Checksum Deduplication**:
   - The SHA-256 hash of the incoming CSV file is calculated.
   - If the exact SHA-256 digest exists in `batch_ingestion_records`, ingestion terminates immediately with status `DUPLICATE_BATCH_SKIPPED`. Re-ingestion requires explicit administrative override (`force_reprocess=True`).
3. **Atomic Persistence**:
   - Ingestion executes within an atomic SQLite database transaction.
   - The master batch audit record is inserted into `batch_ingestion_records` **prior** to child events to satisfy SQLite foreign key constraints (`PRAGMA foreign_keys = ON`).

### 3.4 Deterministic Matching Hierarchy

Incoming dispute rows are matched against settled transactions using `DeterministicTransactionMatcher` (`src/ingestion/matching.py`):

1. **Tier 1: Exact Key Matching**:
   - **Direct `tx_id` Match**: Matches against `transactions.tx_id`.
   - **Network Reference Match**: Matches against unique payment network reference IDs (`arn`, `rrn`, `network_transaction_id`).
   - If found, matching status is set to `EXACT_MATCH`.
2. **Tier 2: Composite Fallback Matching**:
   - Used when exact identifiers are omitted in the scheme feed.
   - Requires exact agreement on `card_masked`, `currency`, and `amount` (within $\pm 0.005$ monetary units).
   - Constrained to authorization timestamps within $\pm 3$ calendar days ($\pm 259,200,000$ ms) of `event_timestamp`.
   - **Singular Candidate**: If exactly 1 transaction matches, status is `COMPOSITE_MATCH`.
   - **Multiple Candidates**: If $> 1$ transactions match, status is set to `AMBIGUOUS_MATCH` and quarantined.
   - **No Candidates**: If 0 transactions match, status is set to `UNMATCHED`.

---

## 4. Approved-Transaction Randomized Audit Sampling Policy

Transactions that do not trigger fraud rules or alerts are subject to selection bias if omitted from investigation. To measure unalerted fraud and train unbiased supervised models, SENTINEL AI enforces randomized two-sided audit sampling on approved traffic via `ApprovedTransactionAuditSampler` (`src/ingestion/audit_sampling.py`).

### 4.1 Stratified Bernoulli Sampling Design

At transaction settlement, an independent pseudo-random uniform draw $U \sim \text{Uniform}(0, 1)$ is evaluated against the stratum probability threshold:

| Stratum Name | Amount Condition | Configured Probability ($p$) | Sampling Rate | Inverse Probability Weight (IPW) |
|---|---|---|---|---|
| `LOW_VALUE_APPROVED` | $\text{Amount} < ₹500$ ($<\$500$) | $p = 0.010$ | 1.0% | $w_i = \frac{1}{0.01} = 100.0000$ |
| `HIGH_VALUE_APPROVED` | $\text{Amount} \ge ₹500$ ($\ge \$500$) | $p = 0.030$ | 3.0% | $w_i = \frac{1}{0.03} = 33.3333$ |

### 4.2 Recording and Telemetry

Every evaluated approved transaction is recorded in `audit_sampling_records`:
- `random_draw_value`: Exact numeric value of $U$.
- `configured_probability`: Target stratum probability ($0.01$ or $0.03$).
- `random_selection_outcome`: `1` if $U \le p$ (selected for audit), `0` otherwise.
- `inverse_probability_weight`: Sampling weight $w_i = 1/p$ required for unbiased horizontal Horvitz-Thompson estimation and sample-weighted ML loss functions.
- `audit_review_status`: Initialized to `PENDING` for selected transactions; set to `EXEMPT` for unselected transactions.

---

## 5. Human Reviewer Standard Operating Procedure (SOP)

Selected audit samples and quarantined ambiguous disputes are adjudicated by risk analysts using `ReviewerWorkflowEngine` (`src/ingestion/reviewer_workflow.py`).

### 5.1 Dual-Sided Audit Requirements

An analyst cannot mark an audit sample legitimate simply because no dispute was filed. The analyst must conduct an active two-sided verification:
1. **Issuer / Banking Verification**: Confirmation from the cardholder's issuing bank that the account remains in good standing and no unauthorized transaction claims exist.
2. **Customer Contact & Confirmation**: Direct confirmation from the cardholder (via authenticated in-app prompt, verified phone call, or secure SMS challenge).
3. **Fulfillment / Delivery Corroboration**: Proof of physical delivery matching the cardholder billing address, digital fulfillment IP matching customer profile, or verified biometric authentication.

### 5.2 Mandatory Evidence Validation Rule

Every reviewer adjudication **must** supply a specific, non-trivial documentary evidence reference. The system programmatically rejects generic, placeholder, or empty references:
- **Prohibited Placeholders**: `"none"`, `"n/a"`, `"na"`, `"nil"`, `"null"`, `"unknown"`, `"pending"`, `"test"`, or blank whitespace strings.
- **Valid Evidence References**: External case numbers, issuer verification codes, or sworn affidavit references (e.g., `ISSUER-VERIFY-2026-9912`, `AFFIDAVIT-AUTH-44102`, `DISPATCH-SIGNED-POD-8891`).

### 5.3 Reviewer Decision Outcomes

| Review Decision | Numeric Label | State Transition | Audit Event Created | ML Training Role |
|---|---|---|---|---|
| `CONFIRMED_FRAUD` | `1` | `CONFIRMED_FRAUD` | Yes (`two_sided_analyst_review`) | Supervised Positive (Fraud) |
| `CONFIRMED_LEGITIMATE` | `0` | `CONFIRMED_LEGITIMATE` | Yes (`two_sided_analyst_review`) | Supervised Negative (Legitimate) |
| `UNRESOLVED_INSUFFICIENT_EVIDENCE` | `NULL` | `UNRESOLVED_INSUFFICIENT_EVIDENCE` | No | Excluded from training set |

### 5.4 Ambiguous Dispute Resolution Procedure

When `DeterministicTransactionMatcher` identifies multiple candidates (`AMBIGUOUS_MATCH`):
1. The analyst invokes `ReviewerWorkflowEngine.get_ambiguous_disputes()` to inspect candidate transactions.
2. The analyst compares merchant billing descriptors, exact authorization seconds, gateway terminal IDs, and customer IP locations.
3. Once the true transaction is identified, the analyst calls `resolve_ambiguous_dispute(conn, event_id, chosen_tx_id, reviewer_id, rationale)`:
   - Sets `dispute_events.matching_status = 'MANUALLY_RESOLVED'`.
   - Records resolution metadata with the reviewer ID and audit rationale.
   - Automatically transitions the target transaction to `CONFIRMED_FRAUD` with full evidence lineage.

---

## 6. Representments & Dispute Reversals

In card-network dispute lifecycles, merchants may contest illegitimate fraud claims via representment. If the merchant proves legitimate authorization and wins the dispute:
1. The scheme issues a dispute reversal notice.
2. The analyst records the outcome using `ReviewerWorkflowEngine.record_dispute_reversal(conn, tx_id, reversal_reference, reviewer_id, rationale)`.
3. The system transitions the transaction label to `DISPUTE_REVERSED`:
   - `numeric_label = 0` (clean non-fraud).
   - `provenance_source = 'DISPUTE_REVERSAL'`.
   - Complete audit trail preserved in `label_lifecycle_history` showing the transition from `CONFIRMED_FRAUD` to `DISPUTE_REVERSED`.

---

## 7. Operational Health Monitoring & Reporting

Operational telemetry and admission gate compliance are verified using `VerifiedDataOperationsReporter` (`src/ingestion/operations_reporter.py`).

### 7.1 Running Operational Audits

To evaluate collection progress against the Phase 11 admission gates:

```bash
# In sentinel-ml workspace (.venv active)
python -c "
import sqlite3
from src.ingestion.operations_reporter import VerifiedDataOperationsReporter

conn = sqlite3.connect('file:../ai-fraud-detection-java/sentinel_fraud.db?mode=ro', uri=True)
reporter = VerifiedDataOperationsReporter()
print(reporter.generate_markdown_report(conn))
conn.close()
"
```

### 7.2 Core Operational Gates

Before any native ML model can be trained or advanced to shadow testing, the following milestones must be achieved:
1. **Verified Fraud Target**: $\ge 250$ independent, corroborated fraud events.
2. **Matured Legitimate Target**: $\ge 2,500$ clean transactions that have passed the full 90-day dispute horizon or verified via two-sided audit.
3. **Maturity Ratio**: Unmatured transactions must not exceed $90.0\%$ of total records.
4. **Independent Evidence Ratio**: $100\%$ of training labels must have independent forensic evidence (`evidence_event_id IS NOT NULL`).
