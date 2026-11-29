# SENTINEL AI ML — Phase 11: Native Data Readiness & Ingestion Validation Report

**Version:** 1.0.0  
**Date:** October 18, 2026  
**Status:** Completed & Validated  
**Module:** `sentinel-ml`  
**Governing Standard:** Controlled ML Experimentation Standard & Phase 8 Ingestion Architecture  

---

## 1. Executive Summary & Objective

Phase 11 conducts a comprehensive, validation-first audit of SENTINEL AI's Phase 9 verified label ingestion pipeline and Phase 10 readiness findings. The primary objective is to rigorously determine whether SENTINEL possesses sufficient trustworthy, mature, native-feature data to support supervised machine learning.

### Definitive Conclusion
**NATIVE SUPERVISED TRAINING REMAINS BLOCKED.**  
**Status Categories:** `BLOCKED_NO_VERIFIED_LABELS` & `BLOCKED_INSUFFICIENT_SAMPLE_SIZE`

> [!IMPORTANT]
> **Strict Operational Guard**: In accordance with the Phase 11 mandate:
> - **Zero models were trained, tuned, or promoted.**
> - **Java source code, Swing UI, heuristic thresholds, and decision logic were not altered.**
> - **The live database was accessed strictly in read-only mode with zero data mutation.**
> - **Synthetic records were evaluated strictly on temporary disposable databases.**

---

## 2. Live Database Label Provenance Audit

A read-only audit of [`sentinel_fraud.db`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/ai-fraud-detection-java/sentinel_fraud.db) was executed against the Schema V1 tables.

### A. Label State & Provenance Distribution
| Label State | Numeric Target ($y$) | Provenance Source | External Evidence Event | Is Audit Sample | Count | Eligibility Classification |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `CONFIRMED_FRAUD` | `1` | `LEGACY_APP_TELEMETRY` | `NULL` (0/20) | 0 | 20 | **QUARANTINED (Ineligible)** |
| `CONFIRMED_LEGITIMATE` | `0` | `LEGACY_APP_TELEMETRY` | `NULL` (0/21) | 0 | 21 | **QUARANTINED (Ineligible)** |
| `UNMATURED` | `NULL` | `LEGACY_APP_TELEMETRY` | `NULL` | 0 | 2,284 | **INELIGIBLE (Maturing)** |
| `DISPUTED_PENDING` | `NULL` | — | — | 0 | 0 | — |
| `UNRESOLVED` | `NULL` | — | — | 0 | 0 | — |
| `DISPUTE_REVERSED` | `0` | — | — | 0 | 0 | — |
| **Total** | — | — | — | — | **2,328** | **0 Eligible Labels** |

### B. Ingestion Table Verification
- `dispute_events` record count: **0**
- `batch_ingestion_records` count: **0**
- `audit_sampling_records` count: **0**
- `label_lifecycle_history` count: **0**

### C. Heuristic Selection Bias Reality
Cross-tabulating `transactions.analyst_status` and `transactions.verdict` reveals the true origin of all conclusive labels:
- **`CONFIRMED_FRAUD` (20 rows)**:
  - 17 were originally flagged as `AUTO_BLOCKED` by Java heuristics.
  - 1 was originally flagged as `CHALLENGE_3DS`.
  - Only 2 were originally `APPROVED`.
  - **90.0% of fraud labels originated from rule alerts.**
- **`CONFIRMED_LEGITIMATE` (21 rows)**:
  - 17 were originally flagged as `AUTO_BLOCKED` and manually overridden by an analyst in the UI (`APPROVED_OVERRIDE`).
  - 1 was originally flagged as `CHALLENGE_3DS`.
  - 3 were originally `APPROVED`.
- **`PENDING` (2,284 unadjudicated rows)**:
  - 1,138 are `APPROVED` (unalerted approved traffic).
  - 893 are `AUTO_BLOCKED`.
  - 253 are `CHALLENGE_3DS`.

> [!CAUTION]
> **Ground-Truth Integrity Findings**:
> 1. **Zero External Financial Evidence**: Not a single transaction in `sentinel_fraud.db` has an Acquirer Reference Number (ARN), Network Transaction ID, or core banking chargeback event attached (`evidence_event_id IS NULL`).
> 2. **Analyst Selection Bias**: All 41 conclusive labels reflect subjective analyst button clicks inside the Java Swing UI in response to heuristic alerts. Unalerted approved traffic has never been audited or verified.
> 3. **Never Treat State Names as Truth**: A label marked `CONFIRMED_FRAUD` cannot be accepted as ground truth without documentary payment network dispute evidence. A transaction marked `APPROVED_OVERRIDE` is merely an analyst discretion override, not verified cardholder legitimacy.

