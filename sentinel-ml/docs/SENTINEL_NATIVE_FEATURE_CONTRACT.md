# SENTINEL AI ML — Native Feature Contract Specification

**Document Version:** 1.0.0  
**Status:** Approved Architectural Specification  
**Scope:** Reusable feature definition for SENTINEL AI and external payment engines.

---

## 1. Objective & Design Principles

Following the Phase 3 feature compatibility audit, the machine learning subsystem is decoupled from the 433-feature IEEE-CIS e-commerce schema. This document specifies the **Sentinel-Native Feature Contract**: an input schema composed exclusively of features that SENTINEL AI (and standard retail banking payment gateways) can genuinely provide at decision time without fabricating or imputing missing gateway telemetry.

### Core Principles:
1. **Zero Data Invention:** Every feature must be directly observable from the current transaction or calculated from verified historical baselines.
2. **Temporal Integrity (No Lookahead Leakage):** Historical aggregates must be computed strictly using transactions settled prior to the current transaction timestamp ($T < T_{\text{tx}}$).
3. **Deterministic Reproducibility:** Identical inputs must produce bitwise identical feature vectors across Python training pipelines and live Java inference.
4. **Resilience to Cold Start:** Explicit mathematical behavior must be defined for new accounts with no prior transaction history.

---

## 2. Source Data Telemetry (Current Java Application)

The features in this contract derive exclusively from the audited domain models in `ai-fraud-detection-java`:

### A. Transaction Entity (`Transaction.java`)
- `amount` (`double`): Monetary value of transaction.
- `timestamp` (`long`): System Unix epoch timestamp in milliseconds (`System.currentTimeMillis()`).
- `cardMasked` (`String`): Masked card representation (e.g. `"Visa •• 4242"`).
- `ipAddress` (`String`): IPv4/IPv6 client address.
- `location` (`String`): Geographic origin string (e.g. `"London, UK"`).
- `deviceHash` (`String`): Client hardware/browser canvas identifier.
- `vpnOrTor` (`boolean`): SOCKS/Tor/VPN exit node detection flag.

### B. User Profile Entity (`UserProfile.java`)
- `historicalAverageAmount` (`double`): Running mean of settled transactions ($\mu$).
- `standardDeviation` (`double`): Running standard deviation ($\sigma$, minimum bounded to 10.0).
- `transactionCount` (`int`): Cumulative count of settled transactions.
- `trustedDeviceHash` (`String`): Established hardware fingerprint.
- `lastSeenTimestamp` (`long`): Timestamp of immediately preceding transaction.
- `lastSeenLocation` (`String`): Location string of immediately preceding transaction.

### C. In-Memory Session State (`VelocityAnomalyDetector.java`)
- Rolling 60-second sliding transaction window per user ID (`ConcurrentHashMap<String, Deque<Long>>`).

---

## 3. The Sentinel-Native Feature Catalog

The native model contract specifies **9 core features** (6 continuous/numeric, 3 discrete/categorical):

```text
+------------------------+-----------+----------------------+--------------------+
| Feature Name           | Data Type | Value Range          | Source Category    |
+------------------------+-----------+----------------------+--------------------+
| amount                 | float32   | (0.0, 1000000.0]     | Transaction-Time   |
| amount_zscore          | float32   | [-5.0, 50.0]         | Profile Baseline   |
| tx_velocity_60s        | int32     | [1, 1000]            | Session Rolling    |
| is_vpn_tor             | int32     | {0, 1}               | Transaction-Time   |
| device_trust_match     | int32     | {-1, 0, 1}           | Profile Baseline   |
| impossible_travel_flag | int32     | {0, 1}               | Profile Baseline   |
| card_network_code      | int32     | {0, 1, 2, 3, 4}      | Transaction-Time   |
| utc_hour_of_day        | int32     | [0, 23]              | Transaction-Time   |
| utc_day_of_week        | int32     | [1, 7]               | Transaction-Time   |
+------------------------+-----------+----------------------+--------------------+
```

---

## 4. Detailed Feature Specifications

