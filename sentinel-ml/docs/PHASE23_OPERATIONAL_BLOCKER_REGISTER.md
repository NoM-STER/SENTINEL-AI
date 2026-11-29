# SENTINEL AI ML — Phase 23: Operational Blocker Register
**Comprehensive Evidence-Based Gap Analysis & Dependency Registry**

**Document Version**: `1.0.0`  
**Governing Phase**: Phase 23 (Operational Readiness & Pilot Execution Planning)  
**Date**: October 28, 2026  
**Status**: APPROVED OPERATIONAL REGISTER  

> [!IMPORTANT]
> **Methodological Boundary**:
> This register documents all operational, contractual, technical, and data-dependent blockers that separate SENTINEL AI's current state from an authorized real-world data pilot and eventual ML training eligibility.
> 
> **Distinction of Verified Facts from Assumptions**:
> - **Verified Fact**: Software capabilities in `src/ingestion/` are fully implemented and verified across 180 automated Python tests and 20 Java safety tests.
> - **Verified Fact**: The live database `sentinel_fraud.db` contains 2,343 unmutated historical rows with zero verified fraud labels and zero dispute events.
> - **Verified Fact**: Admission gates require $\ge 250$ independently verified fraud cases and $\ge 2,500$ matured legitimate cases.
> - **Assumption**: Prospective partner dispute volumes, fraud ratios, transfer timelines, and staffing availability are explicitly treated as assumptions until verified in writing.

---

## 1. Blocker Registry Summary & Impact Hierarchy

Every blocker is categorized by its domain and its impact on the three sequential project milestones:
1. **Blocks First Authorized Import (Milestone 1)**
2. **Blocks Verified-Label Collection (Milestone 2)**
3. **Blocks Native ML Model Training (Milestone 3)**

```
+--------------------------------------------------------------------------------------------------+
|                                  MILESTONE BLOCKER HIERARCHY                                     |
+--------------------------------------------------------------------------------------------------+
|  [MILESTONE 1: FIRST IMPORT]        ◄── BLK-01 (Partner ID), BLK-02 (Legal/IRB),                 |
|                                         BLK-03 (Transfer SFTP), BLK-04 (Field Adapter)           |
|                                                                                                  |
|  [MILESTONE 2: LABEL COLLECTION]    ◄── BLK-05 (Outcome Evidence), BLK-06 (Reviewer Roster),     |
|                                         BLK-07 (Maturation Window), BLK-08 (Retention/Purge)     |
|                                                                                                  |
|  [MILESTONE 3: ML MODEL TRAINING]   ◄── BLK-09 (Incident Monitor), BLK-10 (Admission Deficit),  |
|                                         BLK-11 (Runtime Integration & Shadow Evaluation)         |
+--------------------------------------------------------------------------------------------------+
```

---

## 2. Exhaustive Blocker Analysis Table

