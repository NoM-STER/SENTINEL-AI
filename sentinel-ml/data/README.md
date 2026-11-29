# SENTINEL AI ML — Dataset Acquisition & Placement Guide

## 1. Overview
The machine learning component uses the **IEEE-CIS Fraud Detection Benchmark** provided by Vesta Corporation as the empirical dataset for training and out-of-time evaluation.

Per project constraints, datasets are **never downloaded automatically** and **never committed to version control**.

---

## 2. Dataset Location & Status

The IEEE-CIS Fraud Detection dataset files have been downloaded and extracted into:
`C:\Users\PLAY\.gemini\antigravity\scratch\sentinel-ml\data\`

All four primary CSV files have been verified using `src/data/inspect_dataset.py`.

---

## 3. Verified Raw Files Telemetry

| File Name | Exact Size | Row Count | Column Count | Key Columns / Content |
| :--- | :--- | :--- | :--- | :--- |
| **`train_transaction.csv`** | 651.69 MB | 590,540 | 394 | `TransactionID` (Join key), `isFraud` (Ground Truth Target 0/1), `TransactionDT` (Time delta), `TransactionAmt`, `card1`-`card6`, `addr1`-`addr2`, `C1`-`C14`, `D1`-`D15`, `M1`-`M9`, `V1`-`V339` |
| **`train_identity.csv`** | 25.30 MB | 144,233 | 41 | `TransactionID` (Join key), `id_01`-`id_38` (network/device telemetry), `DeviceType`, `DeviceInfo` |
| **`test_transaction.csv`** | 584.79 MB | 506,691 | 393 | `TransactionID`, `TransactionDT`, transaction attributes. *(No `isFraud` label)* |
| **`test_identity.csv`** | 24.60 MB | 141,907 | 41 | `TransactionID`, `id-01`-`id-38` (normalized to `id_XX`), `DeviceType`, `DeviceInfo` |

---

## 4. Ground-Truth & Evaluation Safeguards

> [!WARNING]
> **Kaggle `test_transaction.csv` Contains No Ground Truth Labels:**
> The public competition `test_transaction.csv` was created for competitive leaderboard evaluation and does **not** contain the `isFraud` column. 
> 
> To prevent data leakage and ensure sound, uncorrupted evaluation:
> - Our evaluation framework uses a strict **chronological temporal split** exclusively derived from `train_transaction.csv` (joined with `train_identity.csv`):
>   - **Train Fold**: Earliest 70% of chronological transactions.
>   - **Validation Fold**: Next 15% of transactions (used for hyperparameter tuning, early stopping, and operational threshold selection).
>   - **Out-of-Time Test Fold**: Final 15% of transactions (held out completely until final verification).
> - Random K-fold splitting is strictly prohibited as it leaks future fraud tactics into historical training folds.