---

## 3. End-to-End Ingestion Pipeline Validation

Using temporary, disposable SQLite databases and synthetic fixtures, the complete ingestion pipeline was validated across 8 test dimensions:

```mermaid
flowchart LR
    A["External CSV Dispute Feed"] --> B["CSVIngestionEngine<br/>SHA-256 Deduplication"]
    B --> C{"DeterministicMatcher<br/>4-Tier Matching"}
    C -- "Tier 1: ARN / Net TX / RRN" --> D["EXACT_MATCH"]
    C -- "Tier 2: Card + Cent + Time +/-300s" --> E["COMPOSITE_MATCH"]
    C -- "Tier 3: Multiple Candidates" --> F["AMBIGUOUS_MATCH<br/>Quarantined JSON List"]
    C -- "Tier 4: No Candidates" --> G["UNMATCHED<br/>Quarantined Orphan"]
    
    D --> H["LabelLifecycleEngine<br/>Immutable Audit History"]
    E --> H
    
    H --> I["AuditSamplingController<br/>1% / 3% / 100% Stratification"]
    I --> J["VersionedDatasetExporter<br/>Zero-Lookahead Feature Snapshots"]
    J --> K["Snappy Parquet Partitions<br/>Cryptographic SHA-256 Manifest"]
```

### Validation Test Results
1. **Batch Ingestion & Idempotency**: Ingesting a CSV twice produces `status: DUPLICATE_BATCH_SKIPPED` on the second run via file SHA-256 tracking. Zero duplicate dispute records are inserted.
2. **Deterministic Matching (Tiers 1 & 2)**: Exact key matches (ARN, Network TX ID, RRN, `tx_id`) and composite matches (card masked + cent-exact amount + currency + monotonic timestamp $\pm 300\text{ s}$) resolve with 100% precision.
3. **Ambiguous & Orphan Quarantine (Tiers 3 & 4)**: Competing candidates in the same time window are quarantined to `AMBIGUOUS_MATCH` with candidate ID lists. Unmatched events remain `UNMATCHED` without assuming legitimacy.
4. **Conflicting Outcomes & Dispute Reversals**: A transaction receiving an initial `CONFIRMED_FRAUD` chargeback followed by a merchant representment win transitions cleanly to `DISPUTE_REVERSED` ($y=0$) and appends an immutable audit log to `label_lifecycle_history`.
5. **Observation Maturation**: Clean transactions in `UNMATURED` transition to `MATURING` after 30 days and to `CONFIRMED_LEGITIMATE` ($y=0$) after 90 days without dispute.
6. **Failure Recovery & Atomicity**: Batches with row-level validation errors reject malformed records to quarantine without leaving partial or inconsistent database state.

---

## 4. Point-in-Time Feature Correctness & Leakage Audit

The nine Sentinel-Native features (`NATIVE_FEATURE_NAMES`) were audited for temporal causality, cold-start stability, and post-outcome separation:

| Feature Name | Calculation Source | Temporal Causality Guard | Cold-Start & Missing Value Treatment |
| :--- | :--- | :--- | :--- |
| `amount` | Transaction monetary value | Point-in-time invariant | Must be strictly positive ($> 0.0$) |
| `amount_zscore` | $(A - \mu) / \max(10.0, \sigma)$ | Uses running $\mu, \sigma$ from transactions strictly prior to $T_{\text{current}}$ | Defaults to `0.0` when $N_{\text{prior}} \le 0$; clamped to $[-5.0, 50.0]$ |
| `tx_velocity_60s` | Events in $[T_{\text{current}} - 60\text{s}, T_{\text{current}}]$ | Strictly excludes future timestamps ($T > T_{\text{current}}$) | Defaults to `1.0` (current transaction) |
| `is_vpn_tor` | Network anonymity telemetry | Evaluated at transaction ingress | Boolean mapped to `{0.0, 1.0}` |
| `device_trust_match` | Fingerprint comparison against trusted | Profile state as of $T_{\text{current}}$ | `1` (Match), `0` (Mismatch), `-1` (Unassigned/Unseasoned) |
| `impossible_travel_flag` | Speed check between successive logins | Strictly requires $T_{\text{last\_seen}} < T_{\text{current}}$ and $\Delta T > 0$ | Evaluates to `0` if prior location/timestamp missing |
| `card_network_code` | Prefix mapping (`visa`=1, `mc`=2, `amex`=3, `disc`=4) | Inherent card credential | Defaults to `0` (Unknown/Other) |
| `utc_hour_of_day` | $\lfloor T_{\text{current}} / 3600\text{s}\rfloor \pmod{24}$ | Deterministic epoch timestamp conversion | Invariant in $[0, 23]$ |
| `utc_day_of_week` | ISO-8601 day-of-week in UTC | Deterministic epoch timestamp conversion | Invariant in $[1, 7]$ |

