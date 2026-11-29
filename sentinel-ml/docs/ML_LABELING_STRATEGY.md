# SENTINEL AI ML — Ground-Truth Labeling Strategy & Data Readiness Audit

**Document Version:** 1.0.0  
**Audit Date:** October 16, 2026  
**Status:** Supervised Training Readiness Evaluation

---

## 1. Executive Determination: Supervised Training Readiness

> [!CRITICAL]
> **SUPERVISED MODEL TRAINING ON LIVE SENTINEL DATA IS CURRENTLY BLOCKED.**
> 
> A comprehensive audit of the SQLite database (`sentinel_fraud.db`), transaction schemas, and investigation queue logs confirms that the SENTINEL AI application **does not possess an empirically valid ground-truth training set**. 
>
> 98.2% of transactions in the database have unreviewed, pending status. Furthermore, training on existing heuristic verdicts (`APPROVED`, `CHALLENGE_3DS`, `AUTO_BLOCKED`) or detector risk scores is **strictly prohibited**, as it merely distills hardcoded if-else logic rather than learning real-world fraud patterns.
> 
> Under project guidelines, **we will not fabricate labels, train on heuristic outputs, or claim synthetic test rows represent true fraud**.

---

## 2. The Ground-Truth Problem in Fraud Detection

In payment fraud systems, determining whether a transaction is truly fraudulent requires independent, external verification that occurs **weeks or months after the transaction event**:

```text
[Transaction Event (T0)] 
   |
   +--> Automated Decision (APPROVED / AUTO_BLOCKED)  <-- NOT GROUND TRUTH
   |
   +--> 30 to 90 Days Settlement Window
   |       |
   |       +--> Cardholder Statement Review
   |       +--> Unauthorized Charge Dispute Filed
   |       +--> Bank Investigation & TC40 / SAFE File Ingestion
   |
   v
[Settled Ground Truth (T0 + 30-90 Days)] 
   |-- Legitimate: No dispute or chargeback reported after full 90-day window
   |-- Fraudulent: Confirmed Fraud Chargeback (Chargeback Reason Code, TC40/SAFE record)
```

### What Constitutes Genuine Ground Truth:
1. **Verified Fraudulent Transaction ($Y = 1$):**
   - A transaction resulting in a formal fraud chargeback (e.g. Visa 10.4 *Other Fraud - Card-Absent Environment*, Mastercard 4837 *No Cardholder Authorization*).
   - An account takeover confirmed through customer identity recovery.
   - An analyst forensic investigation with corroborated external evidence (e.g. customer confirmation of stolen device).
2. **Verified Legitimate Transaction ($Y = 0$):**
   - A transaction that has matured past the full dispute chargeback liability window (typically 60 to 90 calendar days) without customer dispute or merchant reversal.
   - An intentional challenge successfully completed and re-authenticated by the authentic cardholder with subsequent clean statement settlement.

---

## 3. Empirical Audit of SENTINEL AI's Current Data (`sentinel_fraud.db`)

An inspection of the application's live SQLite database (`sentinel_fraud.db`) yielded the following distribution across 2,297 stored transactions:

### A. Heuristic Decision Distribution:
- **`APPROVED`:** 1,128 transactions (49.11%)
- **`AUTO_BLOCKED`:** 917 transactions (39.92%)
- **`CHALLENGE_3DS`:** 252 transactions (10.97%)

### B. Investigation Status (`analyst_status` column):
- **`PENDING` (Unreviewed):** **2,256 transactions (98.22%)**
- **`APPROVED_OVERRIDE` (Analyst cleared):** 21 transactions (0.91%)
- **`CONFIRMED_FRAUD` (Analyst confirmed):** 20 transactions (0.87%)

### C. Database Schema Deficiencies for Ground-Truth Tracking:
1. **No Chargeback Linkage in Transactions Table:**
   The `transactions` table schema (`DatabaseConnectionFactory.java` lines 62–79) contains:
   `tx_id, user_id, user_name, card_masked, amount, currency, tx_timestamp, ip_address, location, device_hash, is_vpn_tor, bank, risk_score, verdict, dominant_threat, analyst_status`.
   There is **no chargeback status column, no dispute filing timestamp, and no chargeback reason code**.
2. **Disconnected Profile Counter:**
   The `user_profiles` table maintains a static integer counter `chargeback_count`, but individual chargebacks cannot be traced back to specific transaction IDs.

---

## 4. Why Heuristic Decisions Cannot Be Used as Ground Truth

Training a machine learning model using `verdict == 'AUTO_BLOCKED'` or `risk_score > 80` as the positive target $Y=1$ causes severe systemic failures:

1. **Heuristic Distillation (Tautological Bias):**
   The heuristic detectors assign risk points based on static conditions:
   - `AmountSpikeDetector`: $Z$-score $> 3.0 \rightarrow +24$ to $+45$ points
   - `GeoLocationAnomalyDetector`: `isVpnOrTor == true` $\rightarrow +35$ points; travel $> 30$ min $\rightarrow +40$ points
   - `VelocityAnomalyDetector`: velocity $> 3$ in 60s $\rightarrow +18$ to $+45$ points
   - `DeviceFingerprintDetector`: blacklisted hash $\rightarrow +50$ points
   
   If an ML model trains on these outcomes, the model simply learns to reconstruct the rules (`if vpn == 1 then fraud = 0.9`). It cannot discover non-obvious patterns, subtle fraud rings, or compensate for the rule engine's blind spots.