### 1. `amount`
- **Definition:** Monetary checkout or transfer amount.
- **Data Type & Range:** `float32`, strictly positive $(0.0, 1\,000\,000.0]$.
- **Source Field:** `Transaction.getAmount()`.
- **Classification:** Transaction-time information.
- **Minimum History Required:** None (Stateless).
- **Missing Value Behavior:** Cannot be null. If $\le 0.0$, reject as invalid transaction payload.
- **Java vs. ML Parity:** Identical (`float32` cast of Java `double`).

### 2. `amount_zscore`
- **Definition:** Statistical standardized deviation of the current transaction amount against the customer's historical spending distribution.
- **Data Type & Range:** `float32`, $[-5.0, 50.0]$.
- **Mathematical Formula:**
  $$z = \frac{\text{amount} - \mu}{\max(10.0, \sigma)}$$
  where $\mu = \text{profile.getHistoricalAverageAmount()}$, $\sigma = \text{profile.getStandardDeviation()}$.
- **Source Fields:** `Transaction.getAmount()`, `UserProfile.getHistoricalAverageAmount()`, `UserProfile.getStandardDeviation()`.
- **Classification:** Historical profile baseline + transaction-time.
- **Minimum History Required:** $\ge 1$ previously settled transaction (`profile.getTransactionCount() > 0`).
- **Missing Value & Cold-Start Behavior:**
  - If user profile does not exist or `transactionCount == 0` (unseasoned account):
    Set `amount_zscore = 0.0` (neutral baseline) and provide an indicator flag.
- **Java vs. ML Parity:** Matches `AmountSpikeDetector.java` lines 25–28.

### 3. `tx_velocity_60s`
- **Definition:** Number of transaction attempts initiated by the same `userId` within the rolling 60-second window preceding the current transaction.
- **Data Type & Range:** `int32`, $[1, 1000]$.
- **Exact Calculation:**
  $$\text{Count of } \{ t \in \text{UserTimestamps} \mid (T_{\text{tx}} - 60000\text{ ms}) \le t \le T_{\text{tx}} \}$$
- **Source Fields:** `Transaction.getUserId()`, `Transaction.getTimestamp()`.
- **Classification:** Rolling session history.
- **Minimum History Required:** None (defaults to 1 for the first transaction in the window).
- **Missing Value Behavior:** If window is empty or uninitialized, defaults to `1`.
- **Consistency & State Synchronization:**
  - In live Java: Tracked via `VelocityAnomalyDetector`'s synchronized `Deque<Long>`.
  - In training/replay: Must be computed via timestamp range queries on historical logs (`tx_timestamp BETWEEN (T - 60000) AND T`). Future transactions must never be included in the window.

### 4. `is_vpn_tor`
- **Definition:** Binary indicator of whether the incoming network request routes through a known anonymized proxy, Tor exit node, or commercial VPN.
- **Data Type & Range:** `int32`, $\{0, 1\}$.
- **Source Field:** `Transaction.isVpnOrTor()`.
- **Classification:** Transaction-time information.
- **Minimum History Required:** None.
- **Missing Value Behavior:** Defaults to `0` (clean residential/corporate IP).
- **Java vs. ML Parity:** Identical (`tx.isVpnOrTor() ? 1 : 0`).

### 5. `device_trust_match`
- **Definition:** Categorical indicator of hardware fingerprint recognition against the account's established device profile.
- **Data Type & Range:** `int32`, ternary $\{-1, 0, 1\}$:
  - `1`: **Trusted Device** (`deviceHash` matches `profile.trustedDeviceHash`).
  - `0`: **Unrecognized Device** (`deviceHash` differs from `profile.trustedDeviceHash`).
  - `-1`: **Unassigned / Unknown Profile** (profile has no registered trusted device or `deviceHash == "DEV_UNASSIGNED"`).
- **Source Fields:** `Transaction.getDeviceHash()`, `UserProfile.getTrustedDeviceHash()`.
- **Classification:** Historical profile baseline + transaction-time.
- **Minimum History Required:** Account registration with at least one authenticated device.
- **Missing Value Behavior:** Maps to `-1`.
- **Java vs. ML Parity:** Matches logic in `DeviceFingerprintDetector.java` lines 49–65.

