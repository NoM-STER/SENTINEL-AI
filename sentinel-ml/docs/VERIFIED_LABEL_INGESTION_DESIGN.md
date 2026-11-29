# SENTINEL AI ML — Verified Label Ingestion & Dataset Export Design Specification

**Document Version:** 1.0.0  
**Status:** Approved Architectural Specification (Design Phase Only)  
**Governing Standard:** [`docs/DATASET_ADMISSION_CHECKLIST.md`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/DATASET_ADMISSION_CHECKLIST.md)  
**Machine-Readable Specification:** [`configs/dataset_export_spec.yaml`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/configs/dataset_export_spec.yaml)  
**Native Feature Contract:** [`configs/native_feature_schema.yaml`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/configs/native_feature_schema.yaml)  

---

## 1. Executive Summary & Design Scope

> [!IMPORTANT]
> **Design & Documentation Scope Notice:**  
> This document specifies the architectural design for a future verified-label ingestion engine, transaction matching system, and versioned dataset exporter. **No Java source code, SQLite records, database schemas, or production models are modified in this phase.**  
> Implementation is deferred until formal stakeholder sign-off on this design specification.

### 1.1 Context & Core Dilemma
The existing SENTINEL AI Java Swing desktop application relies on heuristic rules (`AmountSpikeDetector`, `VelocityAnomalyDetector`, `GeoLocationAnomalyDetector`, `DeviceFingerprintDetector`) and an in-memory rule-weighting ensemble. Its underlying SQLite database (`sentinel_fraud.db`) contains 2,297 transactions, of which 95.4% are synthetic simulation outputs and 98.2% remain in `PENDING` review status. Only 20 transactions are marked `CONFIRMED_FRAUD` and 21 `APPROVED_OVERRIDE`.

Phase 7 confirmed that **no public dataset satisfies the Sentinel-Native 9-feature schema with authentic financial fraud labels**. Therefore, to train genuine supervised machine learning models (e.g. Sentinel-Native XGBoost), SENTINEL AI must collect its own verified ground-truth labels directly against its operational payment stream.

### 1.2 Core Architectural Principles
1. **Separation of Heuristic Verdicts from Ground Truth:** Automated rule decisions (`APPROVED`, `AUTO_BLOCKED`, `CHALLENGE_3DS`) and risk scores are **interim policy decisions**, never ground-truth labels.
2. **Absence of Dispute $\ne$ Legitimacy:** Unreviewed transactions or transactions without chargebacks cannot be presumed legitimate without passing a rigorous, rail-specific **observation maturation window**.
3. **Auditable Provenance:** Every label attached to a transaction must record its source, timestamp, ingest channel, corroborating evidence, and revision history.
4. **Data Minimization & PCI-DSS Compliance:** Research datasets must be completely decoupled from plaintext Primary Account Numbers (PANs), cardholder names, and raw PII.

---

## 2. Verified-Label Ingestion Workflow

To acquire genuine financial outcomes, SENTINEL AI must ingest post-settlement feedback from four distinct authorized channels:

```mermaid
flowchart TD
    subgraph INGESTION_SOURCES["1. Authorized Outcome Feeds"]
        S1["Network Fraud Advisories<br>(e.g. Visa TC40, Mastercard SAFE)"]
        S2["Core Banking Dispute Feeds<br>(Direct Customer Unauthorized Claims)"]
        S3["Two-Sided Forensic Review Queue<br>(Challenged Alerts + 1.0% Random Sample)"]
        S4["Merchant Dispute Overturns<br>(Representment Won / Proof of Delivery)"]
    end

    subgraph MATCHING_ENGINE["2. Deterministic Matching Engine"]
        M1["Primary Key Lookup<br>(ARN / Network TX ID / RRN)"]
        M2{"Exact Key<br>Matched?"}
        M3["Composite Match Fallback<br>(Masked Card + Cent-Exact Amount + Timestamp +/-300s)"]
        M4{"Unique Composite<br>Candidate?"}
        M5["Ambiguous Match Queue<br>(Manual Analyst Disambiguation)"]
        M6["Unmatched Repository<br>(Orphan Dispute Record Logged)"]
    end

    subgraph REPOSITORY["3. Ground-Truth State Machine & Ledger"]
        R1["Transaction State Ledger<br>(UNMATURED / MATURING / CONFIRMED)"]
        R2["Dispute Settlement History<br>(Reason Codes, Reversals, Audit Trail)"]
    end

    subgraph EXPORT_ENGINE["4. Versioned Dataset Exporter"]
        E1["Pre-Export Leakage Validator<br>(No Lookahead, No Post-Outcome Fields)"]
        E2["PCI-DSS / PII Redaction Engine<br>(Token Hashing, Data Minimization)"]
        E3["Immutable Parquet Snapshots<br>(Chronological Train / Val / Test Splits)"]
    end

    S1 --> M1
    S2 --> M1
    S3 --> M1
    S4 --> M1

    M1 --> M2
    M2 -- Yes --> R1
    M2 -- No --> M3
    M3 --> M4
    M4 -- Yes --> R1
    M4 -- Ambiguous (>1) --> M5
    M4 -- None (0) --> M6

    M5 --> R1
    R1 --> R2
    R2 --> E1
    E1 --> E2
    E2 --> E3
```

### 2.1 Ingestion Channel Specifications
1. **Network Fraud Advisories (Illustrative Industry Feeds: Visa TC40 & Mastercard SAFE):**
   - *Nature:* Formal reports filed by issuing banks notifying payment networks of confirmed fraudulent card transactions.
   - *Access Prerequisites:* Requires acquiring bank or licensed payment gateway membership, bilateral Non-Disclosure Agreements, batch SFTP or API credentials, and PGP public key exchange.
   - *Payload Attributes:* Card PAN / Token, Acquirer Reference Number (ARN), Transaction Date/Time, Transaction Amount, Merchant Category Code (MCC), Fraud Type Code (e.g. Visa 10.4 *Card-Absent Environment*, Mastercard 4837 *No Cardholder Authorization*).
2. **Core Banking Dispute Subsystems:**
   - *Nature:* Internal cardholder claims initiated via online banking or customer service dispute desks.
   - *Payload Attributes:* Internal transaction reference, dispute intake timestamp, provisional credit status, formal affidavit indicator.
3. **Dual-Sided Forensic Analyst Review:**
   - *Nature:* Multi-analyst corroborated investigation covering both flagged high-risk alerts and an **independent random sample of approved transactions**.
4. **Merchant Representment Overturns:**
   - *Nature:* Post-dispute reversals where merchants furnish signed delivery slips or IP device evidence proving authentic cardholder participation.

---

## 3. Transaction-Matching Specification

Dispute files arrive asynchronously (typically 14 to 60 days after transaction settlement). The matching engine must bind external dispute events to internal transaction records with mathematical determinism.

```text
+------------------------------------------------------------------------------------------------+
| TRANSACTION MATCHING HIERARCHY                                                                 |
+--------------------------+------------------------------------+--------------------------------+
| Tier                     | Matching Keys                      | Decision Rule                  |
+--------------------------+------------------------------------+--------------------------------+
| Tier 1: Deterministic    | - Acquirer Reference Number (ARN)  | EXACT MATCH: Binds immediately |
|                         | - Network Transaction ID (Global)  | to target transaction ID.      |
|                         | - Retrieval Ref Number (RRN)       |                                |
+--------------------------+------------------------------------+--------------------------------+
| Tier 2: Composite        | - Masked Card Hash (BIN + Last 4)  | COMPOSITE MATCH: Validated if  |
| Fallback                 | - Exact Monetary Amount (Cents)    | exactly 1 record matches       |
|                         | - 3-Letter ISO Currency            | within +/- 300s window.        |
|                         | - Monotonic Timestamp (+/- 300s)   |                                |
+--------------------------+------------------------------------+--------------------------------+
| Tier 3: Ambiguous        | Multiple transactions match the    | AMBIGUOUS MATCH: Disqualified  |
|                         | Tier 2 composite window            | from automated labeling; routed|
|                         | (e.g. rapid recurring identical $) | to manual analyst resolution.  |
+--------------------------+------------------------------------+--------------------------------+
| Tier 4: Unmatched        | Zero matching records located in   | UNMATCHED ORPHAN: Preserved in |
|                         | the database                       | orphan log; never auto-labeled.|
+--------------------------+------------------------------------+--------------------------------+
```

