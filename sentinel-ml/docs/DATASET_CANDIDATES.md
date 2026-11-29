# SENTINEL AI ML — Labeled Dataset Discovery & Admission Assessment

**Document Version:** 1.0.0  
**Assessment Date:** October 18, 2026  
**Governing Standard:** [`docs/DATASET_ADMISSION_CHECKLIST.md`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/DATASET_ADMISSION_CHECKLIST.md)  
**Machine-Readable Matrix:** [`artifacts/dataset_admission_matrix.json`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/artifacts/dataset_admission_matrix.json)  
**Target Feature Contract:** [`configs/native_feature_schema.yaml`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/configs/native_feature_schema.yaml)  

---

## 1. Executive Summary & Core Determination

> [!CRITICAL]
> **EXECUTIVE ADMISSION DETERMINATION: NO PUBLIC DATASET CAN BE ADMITTED FOR NATIVE SUPERVISED TRAINING.**
> 
> A comprehensive forensic evaluation of six leading financial fraud datasets confirms that **no publicly available dataset simultaneously possesses verified ground-truth fraud labels and satisfies the Sentinel-Native 9-feature schema**.
> 
> - **The Privacy Paradox of Banking Data:** Due to strict PCI-DSS, GDPR, CCPA, and Gramm-Leach-Bliley Act (GLBA) compliance, real-world card issuers and payment processors **never publicly disclose** un-anonymized client device fingerprints (`device_trust_match`), raw IP network security signals (`is_vpn_tor`), or persistent cardholder account graphs.
> - **Real Datasets Mask or Omit Native Features:** Datasets derived from real banking operations (such as the ULB Machine Learning Group dataset and IEEE-CIS) either obliterate semantic attributes via PCA transformations or require 400+ proprietary gateway fields.
> - **Simulated Datasets Violate Ground-Truth Gates:** Datasets providing readable feature names (such as Sparkov, PaySim, and BankSim) are driven by **synthetic agent rules**, violating Gate 2 (Verified Ground Truth) by defining fraud as hardcoded if-else logic.
> 
> Under project guidelines, **we will not silently flood missing features with zeros or NaNs, nor will we claim simulation labels represent authentic financial fraud**.

---

## 2. Comprehensive Candidate Dataset Profiles

Six prominent candidate datasets were evaluated against their primary research papers, dataset cards, and schema specifications:

```text
+---------------------------------------------------------------------------------------------------+
| CANDIDATE DATASETS EVALUATED                                                                      |
+------------------------------------+-----------------------------+--------------------------------+
| Dataset Identifier                 | Provenance                  | Primary Task                   |
+------------------------------------+-----------------------------+--------------------------------+
| 1. IEEE-CIS Fraud Detection        | Real Vesta E-Commerce       | Card-Not-Present Payment       |
| 2. ULB Credit Card Fraud           | Real European Retail Card   | Anonymized Card Payment        |
| 3. Sparkov Simulated Credit Cards  | Synthetic Multi-Agent       | US Retail Credit Card Stream   |
| 4. PaySim Mobile Money             | Synthetic Multi-Agent       | Mobile Money Transfer Ledger   |
| 5. Feedzai Bank Account Fraud(BAF) | Generative Synthetic (CTGAN)| New Account Opening Fraud      |
| 6. E-Commerce Fraud (Amazon FDB)   | Real E-Commerce Web Logs    | User Registration & Checkout   |
+------------------------------------+-----------------------------+--------------------------------+
```

---

