# SENTINEL AI ML — Phase 21: Partner Onboarding Checklist
**Controlled Partner Pilot Authorization & Governance Protocol**

**Document Version**: `1.0.0`  
**Governing Phase**: Phase 21 (Partner Pilot Readiness & Controlled Onboarding)  
**Date**: October 27, 2026  
**Status**: APPROVED OPERATIONAL CHECKLIST  

> [!IMPORTANT]
> **Operational Boundary Notice**:
> This document defines the formal checklist for evaluating and onboarding prospective financial or merchant partners. In Phase 21, **no external partners are contacted, no agreements are signed, and no external systems are accessed**. This checklist establishes the rigorous criteria required before any data exchange can be initiated.

---

## 1. Overview & Dual-Track Gatekeeper Principle

Onboarding an authorized data provider requires satisfying two independent gatekeepers:
1. **Contractual & Legal Authorization Track** (Statutory, institutional, privacy, and bilateral legal authorization).
2. **Technical & Pipeline Readiness Track** (Schema compliance, sensitive field exclusion, cryptographic batch integrity, and isolated dry-run validation).

```
+--------------------------------------------------------------------------------------------------+
|                                DUAL-TRACK ONBOARDING GATEWAY                                     |
+--------------------------------------------------------------------------------------------------+
|   TRACK 1: CONTRACTUAL & LEGAL AUTHORIZATION    │   TRACK 2: TECHNICAL & PIPELINE READINESS      |
|   - Institutional IRB / Academic Exemption      │   - Provider Field Contract Conformance        |
|   - Bilateral Data Protection Agreement (DPA)   │   - Prohibited Credential Screening (CVV/PAN)  |
|   - Permitted Research Purpose & Non-Commercial │   - SHA-256 Batch Content Verification         |
|   - Cardholder Privacy Notice & FERPA Alignment │   - Isolated Non-Mutating Dry-Run Approval     |
+--------------------------------------------------------------------------------------------------+
                                                  │
                                                  ▼
                       [ ALL GATES PASS ] ──► AUTHORIZED PILOT IMPORT
                                                  │
                                                  ▼
                   [ ANY GATE FAILS ] ──► FAIL-CLOSED BLOCK (ZERO IMPORT)
```

> [!CAUTION]
> **Legal Distinguishment Mandate**:
> Technical readiness does *not* imply contractual permission. A signed Data Protection Agreement (DPA) alone does *not* establish every necessary legal permission (e.g., student privacy notices under FERPA, end-user terms of service allowances, or third-party processor pass-through restrictions must be independently established).

---

## 2. Onboarding Requirements Checklist

### Item 1: Provider Identity & Corporate Authorization
- [ ] **1.1 Legal Entity Identification**: Legal name, jurisdiction of incorporation, registered office address, and regulatory registration number of the data provider are verified.
- [ ] **1.2 Signatory Authority**: Written verification that the partner signatory possesses delegated corporate authority to license transaction ledger and dispute exports for research.
- [ ] **1.3 Operating Category Classification**: Provider categorized according to Phase 18 evaluation tiers (e.g., University Campus Commerce / Parking / Dining, Regional E-Commerce Merchant).

### Item 2: Lawful Basis & Contractual Agreements
- [ ] **2.1 Bilateral Data Protection Agreement (DPA)**: DPA formally executed between partner legal counsel and university/project leadership.
- [ ] **2.2 Institutional IRB / Ethics Review**: Written confirmation of Institutional Review Board (IRB) approval or formal research exemption protocol.
- [ ] **2.3 End-User Privacy Notice & Statutory Alignment**: Verification that partner cardholder privacy policies permit research analytics on pseudonymized, historical records (e.g. FERPA compliance for student commerce).
- [ ] **2.4 Non-Reidentification Covenant**: Strict contractual clause forbidding the research team from attempting re-identification of cardholders or account holders.

