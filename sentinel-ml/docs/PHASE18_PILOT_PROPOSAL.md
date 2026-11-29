# SENTINEL AI ML — Academic Research Pilot Proposal

**Document Identifier**: `PROP-2026-PHASE18`  
**Governing Phase**: Phase 18 (Authorized Data Acquisition Strategy & Partner Outreach Preparation)  
**Date**: October 27, 2026  
**Status**: DRAFT PROPOSAL FOR PROSPECTIVE PARTNER REVIEW  

---

## 1. Project Overview & Research Objectives

SENTINEL AI is an academic machine learning and fraud-prevention research initiative. The project investigates whether a compact, explainable set of **nine native behavioral and temporal features** (such as rolling transaction velocities, customer amount z-scores, device turnover, and session duration) can detect electronic payment fraud with high precision and low false-positive rates.

### Primary Research Question:
Can machine learning models trained on independently verified financial crime chargebacks outperform traditional static heuristic rule engines without relying on hundreds of obscure or opaque features?

---

## 2. Proposed Data Flow & Integration Architecture

The proposed collaboration follows **Option A (Authorized CSV Evidence Import)**, designed for zero disruption to partner systems:

```
[Partner Secure Environment]
   ├── 1. Standard Reporting Export (Shopify / Gateway / Bank)
   ├── 2. Data Minimization Filter (Mask PANs, Strip PII, Salt User IDs)
   └── 3. Encrypted Batch Delivery (Secure SFTP / Encrypted Cloud Vault)
            ↓
[SENTINEL AI Isolated Research Environment]
   ├── 4. Checksum Verification (SHA-256) & Non-Mutating Dry Run
   ├── 5. Deterministic Matching & Evidence Governance (Stages 1–5)
   ├── 6. Offline Model Research & Statistical Evaluation
   └── 7. Certified Data Purge upon Study Completion
```

> [!IMPORTANT]
> **Zero Live System Integration**:
> SENTINEL AI requests **no direct network connection, API key, database credential, or integration with your live payment gateway or core banking servers**. All collaboration is conducted offline via encrypted, batch-exported CSV files.

---

## 3. Privacy, Security & Data Minimization Safeguards

To ensure full compliance with financial privacy regulations (including GDPR, DPDP, and PCI-DSS data minimization principles), the pilot enforces strict technical boundaries:

### 3.1 Prohibited Data Categories (Never Transferred or Stored)
The research team will **strictly reject and delete** any file containing:
- Full 16-digit Primary Account Numbers (PANs).
- Card Verification Codes (CVV, CVC, CID).
- Cardholder PINs or online banking passwords.
- Cardholder plaintext names, telephone numbers, home addresses, or personal email addresses.

### 3.2 Permitted Pseudonymous Fields
- **Transaction ID**: Pseudonymous transaction identifier (e.g. `TX-2026-99124`).
- **Customer ID**: Salted, one-way SHA-256 hash of customer account ID (enabling behavioral velocity aggregation without revealing customer identity).
- **Masked Card Reference**: Scheme and last 4 digits only (e.g. `Visa •• 1234`).
- **Transaction Context**: Monetary amount, ISO currency code, UTC timestamp, proxy flag (`is_vpn_tor`), and city/country location string.

### 3.3 Security & Retention Protocols
- **Encryption**: TLS 1.3 in transit; AES-256 encrypted storage at rest.
- **Access Control**: Restricted strictly to authorized academic researchers bound by formal Non-Disclosure Agreements.
- **Retention Limits**: Maximum observation window of 12 months, followed by cryptographically verified data destruction.

---

## 4. Operational Roles & Separation of Duties

| Role | Organization | Key Responsibility |
|---|---|---|
| **Data Access Approver** | Partner Institution | Approves Data Protection Agreement (DPA) and data release. |
| **Data Provider Lead** | Partner Institution | Generates minimized CSV exports and transmits via secure SFTP. |
| **Technical Operator** | SENTINEL AI Team | Manages checksum validation, dry-run simulation, and offline ingestion. |
| **Evidence Reviewer** | SENTINEL AI Team | Validates documentary evidence for chargebacks and customer claims. |
| **Academic Supervisor** | University / Sponsor | Ensures research ethics compliance and oversees project integrity. |

---

## 5. Scope, Limitations & Explicit Exclusions

To eliminate operational risk for the partner, the following boundaries are legally and technically binding:

1. **No Autonomous Decisions**: SENTINEL AI will **never** alter, approve, challenge, or block any live transaction in the partner's production environment.
2. **No Commercial Exploitation**: Transferred data will be used solely for academic research and publication of anonymized statistical aggregates.
3. **No Re-identification**: The research team is contractually forbidden from attempting to reverse pseudonyms or re-identify cardholders.
4. **No Financial Custody**: The project does not handle money, process card payments, or access payment rail accounts.

---

## 6. Pilot Timeline & Partner Approval Checkpoints

```
[Phase A: Governance (Weeks 1–2)]  --> Sign Mutual NDA & Data Protection Agreement
[Phase B: Test Transfer (Week 3)]  --> Verify schema alignment with dry-run CSV (<=100 rows)
[Phase C: Pilot Import (Week 4)]   --> Deliver 30-day baseline transaction export
[Phase D: Observation (Months 2–4)] --> Ingest monthly dispute notices & mature clean records
[Phase E: Evaluation (Month 5)]    --> Present comparative research report to partner
[Phase F: Certified Purge]         --> Secure deletion of all partner batch files
```

### Decisions Requiring Partner Approval:
- [ ] Formal execution of the academic Data Protection Agreement (DPA).
- [ ] Scope and time window of the transaction ledger export.
- [ ] Secure file transfer credentials and schedule.
- [ ] Review and approval of any anonymized research findings prior to academic submission.