### Candidate 1: IEEE-CIS Fraud Detection (Vesta Corporation)
- **Official Source:** [Kaggle Competition](https://www.kaggle.com/c/ieee-fraud-detection)
- **Citation:** Vesta Corporation & IEEE Computational Intelligence Society (2019).
- **License / Usage:** Kaggle Competition Rules (Permitted for academic and non-commercial research).
- **Provenance:** **Real** Card-Not-Present e-commerce transactions processed by Vesta Corporation.
- **Volume & Fraud Support:**
  - Training Set: 590,540 transactions across 182 days (TransactionDT).
  - Positive Frauds: **20,663 confirmed frauds (3.50% prevalence)**.
  - Test Set: 506,691 unlabeled evaluation transactions.
- **Target Label Definition:** `isFraud` (1 = verified fraud chargeback confirmed by Vesta fraud operations after dispute settlement; 0 = legitimate payment).
- **Chronological Split:** Supported. Monotonic elapsed seconds (`TransactionDT`) spanning 6 months permit strict 70/15/15 chronological partitioning with >3,000 positive instances in each partition.
- **Available Features (433 total):** `TransactionAmt`, `ProductCD`, `card1`-`card6`, `addr1`-`addr2`, `dist1`-`dist2`, `P_emaildomain`, `R_emaildomain`, `C1`-`C14`, `D1`-`D15`, `M1`-`M9`, `V1`-`V339`, `id_01`-`id_38`, `DeviceType`, `DeviceInfo`.
- **Known Limitations & Leakage Risks:**
  - Persistent user IDs are omitted to preserve customer privacy.
  - Categorical fields (`id_01` to `id_38`) and numerical blocks (`V1` to `V339`) represent proprietary gateway transformations that do not exist outside Vesta's architecture.
  - Zero IP addresses or raw coordinates are provided.
- **Admission Determination:** **`QUARANTINED`** (Passed Gates 1, 2, 4, 5, 6, 7; **Failed Gate 3**). Disqualified from native runtime inference; retained as an algorithmic reference benchmark.

---

### Candidate 2: ULB Machine Learning Group Credit Card Fraud Detection
- **Official Source:** [Kaggle Dataset](https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud)
- **Citation:** Andrea Dal Pozzolo, Olivier Caelen, Reid A. Johnson, Gianluca Bontempi (2015), ULB Machine Learning Group.
- **License / Usage:** Open Database License (ODbL) v1.0 (Open research and commercial use with attribution).
- **Provenance:** **Real** credit card transactions made by European cardholders in September 2013 over a 48-hour period.
- **Volume & Fraud Support:**
  - Total Volume: 284,807 transactions.
  - Positive Frauds: **492 confirmed frauds (0.172% prevalence)**.
- **Target Label Definition:** `Class` (1 = confirmed fraud report; 0 = legitimate).
- **Chronological Split:** Technically possible via the monotonic `Time` feature (seconds elapsed from 0 to 172,792). However, with only 492 total frauds, a 70/15/15 split yields only ~74 frauds in validation and ~74 in test, **failing Gate 7's requirement of $\ge 300$ positive instances**.
- **Available Features (30 total):** `Time`, `Amount`, and 28 principal components `V1` to `V28` resulting from PCA transformation.
- **Known Limitations & Leakage Risks:**
  - Irreversible PCA dimensionality reduction strips all physical units, merchant names, device types, locations, and cardholder identifiers.
  - Short 48-hour temporal window captures a single weekend pattern without seasonal or monthly drift.
- **Admission Determination:** **`REJECTED`** (Fails Gate 3 [8 of 9 native features missing] and Gate 7 [insufficient fraud sample size]).

---

### Candidate 3: Sparkov Simulated Credit Card Transactions
- **Official Source:** [Kaggle Dataset (Kartik Shenoy)](https://www.kaggle.com/datasets/kartik2112/fraud-detection) / [Sparkov Data Generation Repo](https://github.com/namebrandon/Sparkov_Data_Generation)
- **Citation:** Brandon Harris (2020), open-source synthetic transactional data generator.
- **License / Usage:** MIT License / CC0 Public Domain.
- **Provenance:** **Synthetic multi-agent simulation** modeling 1,000 synthetic US cardholders and 800 merchants over 2 years (Jan 1, 2019 to Dec 31, 2020).
- **Volume & Fraud Support:**
  - Training Set: 1,296,675 transactions (7,506 frauds, 0.58% prevalence).
  - Test Set: 555,719 transactions (2,145 frauds, 0.39% prevalence).
- **Target Label Definition:** `is_fraud` (1 = transaction matched the simulation engine's hardcoded fraud injection profiles; 0 = standard agent behavior).
- **Chronological Split:** Fully supported. `unix_time` and `trans_date_trans_time` provide 730 days of monotonic second-resolution timestamps.
- **Available Features (23 total):** `trans_date_trans_time`, `cc_num`, `merchant`, `category`, `amt`, `first`, `last`, `gender`, `street`, `city`, `state`, `zip`, `lat`, `long`, `city_pop`, `job`, `dob`, `trans_num`, `unix_time`, `merch_lat`, `merch_long`, `is_fraud`.
- **Known Limitations & Leakage Risks:**
  - **Zero Real Fraud:** Fraud patterns reflect simplistic rule scripts (e.g. nocturnal spending spikes, rapid high-value transactions at online retail).
  - Lacks IP addresses, network proxy flags, and client device canvas/hardware fingerprints.
- **Admission Determination:** **`CONDITIONAL_SIMULATION`** (Passed Gates 1, 4, 5, 7; **Failed Gate 2 [synthetic ground truth] and Gate 3 [missing 2 native features]**). Admitted strictly as an offline software engineering simulator.

---

### Candidate 4: PaySim Financial Mobile Money Simulator
- **Official Source:** [Kaggle Dataset](https://www.kaggle.com/datasets/ealaxi/paysim1)
- **Citation:** Edgar Lopez-Rojas, Ahmad Elmir, Stefan Axelsson (2016), IEEE/IAENG.
- **License / Usage:** Creative Commons Attribution 4.0 International (CC BY 4.0).
- **Provenance:** **Synthetic multi-agent simulation** scaled from aggregate operational statistics of an African mobile money platform.
- **Volume & Fraud Support:**
  - Total Volume: 6,362,620 transactions over 744 time steps (30 days).
  - Positive Frauds: **8,213 frauds (0.129% prevalence)**.
- **Target Label Definition:** `isFraud` (1 = transactions generated by simulated malicious agents executing fraudulent `TRANSFER` and `CASH_OUT` cycles).
- **Chronological Split:** Monotonic `step` integers (1 hour per step).
- **Available Features (11 total):** `step`, `type`, `amount`, `nameOrig`, `oldbalanceOrg`, `newbalanceOrig`, `nameDest`, `oldbalanceDest`, `newbalanceDest`, `isFraud`, `isFlaggedFraud`.
- **Known Limitations & Leakage Risks:**
  - **Severe Domain Mismatch:** Models an account-to-account telecommunications wallet (P2P transfers, cash-ins, cash-outs), not retail bank card checkout transactions.
  - Coarse 1-hour time resolution hides sub-minute velocity bursts (`tx_velocity_60s`).
  - Missing all card, device, network, and geographical telemetry.
- **Admission Determination:** **`REJECTED`** (Fails Gate 2, Gate 3, and Gate 5).

---

### Candidate 5: Bank Account Fraud (BAF) Suite (Feedzai / NeurIPS 2022)
- **Official Source:** [Feedzai Research Repository](https://github.com/feedzai/research-bank-account-fraud)
- **Citation:** Sérgio Jesus et al. (2022), "Turning the Tables: Biased, Imbalanced, Dynamic Tabular Datasets for ML Evaluation", NeurIPS 2022 Datasets and Benchmarks Track.
- **License / Usage:** Creative Commons Attribution 4.0 International (CC BY 4.0).
- **Provenance:** **Generative synthetic modeling (CTGAN/TabDDPM)** trained on real retail bank credit and checking account applications from a major European bank.
- **Volume & Fraud Support:**
  - Total Volume: 1,000,000 application records across 8 months.
  - Positive Frauds: **11,029 frauds (1.10% prevalence)**.
- **Target Label Definition:** `fraud_bool` (1 = fraudulent bank account application identified via confirmed identity theft or first-party fraud charge-offs).
- **Chronological Split:** Fully supported. Structured into 8 monthly partitions (`month` 0 to 7) explicitly designed for chronological out-of-time evaluation (months 0–5 train, month 6 validation, month 7 test).
- **Available Features (32 total):** `income`, `name_email_similarity`, `prev_address_months_count`, `current_address_months_count`, `customer_age`, `days_since_request`, `intended_balcon_amount`, `payment_type`, `cost_factor`, `min_credit_score`, `phone_mobile_valid`, `phone_home_valid`, `email_is_free`, `device_fraud_count`, `device_os`, `keep_alive_session`, `device_distinct_emails_8w`, `velocity_6h`, `velocity_24h`, `velocity_4w`, `bank_branch_count_8w`, `date_of_birth_distinct_emails_4w`, `credit_risk_score`, `housing_status`, `foreign_request`.
- **Known Limitations & Leakage Risks:**
  - **Problem Domain Mismatch:** BAF models **New Account Opening / Credit Application Fraud**, not per-transaction payment card authorization.
  - Applications are one-time onboarding events; cardholder spending baselines (`amount_zscore`) do not exist.
- **Admission Determination:** **`REJECTED`** for Sentinel transaction fraud (Fails Gate 3). Admitted as state-of-the-art reference for application fraud.

---

### Candidate 6: E-Commerce Fraud Dataset (`fraudecom` / Amazon FDB)
- **Official Source:** [Amazon Science Fraud Dataset Benchmark (FDB)](https://github.com/amazon-research/fraud-dataset-benchmark)
- **Citation:** Amazon Science (2022), ArXiv:2208.03848.
- **License / Usage:** Open for academic and research benchmarking.
- **Provenance:** **Real** e-commerce user registrations and purchase transaction logs.
- **Volume & Fraud Support:**
  - Total Volume: 151,112 transactions (120,889 train / 30,223 test).
  - Positive Frauds: **14,151 frauds (9.36% prevalence)**.
- **Target Label Definition:** `class` (1 = post-purchase merchant chargeback or reported fraud).
- **Chronological Split:** Supported via `purchase_time` (ISO-8601 UTC).
- **Available Features (11 total):** `user_id`, `signup_time`, `purchase_time`, `purchase_value`, `device_id`, `source`, `browser`, `sex`, `age`, `ip_address`, `class`.
- **Known Limitations & Leakage Risks:**
  - User Sparsity: Over 98% of users have only 1 transaction, representing isolated guest checkouts. Running customer profiles (`amount_zscore`) cannot be seasoned.
  - Missing card brand, network Tor flags, and physical travel distance.
- **Admission Determination:** **`REJECTED`** (Fails Gate 3).

---

## 3. Feature Compatibility Matrix: Native Schema vs. Candidates

Every candidate dataset's documented schema was audited against the **Sentinel-Native 9-Feature Contract**:

| Sentinel-Native Feature | IEEE-CIS (Vesta) | ULB CC Fraud | Sparkov Simulated | PaySim Mobile | Feedzai BAF | E-Com (Amazon FDB) |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| **`amount`** | **Directly Available** (`TransactionAmt`) | **Directly Available** (`Amount`) | **Directly Available** (`amt`) | **Directly Available** (`amount`) | *Under Assumptions* (`intended_balcon_amount`) | **Directly Available** (`purchase_value`) |
| **`amount_zscore`** | *Under Assumptions* (Pseudo-identity linkage) | **Unavailable** (No user IDs) | **Derivable** (`cc_num` historical running stats) | **Derivable** (`nameOrig` running stats) | **Unavailable** (One-time application) | **Unavailable** (98% single-tx users) |
| **`tx_velocity_60s`** | *Under Assumptions* (Pseudo-identity linkage) | **Unavailable** (No user IDs) | **Derivable** (`cc_num` + `unix_time`) | **Unavailable** (1-hour step resolution) | **Unavailable** (Only 6h/24h velocity) | *Under Assumptions* (`device_id` / IP) |
| **`is_vpn_tor`** | **Unavailable** (IPs withheld; no Tor flag) | **Unavailable** (No network data) | **Unavailable** (No network data) | **Unavailable** (No network data) | **Unavailable** (Only `foreign_request`) | **Unavailable** (Raw IP only; no Tor label) |
| **`device_trust_match`** | **Unavailable** (No profile trusted device) | **Unavailable** (No device data) | **Unavailable** (No device data) | **Unavailable** (No device data) | **Unavailable** (No profile baseline) | *Under Assumptions* (`device_id`) |
| **`impossible_travel_flag`** | **Unavailable** (Masked integer regions) | **Unavailable** (No location data) | **Derivable** (Haversine distance on merchant coords) | **Unavailable** (No location data) | **Unavailable** (No location data) | **Unavailable** (Country level only) |
| **`card_network_code`** | **Directly Available** (`card4`: Visa/MC/Amex/Disc) | **Unavailable** (PCA masked) | **Derivable** (`cc_num` BIN prefix) | **Unavailable** (Mobile money ledger) | **Unavailable** (Bank account opening) | **Unavailable** (No card scheme field) |
| **`utc_hour_of_day`** | *Under Assumptions* (Unanchored `TransactionDT`) | **Unavailable** (Elapsed seconds only) | **Derivable** (ISO datetime parsing) | *Under Assumptions* (`step % 24`) | **Unavailable** (Only month given) | **Derivable** (`purchase_time` UTC) |
| **`utc_day_of_week`** | *Under Assumptions* (Unanchored `TransactionDT`) | **Unavailable** (No calendar date) | **Derivable** (ISO datetime parsing) | *Under Assumptions* (`(step // 24) % 7`) | **Unavailable** (Only month given) | **Derivable** (`purchase_time` UTC) |
| **Compatible Feature Count** | **2 Direct / 4 Assumption** | **1 Direct / 0 Derivable** | **1 Direct / 6 Derivable** | **1 Direct / 1 Derivable** | **0 Direct / 1 Assumption** | **1 Direct / 2 Derivable** |
| **Unavailable Features** | **3 of 9 Missing** | **8 of 9 Missing** | **2 of 9 Missing** | **5 of 9 Missing** | **8 of 9 Missing** | **4 of 9 Missing** |

---

## 4. Gatekeeper Evaluation Summary

Applying the 7-stage gatekeeper criteria from [`docs/DATASET_ADMISSION_CHECKLIST.md`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/DATASET_ADMISSION_CHECKLIST.md):

| Candidate Dataset | Gate 1 (License) | Gate 2 (Labels) | Gate 3 (Native Schema) | Gate 4 (Volume) | Gate 5 (Causality) | Gate 6 (Maturation) | Gate 7 (Chrono Split) | Final Determination |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| **IEEE-CIS (Vesta)** | **PASS** | **PASS** | **FAIL** | **PASS** | **PASS** | **PASS** | **PASS** | **`QUARANTINED`** |
| **ULB Credit Card** | **PASS** | **PASS** | **FAIL** | **FAIL** | **PASS** | **PASS** | **FAIL** | **`REJECTED`** |
| **Sparkov Simulated CC** | **PASS** | **FAIL** | **FAIL** | **PASS** | **PASS** | **FAIL** | **PASS** | **`CONDITIONAL_SIMULATION`** |
| **PaySim Mobile Money** | **PASS** | **FAIL** | **FAIL** | **PASS** | **FAIL** | **FAIL** | **PASS** | **`REJECTED`** |
| **Feedzai BAF Suite** | **PASS** | **PASS** | **FAIL** | **PASS** | **PASS** | **PASS** | **PASS** | **`REJECTED`** |
| **E-Commerce (Amazon FDB)**| **PASS** | **PASS** | **FAIL** | **PASS** | **PASS** | **PASS** | **PASS** | **`REJECTED`** |

---

## 5. Candidate Ranking & Strategic Tradeoff Analysis

### Recommendation 1: Best Candidate for a Supervised Research Benchmark
- **Selected Dataset:** **IEEE-CIS Fraud Detection (Vesta Corporation)**
- **Rationale:** IEEE-CIS remains the preeminent public benchmark for algorithmic research on Card-Not-Present transaction fraud. With 590,540 real transactions, 20,663 confirmed chargeback labels, and complex temporal drift across 182 days, it provides an authentic test of gradient boosting, class-imbalance treatments, and early stopping.
- **Boundary:** It must remain quarantined within `sentinel-ml` as an algorithmic reference model. It **cannot be exported to SENTINEL AI's Java runtime** due to the 429-feature schema disparity.

### Recommendation 2: Best Candidate for a Sentinel-Native Model
- **Selected Dataset:** **`NONE ADMITTED`**
- **Rationale:** No public dataset provides authentic labels while supporting SENTINEL's native feature contract. While **Sparkov** achieves the highest schema compatibility (deriving 7 of 9 features), it is purely synthetic rule-driven data. Training on Sparkov would produce an ML model that merely mimics synthetic script heuristics, violating the core objective of building data-driven AI.

### Recommendation 3: Cross-Dataset Comparison Feasibility
- **Scientific Determination:** **Infeasible and Invalid.**
- Comparing performance metrics (e.g. PR-AUC or ROC-AUC) across disparate schemas (such as IEEE-CIS with 433 features vs. Sentinel with 9 features) is scientifically meaningless. A performance difference would reflect feature richness and gateway telemetry access rather than model superiority.

---

## 6. Strategic Next Steps: The Path to Valid Native Fraud Data

Because public data repositories cannot legally distribute the private device and network telemetry required by retail banking engines, SENTINEL AI must establish its own closed-loop ground-truth ingestion architecture:

```text
+-----------------------------------------------------------------------------------------+
| RECOMMENDED SENTINEL DATA ARCHITECTURE                                                  |
+-----------------------------------------------------------------------------------------+
|                                                                                         |
|  [Real Payment Stream] ---> [SENTINEL Engine] ---> [Heuristic Rules + Anomaly Filter]   |
|                                     |                                                   |
|                                     v                                                   |
|                         [Transaction Database]                                          |
|                                     |                                                   |
|                                     +--> [60-90 Day Liability Settlement Window]        |
|                                                |                                        |
|  [TC40 / SAFE Dispute Feeds] ----------------->+--> [Settled Chargeback Ground Truth]   |
|  (Visa / Mastercard Settlement)                                |                        |
|                                                                v                        |
|                                                 [Admitted Native Training Set]          |
|                                                 (Passes all 7 Gates for XGBoost)        |
+-----------------------------------------------------------------------------------------+
```

### Actionable Next Steps:
1. **Implement Ingestion Bridge in Java Backend:** Add a batch ingestion interface for standard payment network dispute files (**TC40** for Visa, **SAFE** for Mastercard) to automatically populate verified fraud chargebacks against historic transaction IDs.
2. **Implement Maturation Table Schema:** Introduce a 90-day dispute settlement liability horizon in SQLite/PostgreSQL to prevent newly arrived legitimate transactions from being prematurely trained upon.
3. **Optional Offline Engineering Sandbox:** If offline Java-Python integration testing is required before live dispute ingestion, use **Sparkov** explicitly as an **un-promoted simulation sandbox (Tier 3)**, documenting that metrics reflect simulator rules rather than authentic fraud prevention.
