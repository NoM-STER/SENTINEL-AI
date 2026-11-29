# SENTINEL AI ML — Phase 21: Pre-Import Runbook
**Fail-Closed Operational Runbook for Controlled Partner Data Ingestion**

**Document Version**: `1.0.0`  
**Governing Phase**: Phase 21 (Partner Pilot Readiness & Controlled Onboarding)  
**Date**: October 27, 2026  
**Status**: APPROVED OPERATIONAL RUNBOOK  

> [!CAUTION]
> **Strict Operational Boundary**:
> This runbook defines the mandatory, sequential 12-step procedure that operators and automated systems must follow before any external transaction ledger or dispute batch is accepted or committed. 
>
> **Core Operating Principles**:
> 1. **Fail-Closed Execution**: If any step encounters an error, discrepancy, or unverified artifact, the entire operation is immediately aborted.
> 2. **Dry Run Is Not Authorization**: A successful isolated dry-run does *not* constitute authorization to import data into production.
> 3. **Ledger Import Is Not Outcome Verification**: Importing cleared authorizations does *not* create verified fraud or legitimate outcomes; independent corroboration is required.
> 4. **ML Training Remains Blocked**: Neither a dry run nor a committed import grants permission to train an ML model or activate inference in the live detection path.

---

## Runbook Overview & Execution Matrix

Every step is categorized by its execution modality:
- **[AUTOMATED]**: Executed deterministically by software algorithms in `src/ingestion/`.
- **[MANUAL-HUMAN]**: Executed and verified by human operators, legal counsel, or designated data stewards.
- **[HYBRID]**: Automated tool execution initiated and countersigned by human oversight.

| Step # | Stage Name | Category | Primary Tool / Script | Responsible Party | Fail-Closed Condition |
|---|---|---|---|---|---|
| **01** | Written Authorization & Purpose Confirmation | MANUAL-HUMAN | DPA Archive & Legal Register | Project Lead & Legal Counsel | Missing/unsigned DPA or unverified scope |
| **02** | Secure Transfer & Access Verification | MANUAL-HUMAN | SFTP / GPG Keyring Audit | Security Officer & Data Steward | Ad-hoc transfer (email/Slack) or unencrypted media |
| **03** | Origin, Integrity & Format Verification | AUTOMATED | SHA-256 Digest & Encoding Check | Ingestion Pre-flight Script | Checksum mismatch, non-UTF-8, or malformed delimiters |
| **04** | Prohibited Credential & Sensitive PII Scan | AUTOMATED | `FORBIDDEN_SENSITIVE_HEADERS` & PAN Regex | Ingestion Engine Pre-Scanner | Detection of CVV, PIN, SSN, or unmasked 13-19 digit PAN |
| **05** | Field Mappings & Schema Validation | AUTOMATED | `TransactionLedgerIngestionEngine` Validator | Ingestion Engine | Missing required columns or invalid types |
| **06** | Isolated Database Dry-Run Simulation | HYBRID | `engine.ingest_ledger(..., dry_run=True)` | Lead ML Engineer | Any unhandled exception, syntax error, or disk mutation |
| **07** | Ingestion Accounting & Quarantine Audit | HYBRID | Accounting Audit Script & Log Inspector | Ingestion Auditor | Quarantine count $> 0.5\%$ or unexplained duplicates |
| **08** | Evidence Provenance & Matching Verification | HYBRID | `DeterministicTransactionMatcher` & Stage 2 | Risk Reviewer & ML Engineer | Ambiguity rate $> 2\%$ or unverified dispute sources |
| **09** | Explicit Multi-Party Human Sign-off | MANUAL-HUMAN | Governance Sign-off Manifest | Lead Engineer, Risk Lead, Legal | Any missing signature or verbal-only approval |
| **10** | Destination Backup & Atomic Rollback Prep | AUTOMATED | `backup_database()` / `PRAGMA wal_checkpoint` | System Operator | Backup SHA-256 verification failure |
| **11** | Admission Gate Re-Evaluation | AUTOMATED | `evaluate_database()` / Admission Suite | Automated Gatekeeper | Any attempt to lower thresholds ($\ge 250$ / $\ge 2500$) |
| **12** | ML Training & Shadow Quarantine Enforcement | AUTOMATED | Safety Assertions & Registry Check | Architecture Compliance Guard | Active model artifacts or live inference mutation |

---

## Detailed Step-by-Step Execution Protocol