### 3.1 Strict Invariant Rules for Matching
- **Inviolable Rule — No Silent Clean Defaults:** An unmatched record in the database must **never be assumed legitimate**. If a dispute cannot be matched, it remains quarantined in the orphan queue.
- **Clock Skew Allowance:** For composite matching, timestamp comparisons allow a strict window of $\pm 300$ seconds ($\pm 5$ minutes) to account for payment processor clock synchronization discrepancies.
- **Handling Conflicting Outcomes:** If an analyst marks a transaction `APPROVED_OVERRIDE` but a formal TC40 fraud chargeback arrives 30 days later, the **financial outcome supersedes the human opinion**:
  - The status transitions to `CONFIRMED_FRAUD`.
  - An immutable entry is appended to `audit_logs` recording the conflict and override reason.
- **Handling Dispute Reversals:** If a merchant wins representment, the status transitions to `DISPUTE_REVERSED`. Reversals are tracked explicitly and excluded from pure fraud training sets.

---

## 4. Label Semantics & Comprehensive State Machine

A transaction's ground-truth state is not a static binary flag, but a **lifecycle state machine**:

```mermaid
stateDiagram-v2
    [*] --> UNMATURED: Transaction Ingested (Age < 30d)
    UNMATURED --> MATURING: Age >= 30d (Liability Window Open)
    
    MATURING --> CONFIRMED_LEGITIMATE: Matured Clean (Age >= Maturation Horizon)
    MATURING --> DISPUTED_PENDING: Dispute Claim / Chargeback Received
    
    UNMATURED --> DISPUTED_PENDING: Early Dispute Claim Received
    UNMATURED --> CONFIRMED_FRAUD: Early Confirmed Fraud / Stolen Report
    
    DISPUTED_PENDING --> CONFIRMED_FRAUD: Dispute Upheld / Chargeback Finalized
    DISPUTED_PENDING --> DISPUTE_REVERSED: Merchant Won Representment
    DISPUTED_PENDING --> UNRESOLVED_INSUFFICIENT_EVIDENCE: Discontinued / No Liability Proof
    
    UNMATURED --> CONFIRMED_LEGITIMATE: Verified by 2-Sided Forensic Audit
    MATURING --> CONFIRMED_LEGITIMATE: Verified by 2-Sided Forensic Audit
```

### 4.1 State Definitions & Training Eligibility

| State Identifier | Numeric ML Label ($Y$) | Eligible for Supervised Training? | Semantic Definition & Criteria |
|---|:---:|:---:|---|
| **`UNMATURED`** | `NULL` | **NO (Quarantined)** | Transaction age $< 30$ days. Too recent for dispute claims to be processed. |
| **`MATURING`** | `NULL` | **NO (Quarantined)** | Transaction age between 30 days and the payment rail maturation horizon (e.g. 90 days). Liability window remains open. |
| **`CONFIRMED_LEGITIMATE`** | `0` | **YES (Negative Class)** | Transaction reached full maturation horizon with zero dispute filed, OR authenticated cardholder verified the charge during dual-sided audit. |
| **`DISPUTED_PENDING`** | `NULL` | **NO (Quarantined)** | Formal dispute claim received; investigation and representment cycles actively underway. |
| **`CONFIRMED_FRAUD`** | `1` | **YES (Positive Class)** | Formal fraud chargeback settled (Visa TC40 / Mastercard SAFE / Core Bank claim) OR confirmed fraudulent during multi-analyst forensic audit. |
| **`UNRESOLVED_INSUFFICIENT_EVIDENCE`**| `NULL` | **NO (Quarantined)** | Heuristically blocked transactions that never settled, abandoned checkouts, or claims abandoned without evidence. |
| **`DISPUTE_REVERSED`** | `0` (or `NULL`) | **CONDITIONAL** | Chargeback overturned via documentary evidence. Excluded from pure fraud training or included with documented sample weights. |

