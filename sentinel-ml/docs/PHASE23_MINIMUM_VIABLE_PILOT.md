# SENTINEL AI ML — Phase 23: Minimum Viable Pilot (MVP) Specification
**Smallest Practical Operational Blueprint for Real-World Evidence Acquisition**

**Document Version**: `1.0.0`  
**Governing Phase**: Phase 23 (Operational Readiness & Pilot Execution Planning)  
**Date**: October 28, 2026  
**Status**: APPROVED PILOT SPECIFICATION  

> [!IMPORTANT]
> **Operational Boundary Notice**:
> This document specifies the minimum viable operational pilot through which SENTINEL AI can ingest authorized transaction records, match external chargebacks, and evaluate label governance in a real-world environment.
>
> **Core Principle**:
> **The success of this operational pilot is independent of machine learning model training eligibility.**
> A pilot can completely succeed in verifying data ingestion, schema adaptation, secure transfer, matching accuracy, and reviewer workflow even if the partner's transaction volume does not immediately satisfy the $\ge 250$ verified fraud admission threshold.

---

## 1. Candidate Partner Profile & Selection Criteria

To minimize legal friction while ensuring realistic retail payment characteristics, candidate partners are evaluated against objective operational criteria:

### 1.1 Preferred Tier-1 Profile: University Campus Commerce Group
- **Candidate Entities**: University Auxiliary Enterprises, Campus Dining Services, Student Union Retail, or University Bookstore.
- **Why Preferred**:
  - Existing institutional affiliation and common governance.
  - Familiarity with academic research collaborations and Institutional Review Board (IRB) protocols.
  - Mix of in-person point-of-sale (POS) and card-not-present (CNP) mobile ordering transactions.
- **Critical Volume Reality**:
  - *Assumption*: Campus commerce processing $\approx 30,000$ to $60,000$ monthly transactions.
  - *Fraud Incidence Assumption*: Campus fraud rates are naturally low ($\approx 0.01\% - 0.04\%$), yielding an estimated **5 to 20 chargebacks per month**.
  - *Explicit Acknowledgment*: A campus pilot will quickly fulfill the matured legitimate threshold ($\ge 2,500$ clean cases), but **will not yield 250 verified fraud cases within a short observation window**. This is an expected operational reality, not a pipeline failure.

### 1.2 Alternative Tier-2 Profile: Regional Mid-Market E-Commerce Merchant
- **Candidate Entities**: Regional multi-category online retailer or digital goods provider.
- **Characteristics**: Higher natural dispute incidence ($0.4\% - 0.8\%$), yielding 40 to 80 chargebacks per 10,000 transactions.
- **Trade-off**: Requires commercial DPA negotiation and third-party processor pass-through legal clearance.

---

## 2. Approved Purpose & Data Minimization Protocol

In compliance with financial data privacy regulations (GDPR / DPDP / PCI-DSS data minimization principles), the pilot enforces strict operational boundaries:

### 2.1 Contractually Permitted Purpose
- Offline academic research into algorithmic fairness, feature engineering, and fraud detection explainability.
- Comparative benchmarking of compact native feature sets against rule heuristics.
- Explicitly Prohibited: Commercial exploitation, live fraud intervention, cardholder re-identification, or resale.

### 2.2 Strict Zero-Credential & Anti-PII Guarantee
The pilot boundary unconditionally rejects:
- Full 16-digit Primary Account Numbers (PANs).
- Card security verification codes (CVV, CVC, CID).
- Cardholder PINs or online banking passwords.
- Cardholder plaintext names, telephone numbers, personal emails, or home addresses.

```
[Partner Gateway / DB] ──► [Partner Minimization Script] ──► [Masked CSV Export]
                                (Strips PII, Hashes IDs)            │
                                                                    ▼
                                                       [SENTINEL SFTP Vault]
```

---

## 3. Data Schema & Evidence Contract Requirements

Reuses the Phase 21 technical contracts ([`docs/PHASE21_PARTNER_DATA_CONTRACT.md`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/PHASE21_PARTNER_DATA_CONTRACT.md)).

### 3.1 Group A: Minimum Transaction Ledger Fields (6 Mandatory)
1. `tx_id`: Pseudonymous transaction reference (e.g., `TX_CAMPUS_2026_001`).
2. `tx_timestamp`: Positive 64-bit Unix epoch in milliseconds (UTC).
3. `amount`: Positive numeric decimal ($\ge 0.01$, cent precision).
4. `currency`: 3-letter ISO-4217 code (`USD`, `INR`, `EUR`).
5. `card_masked`: Masked card reference (e.g., `Visa •• 1234`).
6. `user_id`: Salted, pseudonymous customer account identifier.
- *Optional Auxiliary Signals*: `device_hash`, `ip_address` (truncated /24 subnet), `is_vpn_tor`, `location`.

### 3.2 Group B: Outcome & Dispute Event Feeds (8 Mandatory)
1. `event_id`: Unique external dispute reference.
2. `source`: Authorized provider feed identifier (`visa_tc40`, `mc_safe`, `merchant_acq_feed`).
3. `source_event_id`: Acquirer chargeback case number.
4. `event_timestamp`: UTC Unix epoch in milliseconds.
5. `dispute_amount`: Positive contested amount.
6. `currency`: ISO-4217 currency code.
7. `reason_code`: Card scheme chargeback code (e.g. `10.4_FRAUD`).
8. `outcome_status`: Enum (`CONFIRMED_FRAUD`, `DISPUTED_PENDING`, `DISPUTE_REVERSED`, `CONFIRMED_LEGITIMATE`).
- *Matching Hints*: `tx_id` (Tier 1 direct match), `card_masked` (Tier 2 composite match).