### Step 01: Written Authorization & Approved Purpose Confirmation
- **Execution Modality**: `[MANUAL-HUMAN]`
- **Objective**: Ensure statutory, institutional, and contractual authority exists before touching external partner data.
- **Required Inputs**:
  - Executed Bilateral Data Protection Agreement (DPA) countersigned by partner legal counsel.
  - Institutional Review Board (IRB) approval letter or formal research exemption certification.
  - Verification of partner cardholder privacy notice permitting secondary analytics on pseudonymized records.
- **Procedure**:
  1. Operator inspects the legal repository and confirms that the counterparty matches the provider identifier (`partner_id`).
  2. Verify that the current date falls within the effective agreement period.
  3. Confirm the permitted data usage is strictly restricted to non-commercial offline research.
- **Pass Criteria**: All 3 legal instruments are on file with verified cryptographic signatures.
- **Abort / Fail-Closed Action**: Immediate halt. No files may be accepted or staged.

---

### Step 02: Secure Transfer & Access Permissions Check
- **Execution Modality**: `[MANUAL-HUMAN]`
- **Objective**: Guarantee that data transit occurred across approved, encrypted, and access-controlled channels.
- **Required Inputs**:
  - Transfer log from dedicated SFTP endpoint or encrypted cloud bucket.
  - GPG encryption verification manifest (`file.csv.gpg`).
- **Procedure**:
  1. Confirm that files were received via the designated SFTP server with restricted IP allowlisting.
  2. Verify that NO data was transmitted via email, unencrypted web transfer, chat tools, or shared cloud drives.
  3. Decrypt payload into an isolated, access-restricted staging directory with POSIX permissions `0700` (`chmod 700 /staging/partner_data`).
- **Pass Criteria**: Transfer channel adheres strictly to Section 5 of [`PHASE21_PARTNER_ONBOARDING_CHECKLIST.md`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/PHASE21_PARTNER_ONBOARDING_CHECKLIST.md).
- **Abort / Fail-Closed Action**: Delete received files immediately. Revoke transfer credentials.

---

### Step 03: File Origin, Integrity & Format Verification
- **Execution Modality**: `[AUTOMATED]`
- **Objective**: Cryptographically verify file integrity, character encoding, and line endings.
- **Required Inputs**:
  - Delivered CSV payload: `ledger_<partner_id>_<YYYYMMDD>_<batch_id>.csv`
  - Partner checksum manifest: `ledger_<partner_id>_<YYYYMMDD>_<batch_id>.csv.sha256`
- **Procedure**:
  1. Compute SHA-256 digest of delivered CSV:
     ```powershell
     Get-FileHash -Algorithm SHA256 .\staging\ledger_partner_batch.csv
     ```
  2. Compare calculated hash against partner-supplied `.sha256` file.
  3. Validate encoding is standard UTF-8 (reject UTF-16, UTF-32, or Windows-1252 with non-ASCII anomalies).
  4. Verify delimiter is standard comma (`,`) and line terminators are consistent LF (`\n`) or CRLF (`\r\n`).
- **Pass Criteria**: SHA-256 hashes match byte-for-byte; encoding is clean UTF-8.
- **Abort / Fail-Closed Action**: Reject batch. Mark batch as `CORRUPTED_IN_TRANSIT`.

---

### Step 04: Prohibited Credential & Sensitive PII Scanning
- **Execution Modality**: `[AUTOMATED]`
- **Objective**: Screen against accidental card security codes (CVV/CVC), PINs, passwords, SSNs, or unmasked PANs.
- **Required Inputs**:
  - Staged CSV file.
- **Procedure**:
  1. The pre-import scanner reads the first line (header row) and compares against `FORBIDDEN_SENSITIVE_HEADERS`:
     `{"cvv", "cvv2", "cvc", "cid", "pin", "ssn", "social_security", "password", "secret", "pan", "card_number", "full_pan", "unmasked_pan", "unmasked_card", "security_code"}`
  2. Scanner inspects `card_masked` values across sample rows using `UNMASKED_PAN_REGEX = re.compile(r"\b(?:\d[ -]*?){13,19}\b")`.
  3. Ensure credit card numbers are masked (e.g. `Visa •• 1234`), containing no more than 4 visible digits.
- **Pass Criteria**: Zero forbidden headers detected; zero unmasked PAN regex matches.
- **Abort / Fail-Closed Action**: File processing terminates instantly with `ValueError("Security Violation: File contains prohibited sensitive credential column")`. Staging file is scrubbed immediately; partner security officer notified within 24 hours.