---

## 5. Selection Bias & Dual-Sided Sampling Policy

### 5.1 The Selective Review Trap
In the existing SENTINEL Java codebase (`TransactionDAO.java`), the investigation review queue operates with an intrinsic selection bias:
```java
// TransactionDAO.java lines 94-97:
String sql = "SELECT * FROM transactions " +
             "WHERE verdict IN ('CHALLENGE_3DS', 'AUTO_BLOCKED') AND analyst_status = 'PENDING' ...";
```
Only transactions flagged by the heuristic engine enter human review. Transactions marked `APPROVED` are **never audited**.

If an ML model trains only on reviewed cases, the training distribution is severely truncated:
1. It learns exclusively from transactions that triggered heuristic alarms.
2. It receives **zero feedback on false negatives** (fraudulent transactions that bypassed heuristic rules).
3. The resulting model merely replicates the rule engine's blind spots.

### 5.2 Mandatory Dual-Sided Sampling Architecture
To eliminate selection bias, SENTINEL must establish an **Independent Random Audit Stream**:

```text
[Incoming Stream of Approved Transactions: Y_pred = APPROVED]
                           |
                           v
              [Stratified Bernoulli Sampling]
             /                               \
            /                                 \
  p = 0.01 (99% Unsampled)           p = 0.01 (1% Sampled)
           |                                   |
           v                                   v
  [Standard Payment Flow]             [RANDOM AUDIT QUEUE]
           |                                   |
           v                                   v
  Matures via Observation Horizon     Full Two-Sided Analyst Investigation
  (Clean after 90 Days)               (Out-of-band customer contact)
```

### 5.3 Sampling Strategy & Stratification
- **Base Sampling Rate:** Exactly **1.0%** of all transactions approved by the automated engine are randomly routed to the `RANDOM_AUDIT_QUEUE`.
- **High-Value Stratification:** Transactions exceeding \$500 are sampled at an elevated rate (**3.0%**) to ensure adequate coverage of high-exposure monetary volumes.
- **Sampling Probability Function:**
  $$P(\text{sample}_i \mid \text{APPROVED}, \text{amount}_i) = \begin{cases} 
  0.030 & \text{if } \text{amount}_i \ge \$500.00 \\ 
  0.010 & \text{if } \text{amount}_i < \$500.00 
  \end{cases}$$

### 5.4 Inverse Probability Weighting (IPW) for Model Training
When training supervised models on a mixture of alert-driven reviews and sampled approved reviews, each instance must be assigned an **Inverse Probability Weight** to restore population balance:
$$w_i = \frac{1}{P(\text{selected for review}_i)}$$
- Flagged alerts (`CHALLENGE_3DS`, `AUTO_BLOCKED`): $P(\text{selected}) = 1.0 \implies w_i = 1.0$.
- Sampled low-value approved transactions: $P(\text{selected}) = 0.01 \implies w_i = 100.0$.
- Sampled high-value approved transactions: $P(\text{selected}) = 0.03 \implies w_i = 33.33$.

This mathematical weighting guarantees that the supervised model evaluates true population fraud prevalence rather than the biased distribution of the alert queue.

---

## 6. Label Maturation Horizons