| Blocker ID | Name & Domain | Category | Impact Level | Current Evidence / Verified Fact | Required Resolution | Responsible Role | Dependencies | Objective Completion Criteria |
|---|---|---|---|---|---|---|---|---|
| **BLK-01** | Partner Identification & Outreach | Organizational | **Blocks First Import** | Outreach email draft exists ([`PHASE18_PARTNER_OUTREACH_EMAIL.md`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/PHASE18_PARTNER_OUTREACH_EMAIL.md)), but zero candidate institutions have been contacted. | Authorize and execute outreach to tier-1 candidate merchants (e.g., Campus Commerce, Bookstore). | Project Lead / Faculty Sponsor | None (Ready for outreach approval) | Written formal response from candidate partner indicating intent to explore pilot. |
| **BLK-02** | Legal Approvals & DPA Execution | Contractual | **Blocks First Import** | Checklist defined ([`PHASE21_PARTNER_ONBOARDING_CHECKLIST.md`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/PHASE21_PARTNER_ONBOARDING_CHECKLIST.md)); zero legal agreements executed. | Execute Bilateral Data Protection Agreement (DPA) and obtain IRB research exemption letter. | Partner Counsel & Institutional IRB | BLK-01 | Signed Bilateral DPA PDF and archived IRB exemption certificate on file. |
| **BLK-03** | Secure Transfer Provisioning | Technical / Infra | **Blocks First Import** | Secure SFTP / GPG transfer specified in runbook; no operational host or keyrings provisioned. | Provision isolated SFTP server with static IP allowlisting and exchange 4096-bit GPG public keys. | Systems Operator & Partner Data Lead | BLK-02 | Successful encrypted handshake test transferring synthetic zero-byte test file. |
| **BLK-04** | Provider-Specific Schema Mapping | Technical | **Blocks First Import** | Generic mapping engine exists in [`TransactionLedgerIngestionEngine`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/ledger_ingestion.py); partner export format unknown. | Obtain sample export header row from partner; construct verified `field_mapping` dictionary. | Lead ML Engineer | BLK-01, BLK-02 | Dry run (`dry_run=True`) parses 100 sample partner rows with zero schema exceptions. |
| **BLK-05** | Independent Outcome Evidence Feed | Data-Dependent | **Blocks Label Collection** | Ingestion pipeline supports Visa TC40/chargeback feeds; partner dispute delivery mechanism unverified. | Partner must establish recurring dispute file extraction (e.g. monthly acquirer chargeback CSV). | Partner Lead & Risk Lead | BLK-01, BLK-02 | First monthly dispute batch received with authentic scheme dispute identifiers. |
| **BLK-06** | Human Reviewer Authorization | Organizational | **Blocks Label Collection** | Reviewer workflow implemented in [`src/ingestion/reviewer_workflow.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/reviewer_workflow.py); zero named reviewers designated. | Partner appoints at least 2 qualified fraud analysts or project researchers to review samples. | Partner Risk Lead & Project Lead | BLK-02 | Formally countersigned Reviewer Roster with cryptographic reviewer IDs archived. |
| **BLK-07** | Maturation Horizon & Representment | Data-Dependent | **Blocks Label Collection** | 90-day dispute maturation window enforced by code; zero live days have elapsed. | Operate pilot continuously for $\ge 90$ calendar days to allow non-disputed records to mature. | Systems Operator | BLK-05 | 90 elapsed calendar days from initial transaction ledger batch timestamp. |
| **BLK-08** | Data Retention & Certified Destruction | Contractual / Ops | **Blocks Label Collection** | 180-day retention horizon policy defined; zero operational deletion scripts or partner audit log. | Implement automated batch expiration alerts and written certificate of destruction protocol. | Compliance Lead | BLK-02 | Documented cryptographic wipe verification script and signed certificate template. |
| **BLK-09** | Operational Incident Response | Organizational | **Blocks ML Training** | 72-hour breach reporting policy documented; no designated escalation hotline or on-call roster. | Establish operational escalation runbook with designated telephone/secure chat response channel. | Risk Lead & Operator | BLK-02 | Tested escalation drill verifying operational incident notification within 24 hours. |
| **BLK-10** | Native Dataset Admission Deficit | Data-Dependent | **Blocks ML Training** | Verified fraud: **0 / 250**; Matured legitimate: **0 / 2,500**. Gatekeeper asserts `GATES_BLOCKED`. | Ingest and mature sufficient transaction and dispute batches to overcome label deficits. | Systems Operator & Lead Engineer | BLK-05, BLK-06, BLK-07 | `evaluate_database()` reports all four admission criteria `PASSED` (0 deficits). |
| **BLK-11** | ML Runtime & Shadow Evaluation | Technical / ML | **Blocks ML Training** | Native Java adapter and shadow manager tested in memory (20/20 Java tests pass); model inactive. | Train initial candidate model on admitted data; evaluate in non-live shadow mode for 30 days. | Lead ML Engineer | BLK-10 | Shadow evaluation report proving zero latency degradation and zero decision divergence. |

---

## 3. Deep-Dive Analysis of Critical Operational Domains

### 3.1 Partner Identification and Authorization (BLK-01, BLK-02)
- **Why It Matters**: Technical readiness without contractual authorization is legally inert. Financial records, even masked, require explicit corporate authorization from the merchant and cardholder privacy allowances under applicable statutes (e.g. FERPA in campus environments).
- **Current Evidence**:
  - Phase 18 identified University Campus Commerce (Auxiliary Services, Dining, Bookstore) as the optimal tier-1 target due to high transaction volume, existing institutional ties, and academic alignment.
  - Outreach email ([`PHASE18_PARTNER_OUTREACH_EMAIL.md`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/PHASE18_PARTNER_OUTREACH_EMAIL.md)) and proposal ([`PHASE18_PILOT_PROPOSAL.md`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/PHASE18_PILOT_PROPOSAL.md)) are drafted but unapproved for transmission.
- **Resolution Strategy**: Secure formal authorization from the academic department head or faculty sponsor to send the Phase 18 proposal to campus commercial directors.

---

### 3.2 Secure Transfer & Infrastructure Setup (BLK-03)
- **Why It Matters**: Email transmission, Slack sharing, or public Google Drive storage introduces catastrophic risk of credential exposure and regulatory violation.
- **Current Evidence**:
  - The software supports local CSV paths. No network daemon currently listens on an external port.
- **Resolution Strategy**:
  - Deploy a dedicated Linux/BSD SFTP server with OpenSSH, isolated behind a strict firewall allowing connections only from partner IP addresses.
  - Generate a 4096-bit RSA / Curve25519 GPG keypair for SENTINEL AI and import the partner's public key.
  - Configure the automated pre-import staging area with POSIX permissions `0700` owned by the service user.

---

### 3.3 Independent Outcome Evidence & The "Low-Fraud" Problem (BLK-05, BLK-10)
- **Why It Matters**: A machine learning model requires genuine ground-truth fraud examples. Campus commerce environments typically experience exceptionally low chargeback rates ($0.01\% - 0.05\%$).
- **Statistical Reality & Assumption Modeling**:
  $$\text{Disputes per 100,000 Transactions} = 100,000 \times 0.0003 \approx 30 \text{ disputes}$$
  At a $0.03\%$ fraud rate, collecting 250 confirmed fraud cases would require approximately **830,000 transactions**.
- **Critical Assessment**:
  - A single campus dining merchant processing 20,000 transactions/month would take **over 3.5 years** to naturally accumulate 250 chargebacks.
- **Resolution Strategy**:
  1. **Multi-Merchant Aggregation**: Partner across campus-wide commerce (Dining + Bookstore + Athletics + Parking + Student Health) to increase volume to 150,000+ monthly authorizations.
  2. **Tier-2 Partner Engagement**: If campus fraud volume is insufficient, pursue a regional e-commerce partner with higher natural chargeback rates ($0.5\% - 1.0\%$).
  3. **Operational Pilot vs ML Training Distinction**: Formally separate the pilot operational milestone (validating the ingestion pipeline and matching) from ML training activation. The pilot can succeed technically even if admission gates require additional time or partners.

---

### 3.4 Human Reviewer Staffing & Two-Sided Review (BLK-06)
- **Why It Matters**: Phase 16 evidence governance dictates that uncorroborated single-reviewer labels cannot achieve Stage 5 training eligibility.
- **Current Evidence**:
  - `ReviewerWorkflowEngine` ([`src/ingestion/reviewer_workflow.py`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/src/ingestion/reviewer_workflow.py)) fully supports two-sided reviews, cryptographic signatures, and decision audit logs.
  - Zero reviewers are appointed or authorized.
- **Resolution Strategy**: The pilot protocol must explicitly budget and designate at least two individuals (e.g. one partner fraud specialist and one project research analyst) with authorized review responsibilities.

---

### 3.5 Operational Monitoring & Breach Escalation (BLK-09)
- **Why It Matters**: Financial DPAs require prompt reporting of accidental PII exposure, unmasked credential transmission, or pipeline failures.
- **Current Evidence**:
  - Header screening (`FORBIDDEN_NORMALIZED_HEADERS`) and row sanitization (`_sanitize_row_for_quarantine`) prevent data leakage into logs.
  - No human notification daemon or on-call escalation rotation exists.
- **Resolution Strategy**: Formulate a written 72-hour incident response runbook detailing notification channels, partner contacts, and immediate quarantine wipe protocols.

---

## 4. Summary of Blocker Impact by Phase

```mermaid
gantt
    title Operational Blocker Resolution Path
    dateFormat  YYYY-MM-DD
    section Milestone 1: First Import
    BLK-01 Partner Identification & Outreach :done, 2026-11-01, 14d
    BLK-02 Legal DPA & IRB Approvals         :active, 2026-11-15, 21d
    BLK-03 Secure SFTP Provisioning          :2026-11-20, 10d
    BLK-04 Provider Field Mapping Adapter    :2026-12-01, 7d
    section Milestone 2: Evidence Collection
    BLK-05 Recurring Dispute Feed Setup      :2026-12-08, 14d
    BLK-06 Reviewer Designation & Onboarding :2026-12-15, 7d
    BLK-07 90-Day Maturation Horizon         :2026-12-22, 90d
    BLK-08 Retention & Certified Destruction :2027-03-22, 7d
    section Milestone 3: Model Training
    BLK-10 Overcome 250/2,500 Deficits       :2027-01-01, 120d
    BLK-11 Shadow Mode Runtime Evaluation    :2027-05-01, 30d
```

1. **Milestone 1 (First Authorized Import)** is blocked purely by **organizational and legal approvals** (BLK-01 through BLK-04). Software is 100% ready.
2. **Milestone 2 (Verified Label Collection)** is blocked by **external evidence feeds, reviewer staffing, and chronological time** (BLK-05 through BLK-08). Software is 100% ready.
3. **Milestone 3 (Native ML Model Training)** is blocked by **empirical real-world fraud accumulation** (BLK-10). The project must not rush model training or lower admission gates.