### Leakage Verification Checklist
- [x] **Zero Target Leakage**: `isFraud` and `target_label` never enter the feature extractor.
- [x] **Zero Post-Outcome Leakage**: `verdict`, `risk_score`, `dominant_threat`, `analyst_status`, and investigation notes cannot enter the feature matrix.
- [x] **Strict Temporal Causality**: Feature state updates occur sequentially. Future transactions never alter historical feature snapshots.

---

## 5. Approved-Traffic Sampling Validation

The dual-sided stratified Bernoulli audit sampler was validated against policy rules:

### Sampling Strata & Inverse Probability Weights
| Stratum | Trigger Condition | Configured Probability ($P$) | Inverse Probability Weight ($w_i = 1/P$) | Validation Status |
| :--- | :--- | :---: | :---: | :---: |
| `LOW_VALUE_APPROVED` | Approved, Amount $< \$500$ | 0.010 (1.0%) | 100.0 | **VALIDATED** |
| `HIGH_VALUE_APPROVED` | Approved, Amount $\ge \$500$ | 0.030 (3.0%) | 33.3333 | **VALIDATED** |
| `CHALLENGED_ALERT` | `verdict = 'CHALLENGE_3DS'` | 1.000 (100.0%) | 1.0 | **VALIDATED** |
| `BLOCKED_ALERT` | `verdict = 'AUTO_BLOCKED'` | 1.000 (100.0%) | 1.0 | **VALIDATED** |

### Sampling Properties Verified
- **Seed Determinism**: Fixed random seeds yield bitwise identical sampling draws across test runs.
- **Idempotency**: Re-evaluating an already sampled transaction retrieves the existing selection record without re-drawing.
- **Inclusion Probability Tracking**: Each sampled transaction records its exact $P$ and $w_i$ in `audit_sampling_records`.
- **Selection Bias Limitation**: While IPW corrects for known stratification ratios during evaluation, it **cannot** eliminate survival selection bias if approved traffic is never audited in practice.

---

## 6. Native Dataset Admission Gates Evaluation