A single universal observation window (e.g. 90 days) is an initial hypothesis, not a physical law. In real banking operations, settlement and dispute liability horizons vary dramatically by payment rail:

```text
+---------------------------------------------------------------------------------------------------+
| PAYMENT RAIL MATURATION PROFILES                                                                  |
+--------------------------+-----------------------+-----------------------+------------------------+
| Payment Rail             | Legal / Scheme Window | Feed Reporting Delay  | Minimum Maturation Age |
+--------------------------+-----------------------+-----------------------+------------------------+
| Credit Card E-Commerce   | 120 days from date of | TC40 reports lag by   | **90 to 120 Days**     |
| (Card-Not-Present)       | transaction statement | 14 to 45 days         | (Default: 90 Days)     |
+--------------------------+-----------------------+-----------------------+------------------------+
| Point-of-Sale Chip/PIN   | 60 days (strict EMV   | Issuer reports lag by | **45 Days**            |
| (Card-Present)           | liability shift)      | 7 to 21 days          |                        |
+--------------------------+-----------------------+-----------------------+------------------------+
| Consumer ACH Debit       | 60 days from bank     | NACHA return network  | **60 Days**            |
| (Regulation E)           | statement date        | lags by 3 to 10 days  |                        |
+--------------------------+-----------------------+-----------------------+------------------------+
| Corporate ACH Debit      | 2 business days from  | NACHA return code     | **5 Days**             |
| (Commercial Rules)       | settlement date       | within 48 hours       |                        |
+--------------------------+-----------------------+-----------------------+------------------------+
| Domestic Wire Transfer   | Immediate settlement; | Recall request within | **3 Days**             |
| (Fedwire / CHIPS)        | irrevocable           | 24 to 72 hours        |                        |
+--------------------------+-----------------------+-----------------------+------------------------+
| International Wire       | Immediate settlement  | SWIFT gpi recall      | **7 Days**             |
| (SWIFT)                  |                       | within 5 banking days |                        |
+--------------------------+-----------------------+-----------------------+------------------------+
```

### 6.1 Maturation Enforcement Policy
1. **Dynamic Rail Evaluation:** The maturation engine evaluates transaction age against the specific rail maturity horizon ($T_{\text{mature}}(\text{rail})$).
2. **Conservative Quarantine:** Any transaction where $\text{Age} < T_{\text{mature}}(\text{rail})$ is assigned state `MATURING` ($Y = \text{NULL}$) and **strictly barred from entering the negative class ($Y=0$)**.
3. **Early Fraud Ingestion:** A transaction can transition to `CONFIRMED_FRAUD` ($Y=1$) at **any time** if an authoritative chargeback is received, even if the transaction is only 3 days old. Maturation horizons protect against premature negative labeling, not positive labeling.

---

## 7. Versioned Dataset Export Specification

Research datasets exported for offline machine learning experimentation must be immutable, tamper-evident, and strictly versioned.

### 7.1 Export Storage Format & Versioning Policy
- **Storage Format:** Apache Parquet with Snappy compression (columnar, type-enforced, compressed).
- **Versioning Convention:** Semantic versioning `vMAJOR.MINOR.PATCH`:
  - `MAJOR`: Schema changes (e.g. addition or deprecation of a native feature).
  - `MINOR`: New chronological cohort or re-calibrated maturation window.
  - `PATCH`: Data corrections, dispute reversal adjustments, or deduplication fixes.
- **Directory Hierarchy:**
  ```text
  sentinel-ml/
  └── data/
      └── exports/
          └── v1.0.0/
              ├── dataset_manifest.json          # Integrity metadata & checksums
              ├── train_partition.parquet        # 70% Chronological fit fold
              ├── validation_partition.parquet   # 15% Chronological tuning fold
              └── test_partition.parquet         # 15% Chronological held-out fold
  ```