### 6. `impossible_travel_flag`
- **Definition:** Binary indicator of physical velocity violation: whether the geographic origin changed across consecutive transactions faster than commercial flight speed.
- **Data Type & Range:** `int32`, $\{0, 1\}$.
- **Exact Calculation:**
  $$\Delta t = \frac{T_{\text{tx}} - T_{\text{last\_seen}}}{60 \times 1000} \text{ (minutes)}$$
  $$\text{impossible\_travel\_flag} = \begin{cases} 1 & \text{if } \text{location} \ne \text{lastSeenLocation} \text{ and } \Delta t < 30\text{ min} \\ 0 & \text{otherwise} \end{cases}$$
- **Source Fields:** `Transaction.getLocation()`, `Transaction.getTimestamp()`, `UserProfile.getLastSeenLocation()`, `UserProfile.getLastSeenTimestamp()`.
- **Classification:** Historical profile baseline + transaction-time.
- **Minimum History Required:** $\ge 1$ preceding transaction.
- **Missing Value Behavior:** If no preceding transaction exists, defaults to `0`.
- **Java vs. ML Parity:** Matches `GeoLocationAnomalyDetector.java` lines 41–59.

### 7. `card_network_code`
- **Definition:** Categorical discrete encoding of the payment card network brand parsed from the card prefix.
- **Data Type & Range:** `int32`, $\{0, 1, 2, 3, 4\}$:
  - `0`: Other / Unrecognized
  - `1`: Visa
  - `2`: Mastercard
  - `3`: American Express
  - `4`: Discover
- **Source Field:** `Transaction.getCardMasked()`.
- **Classification:** Transaction-time information.
- **Minimum History Required:** None.
- **Missing Value Behavior:** Maps to `0`.
- **Java vs. ML Parity:** Deterministic prefix matching (`cardMasked.startsWith("Visa")`, etc.).

### 8. `utc_hour_of_day` & 9. `utc_day_of_week`
- **Investigation Finding from Phase 3:** In the Java application, transactions provide a Unix timestamp (`System.currentTimeMillis()`) and a free-text location (`"London, UK"`), but **no timezone offset or IANA TimeZone ID**. 
- **Design Decision:** Attempting to infer local hour by guessing timezones from location strings creates unprovable assumptions and fails on remote/proxy IPs. 
- **Specification:**
  - `utc_hour_of_day`: `int32`, $[0, 23]$:
    $$\text{utc\_hour\_of\_day} = \left(\frac{T_{\text{epoch\_ms}}}{3600 \times 1000}\right) \pmod{24}$$
  - `utc_day_of_week`: `int32`, $[1, 7]$ where $1 = \text{Monday}, \dots, 7 = \text{Sunday}$:
    Extracted using ISO-8601 UTC calendar rules (`Instant.ofEpochMilli(ts).atZone(ZoneOffset.UTC).getDayOfWeek().getValue()`).
- **Mathematical Validity:** Both features are 100% deterministic, globally synchronized, and completely free of the undisclosed reference-point distortion discovered in IEEE-CIS.

---

## 5. Input Vector Encoding & Deterministic Ordering

When fed into the native inference engine, features MUST be assembled in the exact invariant order listed below:

| Index | Feature Key | Type | Representation | Null Handling |
| :---: | :--- | :--- | :--- | :--- |
| `0` | `amount` | `float32` | Continuous monetary value | Non-nullable |
| `1` | `amount_zscore` | `float32` | Standard deviations from baseline | `0.0` for cold-start |
| `2` | `tx_velocity_60s` | `float32` | Count of transactions in last 60s | Defaults to `1.0` |
| `3` | `is_vpn_tor` | `float32` | Binary flag (`0.0` or `1.0`) | Defaults to `0.0` |
| `4` | `device_trust_match` | `float32` | Discrete code (`-1.0`, `0.0`, `1.0`) | Defaults to `-1.0` |
| `5` | `impossible_travel_flag` | `float32` | Binary flag (`0.0` or `1.0`) | Defaults to `0.0` |
| `6` | `card_network_code` | `float32` | Discrete brand code (`0.0` to `4.0`) | Defaults to `0.0` |
| `7` | `utc_hour_of_day` | `float32` | Hour index (`0.0` to `23.0`) | Non-nullable |
| `8` | `utc_day_of_week` | `float32` | Day index (`1.0` to `7.0`) | Non-nullable |

**Total Tensor Dimensions:** Shape `[1, 9]`, `dtype = float32`.