---

## 4. Cadence, Volume Estimates & Batch Sizing

All volume numbers are explicitly designated as **operational assumptions** for resource sizing:

| Operational Parameter | Baseline Assumption | Operational Rationale |
|---|---|---|
| **Ledger Import Cadence** | Monthly Batch Export | Matches standard merchant accounting and reconciliation cycles. |
| **Ledger Batch Volume** | 20,000 to 50,000 transactions/batch | Sized within verified sub-second ingestion benchmark limits. |
| **Dispute Import Cadence** | Bi-Weekly Incremental Batch | Captures incoming chargeback advices within 14 days of receipt. |
| **Dispute Batch Volume** | 5 to 50 dispute events/batch | Low volume enables thorough human review of all candidates. |
| **Transfer Window** | First Tuesday of each month (02:00 UTC) | Predictable operational schedule for technical operators. |
| **Staging Batch Size Limit** | Hard cap at 50MB per file | Enforced by `MAX_INGESTION_FILE_SIZE_BYTES`. |

---

## 5. Reviewer Responsibilities & Escalation Paths

Human governance prevents algorithmic fabrication and handles edge cases:

```mermaid
graph TD
    A[Dispute Event Received] --> B{Deterministic Matcher}
    B -->|Tier 1 Exact Match| C[Auto-Reconcile]
    B -->|Tier 2 Single Match| C
    B -->|Tier 2 Multi-Match| D[Quarantined: AMBIGUOUS_MATCH]
    B -->|Zero Matches| E[Quarantined: UNMATCHED_EVENT]

    D --> F[Reviewer Queue]
    E --> F

    F --> G{Reviewer Adjudication}
    G -->|Corroborated| H[Confirm Matched Tx]
    G -->|Unresolved| I[Permanent Quarantine]
    G -->|Data Defect| J[Escalate to Partner Lead]
```

1. **Reviewer Queue**:
   - Ambiguous Tier 2 matches ($\ge 2$ transactions matching `card_masked`, `amount`, and window).
   - Audit sample transactions selected by `AuditSamplingEngine` (1% below ₹500, 3% $\ge ₹500$).
2. **Reviewer Actions**:
   - Inspect transaction logs and customer claims.
   - Supply non-generic rationale and cryptographic reviewer signature (`REV_01`).
   - Reversal rule: Merchant representment reversal wins (`DISPUTE_REVERSED`) are never promoted to legitimate without affirmative customer confirmation.
3. **Escalation Path**:
   - If dispute details do not match authorization records, escalate to Partner Data Lead within 5 business days for ledger re-verification.

---

## 6. Retention, Deletion & Certified Purge

- **Retention Horizon**: Exactly **180 calendar days** from date of receipt, or termination of research collaboration (whichever occurs first).
- **Automated Lifecycle Expiration**: Batch metadata tracks `ingestion_timestamp`. Staging CSVs older than 180 days trigger automated purging warnings.
- **Cryptographic Purge Protocol**:
  - Secure shredding of raw CSV files (`shred -u -z -n 3` or equivalent cryptographic disk wipe).
  - Vacuuming and checkpointing of SQLite database: `VACUUM; PRAGMA wal_checkpoint(TRUNCATE);`.
  - Issuance of formal countersigned **Certificate of Destruction** to the partner within 14 calendar days of project conclusion.

---

## 7. Pilot Governance & Decision Thresholds

The pilot operates under unambiguous, measurable operational criteria:

### 7.1 Success Criteria (Operational Pilot Milestone)
- [ ] At least **3 consecutive monthly ledger batches** ingested without fatal schema exceptions.
- [ ] Reconciled transaction matching rate $\ge 90\%$ on dispute feeds.
- [ ] Tier 2 dispute ambiguity rate $\le 2.0\%$.
- [ ] Zero unmasked payment credentials or CVVs detected across all stages.
- [ ] Zero raw credential leaks into database logs, error reports, or quarantine tables.
- [ ] 100% balanced row accounting: $\text{total} = \text{accepted} + \text{duplicate} + \text{rejected}$.

### 7.2 Pause Criteria (Immediate Operational Halt)
- Detection of any forbidden sensitive credential column (`cvv`, `pan`, `pin`, `ssn`) in file headers.
- Detection of unmasked PAN in any transaction field.
- Accounting discrepancy where accepted + duplicate + rejected $\neq$ total rows.
- Data corruption or SHA-256 batch checksum mismatch in transit.
- *Action*: Operational pause; staging directory locked; partner data lead notified within 24 hours.

### 7.3 Termination Criteria (Definitive Pilot Revocation)
- Written request from partner legal counsel or university compliance officer revoking data license.
- Discovery of willful non-compliance or breach of non-reidentification covenant.
- Inability of partner to provide dispute outcomes or ledger exports for $\ge 90$ consecutive days.
- *Action*: Immediate execution of certified cryptographic purge and return of all artifacts.