### Item 3: Pilot Scope, Permitted Purpose & Retention
- [ ] **3.1 Permitted Purpose**: Data license strictly restricted to offline fraud detection experimentation, algorithmic fairness evaluation, and model validation. Commercial deployment or third-party resale explicitly barred.
- [ ] **3.2 Data Ownership**: Partner retains 100% intellectual property and proprietary ownership of all provided ledgers and dispute outcomes.
- [ ] **3.3 Retention Horizon**: Maximum retention period specified (default: 180 calendar days from receipt, or duration of funded research grant).
- [ ] **3.4 Deletion & Certification Protocol**: Legally binding commitment to cryptographically wipe all raw CSV and Parquet copies upon pilot completion or partner request, followed by written certification of destruction.

### Item 4: Accountable Personnel & Reviewer Appointments
- [ ] **4.1 Accountable Partner Executive**: Executive sponsor assigned with operational escalation authority.
- [ ] **4.2 Technical Data Lead**: Partner data engineer appointed for file format, timestamp encoding, and cryptographic checksum coordination.
- [ ] **4.3 Designated Evidence Reviewers**: Named partner analysts or researchers certified to adjudicate ambiguous matches and record two-sided audit evidence.

### Item 5: Secure Transfer & Access Control
- [ ] **5.1 Zero Email Transmission**: Prohibition of email attachments, unencrypted web uploads, or public cloud storage transfers.
- [ ] **5.2 Encryption in Transit**: Transfer mechanism restricted to GPG-encrypted files (`AES-256` / `RSA-4096`) transferred via secure SFTP or encrypted cloud storage buckets.
- [ ] **5.3 Encryption at Rest**: Destination storage hosted on encrypted local NVMe/SSD partitions with access restricted to certified research personnel.
- [ ] **5.4 Access Control**: Principle of least privilege; no external network access to the ingestion environment.

### Item 6: Incident Notification, Data Correction & Withdrawal
- [ ] **6.1 Incident Notification Window**: Mandatory notification within 72 hours if an accidental exposure, unmasked credential, or unauthorized access event occurs.
- [ ] **6.2 Data Correction Protocol**: Procedure for partner to issue corrected chargeback outcomes or dispute reversals.
- [ ] **6.3 Right to Withdraw**: Partner retains unilateral right to revoke research license and demand immediate database purge with 14 business days notice.

---

## 3. Checkpoint Governance & Approval Ledger

Before proceeding to pre-import staging, all six checkpoints below must be formally countersigned:

| Checkpoint # | Governance Stage | Responsible Authority | Required Documentary Evidence | Status |
|---|---|---|---|---|
| **CP-1** | Legal & DPA Execution | Partner Legal & Faculty Sponsor | Executed Bilateral DPA PDF | **BLOCKED (Pending Partner Outreach)** |
| **CP-2** | Ethics / IRB Exemption | Institutional Review Board | Formal Exemption Letter | **BLOCKED (Pending Partner Selection)** |
| **CP-3** | Reviewer Designation | Lead ML Engineer & Risk Lead | Signed Reviewer Roster | **BLOCKED (Pending Partner Outreach)** |
| **CP-4** | Sensitive Credential Scan | Technical Ingestion Engine | Clean Pre-Import Scan Log | **IMPLEMENTED & READY** |
| **CP-5** | Isolated Dry-Run Approval | Technical Lead ML Engineer | `DRY_RUN_SUCCESS` Summary JSON | **IMPLEMENTED & READY** |
| **CP-6** | Live Destination Backup | Operational Lead | Pre-import SQLite Backup SHA-256 | **IMPLEMENTED & READY** |

---

## 4. Current Operational Assessment

- **Technical Readiness**: **HIGH**. The pipeline contains automated header screening (`FORBIDDEN_SENSITIVE_HEADERS`), unmasked PAN detection (`UNMASKED_PAN_REGEX`), idempotent batch hashing, dry-run simulation, and atomic rollback.
- **Contractual Readiness**: **NOT STARTED (INTENTIONAL)**. In compliance with Phase 21 boundaries, no outreach has been initiated and no legal agreements have been executed.
- **Next Required Human Action**: Upon project executive approval, present outreach materials ([`docs/PHASE18_PILOT_PROPOSAL.md`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/PHASE18_PILOT_PROPOSAL.md)) to candidate university or commercial partners to begin Track 1 negotiations.