2. **Severe Selection Bias (Selective Labeling Problem):**
   In `TransactionDAO.java`:
   ```java
   public List<Transaction> getPendingReviewTransactions(int limit) {
       String sql = "SELECT * FROM transactions " +
                    "WHERE verdict IN ('CHALLENGE_3DS', 'AUTO_BLOCKED') AND analyst_status = 'PENDING' ...";
   }
   ```
   Only transactions flagged by the heuristic rules enter the analyst review queue. Transactions classified as `APPROVED` are **never investigated**. If we only collect labels from analyst actions, our dataset contains **zero labels for transactions that passed the rule filter**, rendering it impossible for the ML model to learn false negatives (fraud that bypassed the rules).

3. **Label Noise in Blocked Traffic:**
   When the heuristic engine blocks a transaction (`AUTO_BLOCKED`), the transaction is terminated before payment processing. No chargeback can ever occur on a blocked transaction. Assuming all blocked transactions are true fraud guarantees label noise because benign users caught by crude travel rules or shared VPNs are mislabeled as fraudsters.

---

## 5. Valid Sources of Future Ground-Truth Data

To establish a production-grade supervised dataset for SENTINEL AI, one of three legitimate data acquisition channels must be implemented:

```text
                               +------------------------------------+
                               | Genuine Label Acquisition Channels |
                               +------------------------------------+
                                 /                |                \
                                /                 |                 \
                               v                  v                  v
                   [Channel 1: Chargebacks] [Channel 2: Audits] [Channel 3: Ingestion]
                     Payment Processor/Bank   Full Two-Sided     Verified Enterprise
                     Post-Settlement Files    Analyst Reviews     Banking Dataset
```

### Channel 1: Bank Chargeback Ingestion (Gold Standard)
- Integrate settlement feedback files (Visa TC40 / Mastercard SAFE files).
- Record chargebacks against specific transaction IDs 30–90 days post-transaction.
- A transaction is labeled:
  - $Y = 1$: Formal fraud chargeback notification received.
  - $Y = 0$: Clean settlement with zero dispute over 90 days.

### Channel 2: Two-Sided Analyst Investigation Queue
- In addition to reviewing flagged alerts, a randomized control sample (e.g. 1% to 2% of `APPROVED` transactions) is audited by fraud analysts.
- Both alert-driven and random-audit cases receive explicit verdicts: `CONFIRMED_FRAUD` or `CONFIRMED_LEGITIMATE`.
- Unreviewed transactions remain labeled `UNRESOLVED` and are excluded from training.

### Channel 3: Documented Enterprise Banking Benchmark
- Ingest a fully labeled, verified open banking or retail fraud dataset whose raw schema genuinely matches SENTINEL's 9 native features (e.g. synthetic bank transaction logs generated by multi-agent simulators like PaySim or real European banking datasets).
- Must have verified ground-truth labels and documented time series.

---

## 6. Delayed Labeling & Class Imbalance Protocol

When legitimate ground-truth labels become available, the training pipeline must enforce these temporal safeguards:

### A. The Maturity Window (Observation Horizon):
- No transaction younger than **90 days** can be labeled legitimate ($Y=0$). Recent transactions that have not yet had time to receive chargebacks must be categorized as `MATURING` and excluded from model training to prevent false-negative contamination.

### B. Treatment of Unresolved & Overridden Cases:
| Analyst / Settlement Status | Model Label ($Y$) | Training Action |
| :--- | :---: | :--- |
| `CONFIRMED_FRAUD` / Chargeback | `1` | Include in Positive training set |
| `CONFIRMED_LEGITIMATE` / Matured 90d Clean | `0` | Include in Negative training set |
| `APPROVED_OVERRIDE` | `0` | Include in Negative training set (False alarm corrected) |
| `PENDING` (Age $< 90$ days) | `NULL` | Exclude from training (Maturing) |
| `PENDING` (Age $> 90$ days, never reviewed) | `0` | Include with low weight if no dispute filed |
| `AUTO_BLOCKED` (Never settled, unreviewed) | `NULL` | **Exclude from training** (Counterfactual status unknown) |

### C. Extreme Class Imbalance Management:
- Genuine retail fraud prevalence typically ranges from `0.1%` to `2.0%`.
- The training pipeline must apply cost-sensitive gradient boosting:
  $$\text{scale\_pos\_weight} = \frac{N_{\text{legitimate}}}{N_{\text{fraud}}}$$
- Use **PR-AUC (Average Precision)** as the primary optimization objective rather than ROC-AUC or Accuracy.

---

## 7. Label Leakage Prevention Checklist

Before training any future supervised model, the dataset builder must pass the following verification tests:

- [ ] **No Outcome Features:** Neither `verdict`, `risk_score`, `dominant_threat`, nor `analyst_status` are present in the feature matrix $X$.
- [ ] **No Future Profile Bleed:** Historical customer averages ($\mu, \sigma$) must be computed strictly prior to $T_{\text{tx}}$.
- [ ] **No Retrospective Chargeback Flags:** Customer `chargeback_count` cannot reflect chargebacks resulting from the *current* or *future* transactions.
- [ ] **Quarantined Maturation:** Transactions settled within the last 90 days are strictly barred from the negative class ($Y=0$).

---

## 8. Summary of Blockers Requiring Stakeholder Decision

| Issue | Status | Required Decision |
| :--- | :---: | :--- |
| **Current SQLite Database Labels** | **Insufficient** | Only 20 confirmed fraud and 21 confirmed legitimate transactions exist. Insufficient sample size for model convergence. |
| **Supervised Training Path** | **Blocked** | Must choose between: (A) Integrating a verified external banking dataset matching the 9 native features, or (B) Implementing Channel 1 / Channel 2 label ingestion in the Java app. |