The formal admission gates module ([`src/ingestion/admission_gates.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/admission_gates.py)) was executed against the live database:

```
{
  "decision": "BLOCKED_NO_VERIFIED_LABELS",
  "categories": [
    "BLOCKED_NO_VERIFIED_LABELS",
    "BLOCKED_INSUFFICIENT_SAMPLE_SIZE"
  ],
  "is_eligible": false
}
```

### Detailed Gate Audit Matrix
| Gate ID | Criterion | Planning Target | Live Database Status | Gate Verdict |
| :---: | :--- | :---: | :---: | :---: |
| **G1** | Independent External Verification | $\ge 1$ external dispute feed | 0 external dispute events | **FAIL** |
| **G2** | Minimum Verified Fraud Cases | $\ge 250$ verified frauds | 0 verified frauds (20 uncorroborated) | **FAIL** |
| **G3** | Minimum Matured Legitimate Cases | $\ge 2,500$ matured legit | 0 verified legit (21 uncorroborated) | **FAIL** |
| **G4** | Unmatured Ratio Safety Ceiling | $\le 90.0\%$ unmatured | 98.11% unmatured (2,284 / 2,328) | **FAIL** |
| **G5** | Approved Traffic Audit Sampling | Active review records | 0 audit reviews | **FAIL** |
| **G6** | Leakage & Feature Contract Integrity | 0 leakage defects | 0 defects, 9 features compliant | **PASS** |

---

## 7. Automated Test Suite & Health Verification

All **76 unit and integration tests** across the repository passed cleanly:
```bash
python -m unittest discover -s tests -v
----------------------------------------------------------------------
Ran 76 tests in 1.951s

OK
```

### Coverage Breakdown
- [`tests/test_phase11_native_readiness.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/tests/test_phase11_native_readiness.py) (8 new tests): End-to-end ingestion, strict evidence filtering, unmatured exclusion, conflicting dispute resolution, deduplication, point-in-time causality, sampling policy, and admission gates.
- `tests/test_model_comparison_and_readiness.py` (6 tests): Split integrity, leakage guards, alert budget metrics, latency benchmarking.
- `tests/test_csv_ingestion_and_pipeline.py` (17 tests): Ingestion engine, matching tiers, maturation, audit sampling, Parquet exporter.
- `tests/test_anomaly_baselines.py` (7 tests): Robust statistical distance and Isolation Forest baselines.
- `tests/test_dataset_admission.py` (6 tests): Public dataset admission checklist.
- `tests/test_ingestion_design.py` (6 tests): Ingestion schema and sampling design specification.
- `tests/test_native_features_and_protocol.py` (12 tests): 9-feature schema invariants, causality, and cold-start.
- `tests/test_model_training_and_metrics.py` (6 tests): XGBoost baseline training, GPU detection, metrics.
- `tests/test_preprocessing_and_split.py` (7 tests): Chronological split, missing value encoding.
- `tests/test_inspect_dataset.py` (1 test): Dataset scanner error handling.

---

## 8. Prioritized Remediation Roadmap

To transition SENTINEL from `BLOCKED_NO_VERIFIED_LABELS` to `ELIGIBLE_FOR_SUPERVISED_RESEARCH`, the following sequential actions are required:

```mermaid
flowchart TD
    STEP1["Priority 1: Ingest Multi-Month Card Network Feeds<br/>(Visa TC40 / Mastercard SAFE CSVs)"] --> STEP2["Priority 2: Observation Window Maturation<br/>(Let transactions age past 45-90 days)"]
    STEP2 --> STEP3["Priority 3: Approved Traffic Audit Sampling<br/>(1% baseline / 3% high-value forensic reviews)"]
    STEP3 --> STEP4["Priority 4: Admission Gate Verification<br/>(>= 250 frauds, >= 2,500 legit)"]
    STEP4 --> PROCEED["Eligible for Native Supervised ML Research"]
```

1. **Priority 1: Ingest Multi-Month Card Network Dispute Feeds**
   - *Action*: Ingest realistic batch CSV dispute files containing Visa TC40 and Mastercard SAFE fraud advisory records using `CSVIngestionEngine`.
   - *Impact*: Establishes authentic Acquirer Reference Number (ARN) and Network Transaction ID financial evidence, resolving `BLOCKED_NO_VERIFIED_LABELS`.
2. **Priority 2: Allow Observation Window to Elapse for Maturation**
   - *Action*: Run `LabelLifecycleEngine.evaluate_maturation` as transactions age past 45–90 days without dispute.
   - *Impact*: Converts clean unmatured transactions into verified `CONFIRMED_LEGITIMATE` ($y=0$) cases, accumulating the required $\ge 2,500$ sample base.
3. **Priority 3: Execute Approved-Traffic Audit Sampling**
   - *Action*: Run `AuditSamplingController` on all approved traffic and route selected samples (1% baseline, 3% high-value) to forensic human review.
   - *Impact*: Eliminates heuristic survival selection bias and measures the true false-negative rate among unalerted transactions.
4. **Priority 4: Enforce Admission Gates Before Supervised Training**
   - *Action*: Require `NativeDatasetAdmissionGates.evaluate_database()` to return `ELIGIBLE_FOR_SUPERVISED_RESEARCH` before initiating any model training.
   - *Impact*: Protects engineering resources from training supervised models on ungrounded or selection-biased data.

---

## 9. Final Phase 11 Completion Checklist
- [x] Live database audited in read-only mode with zero data mutation.
- [x] Full provenance of all 2,328 transactions established and categorized.
- [x] Heuristic-derived labels rejected as independent ground truth.
- [x] Ingestion pipeline validated end to end on temporary databases.
- [x] 9-feature point-in-time causality, clamping, and cold-start verified.
- [x] Approved-traffic sampling policy (1%, 3%, 100%) and IPW validated.
- [x] Testable admission gates implemented and verified (`admission_gates.py`).
- [x] Machine-readable audit artifact persisted ([`native_data_readiness_audit.json`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/artifacts/native_data_readiness_audit.json)).
- [x] All 76 tests in the repository passing cleanly.
- [x] Model training and Java modifications strictly avoided.
- [x] Execution halted at Phase 11 awaiting explicit user approval.