---

### Step 05: Field Mappings & Schema Validation
- **Execution Modality**: `[AUTOMATED]`
- **Objective**: Ensure all mandatory columns conform to [`PHASE21_PARTNER_DATA_CONTRACT.md`](file:///C:/Users/PLAY/.gemini/antigravity/scratch/sentinel-ml/docs/PHASE21_PARTNER_DATA_CONTRACT.md).
- **Required Inputs**:
  - Staged CSV header and data types.
- **Procedure**:
  1. Verify presence of all Group A mandatory fields: `tx_id`, `tx_timestamp`, `amount`, `currency`, `card_masked`, `user_id`.
  2. Validate data types and boundaries:
     - `tx_timestamp`: Positive 64-bit integer Unix epoch milliseconds (reject scientific notation or ISO strings).
     - `amount`: Positive numeric $> 0.00$, rounded to 2 decimal places.
     - `currency`: 3-letter ISO 4217 code.
     - `tx_id`, `user_id`: Non-empty strings, min length $\ge 1$, not generic placeholders (`null`, `none`, `test`).
- **Pass Criteria**: 100% of required fields present and syntactically valid.
- **Abort / Fail-Closed Action**: Ingestion terminates with `SCHEMA_VALIDATION_FAILURE`.

---

### Step 06: Isolated Database Dry-Run Simulation
- **Execution Modality**: `[HYBRID]`
- **Objective**: Run the entire ingestion logic against an ephemeral test database with `dry_run=True` to detect constraints, conflicts, and performance bottlenecks without modifying production state.
- **Required Inputs**:
  - Ephemeral SQLite database (copy of schema, zero production data).
  - Staged CSV file.
- **Procedure**:
  1. Execute ingestion with dry-run flag:
     ```python
     engine = TransactionLedgerIngestionEngine(db_path=ephemeral_db_path)
     result = engine.ingest_ledger(
         csv_path=staged_csv_path,
         provider_id="partner_pilot_01",
         dry_run=True
     )
     ```
  2. Verify that `ephemeral_db` transactions count remains exactly `0`.
  3. Verify that `ledger_batches` count remains exactly `0`.
  4. Inspect `result` dictionary for errors, rejected rows, and quarantine counts.
- **Pass Criteria**: `dry_run=True` completes without unhandled exceptions; zero rows written to database.
- **Abort / Fail-Closed Action**: Any exception or unexpected dry-run state halts the process.

---

### Step 07: Ingestion Accounting & Quarantine Audit
- **Execution Modality**: `[HYBRID]`
- **Objective**: Perform strict row-level accounting to ensure every record is accounted for.
- **Required Inputs**:
  - `result` dictionary from Step 06.
- **Procedure**:
  1. Verify the accounting identity holds exactly:
     $$\text{total\_records} = \text{accepted} + \text{duplicate} + \text{rejected} + \text{quarantined}$$
  2. Calculate quarantine rate: $\text{Quarantine Rate} = \frac{\text{quarantined}}{\text{total\_records}}$.
  3. Audit `quarantined_records` table in ephemeral database:
     - Verify reasons (e.g. `CONFLICTING_BATCH_DUPLICATE`, `INVALID_AMOUNT`).
     - Verify that all sensitive payloads are masked (`mask_sensitive_string()`).
- **Pass Criteria**: Accounting identity balances 100%; Quarantine Rate $\le 0.5\%$; zero unmasked sensitive data in quarantine logs.
- **Abort / Fail-Closed Action**: If Quarantine Rate $> 0.5\%$ or accounting fails to balance, abort batch. Request corrected export from provider.

---

### Step 08: Evidence Provenance & Matching Verification
- **Execution Modality**: `[HYBRID]`
- **Objective**: If ingesting dispute records, verify that dispute events match to known transactions and carry independently verifiable evidence.
- **Required Inputs**:
  - Dispute event feed: `disputes_<partner_id>_<YYYYMMDD>_<batch_id>.csv`.
- **Procedure**:
  1. Execute `DeterministicTransactionMatcher` dry run.
  2. Calculate match yield:
     - Tier 1 exact matches (`tx_id`).
     - Tier 2 composite matches (`card_masked`, `amount`, `tx_timestamp \pm 300\text{s}`).
  3. Audit ambiguous matches (multiple candidates within window).
  4. Execute Stage 2 evidence governance verification:
     - Dispute source must be on approved whitelist (`visa_tc40`, `mc_safe`, `merchant_acq_feed`).
     - Uncorroborated reviewer claims must be rejected.
- **Pass Criteria**: Match rate $\ge 90\%$; Ambiguity rate $\le 2.0\%$; 100% of accepted dispute evidence passes Stage 2 governance.
- **Abort / Fail-Closed Action**: Abort dispute ingestion if uncorroborated evidence is detected or ambiguity exceeds 2%.

---

### Step 09: Explicit Multi-Party Human Sign-off
- **Execution Modality**: `[MANUAL-HUMAN]`
- **Objective**: Enforce multi-stakeholder human accountability before any production database write.
- **Required Inputs**:
  - Dry-run accounting report from Step 06 & 07.
  - Evidence governance summary from Step 08.
- **Procedure**:
  1. Lead ML Engineer reviews dry-run log and signs technical clearance.
  2. Risk & Compliance Lead verifies regulatory compliance and signs governance clearance.
  3. Operations Lead confirms backup status and signs production execution clearance.
- **Pass Criteria**: Formally countersigned Pilot Authorization Manifest containing all 3 signatures. Verbal or single-person sign-off is strictly prohibited.
- **Abort / Fail-Closed Action**: Immediate halt if any signature is absent.

---

### Step 10: Destination Backup & Atomic Rollback Preparation
- **Execution Modality**: `[AUTOMATED]`
- **Objective**: Create a verifiable, consistent snapshot of the destination database immediately prior to write operations.
- **Required Inputs**:
  - Destination database path (e.g., isolated pilot SQLite database).
- **Procedure**:
  1. Force SQLite WAL checkpoint: `PRAGMA wal_checkpoint(TRUNCATE)`.
  2. Execute online atomic backup using SQLite backup API:
     ```python
     backup_path = f"backups/sentinel_preimport_{batch_id}_{timestamp}.db"
     backup_database(source_db=target_db_path, dest_db=backup_path)
     ```
  3. Compute SHA-256 digest of backup file and record in rollback log.
  4. Execute live ingestion: `engine.ingest_ledger(..., dry_run=False)`.
  5. If any database write error occurs, restore from backup immediately.
- **Pass Criteria**: Pre-import backup created and verified; post-import row count matches pre-import count + accepted rows.
- **Abort / Fail-Closed Action**: If backup verification fails, terminate before performing any writes.

---

### Step 11: Admission Gate Re-Evaluation
- **Execution Modality**: `[AUTOMATED]`
- **Objective**: Re-evaluate dataset admission gates against the updated database state.
- **Required Inputs**:
  - Updated destination database.
- **Procedure**:
  1. Execute `evaluate_database()` from `src/ingestion/admission_gates.py`.
  2. Inspect admission report:
     - Verified Fraud Count (Threshold: $\ge 250$).
     - Matured Legitimate Count (Threshold: $\ge 2,500$).
     - Maturation Window: 90 days.
     - Reviewer Corroboration: 100% two-sided audit evidence.
- **Pass Criteria**: Gate evaluation executes cleanly. The gate status will report `BLOCKED` until all four quantitative criteria are independently satisfied.
- **Abort / Fail-Closed Action**: Any attempt to bypass, modify, or lower admission thresholds raises an immediate compliance exception.

---

### Step 12: ML Training & Shadow Quarantine Enforcement
- **Execution Modality**: `[AUTOMATED]`
- **Objective**: Guarantee that successful data ingestion does not trigger model training, model registration, or live inference activation.
- **Required Inputs**:
  - Active detection engine and model registry.
- **Procedure**:
  1. Assert model registry status remains `UNINITIALIZED` / `NO_MODEL_REGISTERED`.
  2. Confirm Java fraud detection engine continues executing deterministic rules only.
  3. Confirm `NativeMLInferenceAdapter` remains in disabled/fallback state.
  4. Assert shadow mode remains inactive (`shadow_mode_enabled = False`).
- **Pass Criteria**: Live detection pipeline remains 100% deterministic; zero ML inference calls recorded; zero model weights generated.
- **Abort / Fail-Closed Action**: Terminate runtime immediately if any training process or live inference activation is detected.

---

## Post-Runbook Verification Checklist

Before archiving the runbook execution log, the operator must verify:
- [ ] Ephemeral dry-run database wiped.
- [ ] Staging files secured with read-only permissions or moved to cold archive.
- [ ] Runbook execution log containing all 12 step timestamps and checksums committed to `logs/onboarding/`.
- [ ] Partner data steward transmitted formal receipt acknowledgment without transmitting transaction content.