### 7.2 Research Schema & PCI-DSS Data Minimization
To comply with PCI-DSS and privacy regulations, all raw cardholder PII is stripped prior to export:

```text
+-----------------------------------------------------------------------------------------+
| EXPORT SCHEMA SPECIFICATION                                                             |
+-------------------------+-----------+----------------------+----------------------------+
| Column Name             | Data Type | Redaction / Privacy  | Description                |
+-------------------------+-----------+----------------------+----------------------------+
| tx_id                   | string    | Pseudonymized SHA256 | Stable reference key       |
| tx_timestamp_ms         | int64     | Plaintext Millis     | Unix epoch timestamp       |
| label_state             | string    | Plaintext Enum       | CONFIRMED_FRAUD / LEGIT    |
| label_provenance_source | string    | Plaintext Enum       | visa_tc40, audit_sample... |
| label_maturation_days   | int32     | Integer Days         | Age at time of export      |
| sample_weight           | float32   | Float Weight         | IPW sampling weight        |
| target_label            | int32     | Binary {0, 1}        | Final supervised target Y  |
| amount                  | float32   | Direct Float         | Native Feature 0           |
| amount_zscore           | float32   | Bounded Float        | Native Feature 1           |
| tx_velocity_60s         | float32   | Discrete Float       | Native Feature 2           |
| is_vpn_tor              | float32   | Binary Float {0, 1}  | Native Feature 3           |
| device_trust_match      | float32   | Ternary {-1, 0, 1}   | Native Feature 4           |
| impossible_travel_flag  | float32   | Binary Float {0, 1}  | Native Feature 5           |
| card_network_code       | float32   | Discrete {0,1,2,3,4} | Native Feature 6           |
| utc_hour_of_day         | float32   | Discrete [0, 23]     | Native Feature 7           |
| utc_day_of_week         | float32   | Discrete [1, 7]      | Native Feature 8           |
+-------------------------+-----------+----------------------+----------------------------+
```

---

## 8. Pre-Export Leakage & Data Quality Validation Suite

Before any exported Parquet snapshot can be committed, the automated export engine must execute a battery of pre-flight quality checks:

```text
+-----------------------------------------------------------------------------------------------+
| AUTOMATED PRE-EXPORT QUALITY GATES                                                            |
+--------------------------+----------------------------------+---------------------------------+
| Quality Gate             | Verification Check               | Failure Consequence             |
+--------------------------+----------------------------------+---------------------------------+
| 1. Future Lookahead      | Recompute running mean & std dev | IMMEDIATE EXPORT ABORT:         |
|    Leakage Check         | for sample rows. Assert zero     | Quarantines dataset; alerts     |
|                          | events >= T_tx were used.        | pipeline engineers.             |
+--------------------------+----------------------------------+---------------------------------+
| 2. Post-Outcome Feature  | Verify feature matrix contains   | IMMEDIATE EXPORT ABORT:         |
|    Exclusion             | zero columns matching verdict,   | Strips forbidden columns from   |
|                          | risk_score, chargeback_reason... | feature pipeline.               |
+--------------------------+----------------------------------+---------------------------------+
| 3. Primary Key Uniqueness| Assert count(distinct tx_id)     | ABORT: Triggers deduplication   |
|                          | == total_rows.                   | reconciliation.                 |
+--------------------------+----------------------------------+---------------------------------+
| 4. Temporal Monotonicity | Assert partition timestamps      | ABORT: Enforces sorting by      |
|                          | are strictly non-decreasing.     | tx_timestamp_ms.                |
+--------------------------+----------------------------------+---------------------------------+
| 5. Conflicting Label     | Assert zero duplicate tx_id with | ABORT: Routes conflicts to      |
|    Integrity             | conflicting target_label values. | dispute reconciliation ledger.  |
+--------------------------+----------------------------------+---------------------------------+
| 6. Schema Invariant      | Validate all 9 features against  | ABORT: Highlights row indices   |
|    Compliance            | configs/native_feature_schema    | with out-of-bound values.       |
+--------------------------+----------------------------------+---------------------------------+
| 7. Minimum Class Support | Assert total positive frauds     | ABORT: Blocks training until    |
|                          | >= 1,000 (>=300 in val & test).  | sufficient volume matures.      |
+--------------------------+----------------------------------+---------------------------------+
```

---

## 9. Dataset Admission Gates for ML Experiments

To maintain architectural rigor, all datasets evaluated within `sentinel-ml` are classified into three distinct operational tiers:

```text
                                  +-----------------------------+
                                  | DATASET ADMISSION TIERS     |
                                  +-----------------------------+
                                     /           |           \
                                    /            |            \
                                   v             v             v
                     [TIER 1: NATIVE PROD] [TIER 2: BENCHMARK] [TIER 3: SIMULATION]
                     Admitted for Java     Quarantined Research  Engineering Sandbox
                     Model Training        (e.g. IEEE-CIS)       (e.g. Sparkov)
```

### Tier 1: Admitted for Native Production Training
- **Criteria:** Real payment stream, verified external dispute ground truth, 100% native 9-feature schema conformance, full observation maturation window passed, zero leakage.
- **Permitted Operations:** Native XGBoost training, hyperparameter optimization, ONNX export, and deployment to SENTINEL AI Java runtime.

### Tier 2: Quarantined Supervised Research Benchmarks
- **Criteria:** Real external datasets with documented chargebacks but disparate schemas (e.g. **IEEE-CIS / Vesta**).
- **Permitted Operations:** Algorithm capability benchmarking, loss function research, class imbalance testing.
- **Strict Boundary:** **Permanently barred from production deployment in Java** due to schema incompatibility.

### Tier 3: Conditional Simulation Sandboxes
- **Criteria:** High-fidelity synthetic transaction generators (e.g. **Sparkov**).
- **Permitted Operations:** End-to-end software integration testing, streaming queue latency benchmarking, UI visualization verification.
- **Strict Boundary:** **Permanently barred from claiming fraud detection efficacy**; reports must explicitly cite synthetic limitations.

---

## 10. Phased Implementation Roadmap & Acceptance Criteria

```text
[Phase 8: Design & Architecture]  <--- CURRENT PHASE (COMPLETE)
           |
           v  (Requires Formal Stakeholder Approval)
[Phase 9: Database Schema Extension & Dispute Ingestion Service]
           |
           v
[Phase 10: Dual-Sided Sampling Controller & Ingestion Bridge Wiring]
           |
           v
[Phase 11: Export Engine & Verification Test Suite]
           |
           v
[Phase 12: Supervised Model Training on Admitted Native Data]
```

### Phase 9 Scope & Dependencies (Next Phase)
1. **Database Schema Enhancements (Java/SQLite):**
   - Add `dispute_events` table (recording dispute ID, transaction ID, source, reason code, intake timestamp, settlement timestamp, status).
   - Add `audit_sample_flags` column to `transactions` table (identifying transactions selected for random audit).
2. **Dispute Ingestion Service (`DisputeIngestionService.java`):**
   - Implement batch file parser for mock/partner settlement feeds.
   - Implement deterministic primary and composite matching engine.
3. **Investigation Dashboard Updates:**
   - Add `Ambiguous Disputes` tab and `Random Audit Review` tab to Java Swing UI.

### Acceptance Criteria Required Before Implementation Begins:
- [x] Complete verified-label ingestion workflow specified.
- [x] Transaction matching and ambiguity resolution rules formally defined.
- [x] Lifecycle state machine and label semantics defined.
- [x] Dual-sided sampling and IPW weighting policy formulated.
- [x] Rail-specific maturation horizons documented.
- [x] Versioned Parquet export schema and PII redaction policy approved.
- [ ] **Stakeholder Sign-Off:** Explicit user confirmation to begin Phase 9 implementation.
