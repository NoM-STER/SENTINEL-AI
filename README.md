# SENTINEL AI // Autonomous Fraud Defense System

SENTINEL AI is an enterprise-grade transaction surveillance and fraud risk decisioning platform built in Java Swing with an embedded SQLite persistence architecture. The system provides real-time scoring, multi-tier threat classification, forensic investigation workflows, and role-gated administration consoles.

---

## 🛡️ Core Detection Engine Architecture

The active evaluation engine employs a deterministic, multi-signal **heuristic and statistical ensemble** (`CompositeEnsembleDetector`). Each incoming financial transaction is evaluated concurrently across four independent detection modules:

| Detector | Component | Analytical Methodology | Decision Contribution |
| :--- | :--- | :--- | :--- |
| **Velocity Anomaly** | `VelocityAnomalyDetector` | In-memory 60-second sliding-window deque per user card | Flags card-testing scripts and high-frequency automated bursts (>3 tx/min) |
| **Geo-Velocity & Proxy** | `GeoLocationAnomalyDetector` | Haversine spherical distance calculation between sequential transaction locations & Tor/VPN exit node IP matching | Identifies physically impossible transit velocities (<30 min origin jumps) and anonymized network tunnels |
| **Device Integrity** | `DeviceFingerprintDetector` | Canvas mutation fingerprint hash comparison against trusted user profile and blacklisted bot cluster database | Detects emulator spoofing, hardware tampering, and botnet device signatures |
| **Monetary Outlier** | `AmountSpikeDetector` | Mathematical standard deviation z-score: $z = \frac{\text{Amount} - \mu}{\sigma}$ against the cardholder's baseline mean | Flags sudden statistical anomalies ($z \ge 3.0$ severe spike, $z \ge 1.8$ elevated) |

### Decision Fusion & Risk Thresholds
Scores from individual detectors are weighted and normalized into a composite risk index ($0 - 100$):
- **APPROVED** ($\text{Risk} < 55$): Transaction processed cleanly.
- **CHALLENGE_3DS** ($55 \le \text{Risk} < 80$): Stepped up for biometric or multi-factor SMS verification.
- **AUTO_BLOCKED** ($\text{Risk} \ge 80$): Immediate execution termination to prevent capital loss.

> [!NOTE]
> **Heuristic vs. Machine Learning Classification:**
> The current production pipeline operates on deterministic statistical rules, sliding-window temporal queues, and mathematical z-score deviation. Offline trained supervised machine learning models (e.g., scikit-learn XGBoost/RandomForest) are architected for Phase 3B integration; all current metrics reflect genuine rule-engine evaluations and telemetry.

---

## 🖥️ System Workspaces & Navigation

### 1. Multi-Role Authentication Gateway (`LoginDialog`)
- **Responsive Layout**: Full-window aspect-ratio scaling with deep charcoal aesthetic (`#0C0E14`) and robotic hands artwork.
- **Role Routing**:
  - **Administrator Console**: Enter `Admin` with administrative credentials to access full security controls.
  - **Cardholder Client Dashboard**: Enter username to access card selection and dedicated account transaction portal.

### 2. Admin Security Dashboard (`FraudDetectionDashboard`)
- **System Overview**: Live KPI summary cards (Total Screened, Flagged Rate, Monitored Users, Protected Capital), 30-day temporal trend lines, and risk distribution graphs.
- **All Transactions**: Filterable, sortable audit table with real-time status search, risk tier filtering, and one-click forensic drill-down dialogs.
- **Investigation Queue**: Dedicated case management workspace for manual review of flagged and challenged transactions. Analysts can execute **Manual Overrides (Mark Legitimate)** or permanently **Confirm Fraud & Blacklist** the entity.
- **Model Analytics**: Transparent operational metrics, active detector responsibilities, mathematical bases, execution latency timers, and feature attribution breakdowns.
- **Expandable Admin Panel**:
  - **System Settings**: Interactive configuration of auto-block thresholds, 3DS challenge boundaries, burst velocity limits, monetary caps, and Tor proxy enforcement persisted to SQLite.
  - **Account Settings**: Authenticated administrator profile governance, clearance tier status, session timeout monitoring, and credential security policy.

### 3. Cardholder Banking Portal
- **Protected Balance View**: Real-time card summary, available balance, transaction counter, and fraud defense status.
- **Transaction Initiation Form**: Submit financial transactions with immediate real-time risk evaluation, validation feedback, and automated table deduplication.

---

## 🗄️ Database & Security Architecture

The platform operates an embedded SQLite database (`sentinel_fraud.db`) using JDBC connection pooling and parameterized SQL queries to prevent injection vulnerabilities.

- **`transactions`**: Complete transaction journal storing transaction ID, customer, amount, payment method, merchant, location, IP address, timestamp, risk score, verdict, and analyst status.
- **`user_profiles`**: Baseline behavioral profiles including historical average spending ($\mu$), standard deviation ($\sigma$), transaction count, chargeback history, trusted device hash, and blacklist status.
- **`system_configurations`**: Persisted operational parameters including risk thresholds, velocity caps, and proxy security policies.
- **`audit_logs`**: Immutable, append-only security log recording analyst username, transaction ID, action (`APPROVED_OVERRIDE`, `CONFIRMED_FRAUD_BLACKLIST`), timestamp, and investigation notes.

---

## 🚀 Quickstart & Setup Instructions

### Prerequisites
- **Java Development Kit (JDK)**: JDK 17 or higher.
- **Operating System**: Windows, macOS, or Linux.

### Building the Standalone Fat JAR
A standalone executable JAR bundling SQLite JDBC and all assets can be generated using the provided build script:
```powershell
.\build-jar.bat
```
Output: `SentinelFraudDefense.jar` (in project root).

### Running the Application
- **Double-click**: Run `SentinelFraudDefense.jar` or execute `run.bat`.
- **Via Terminal**:
```powershell
java -jar SentinelFraudDefense.jar
```

---

## 🧪 Verification & Regression Testing

The test suite validates database integrity, single source of truth accounting, role separation, and navigation cohesion:

```powershell
# Compile tests
javac -cp "bin;lib/*" -d bin src/com/sentinel/test/*.java

# Run full navigation and role-gating verification
java -cp "bin;lib/*" com.sentinel.test.NavigationCohesionVerificationTest

# Run security audit & ownership isolation test
java -cp "bin;lib/*" com.sentinel.test.SecurityAuditRegressionTest

# Run system settings persistence test
java -cp "bin;lib/*" com.sentinel.test.SystemSettingsTest

# Run model analytics telemetry test
java -cp "bin;lib/*" com.sentinel.test.ModelAnalyticsTest
```

---

## 🔒 Security & Limitations Notice

1. **Credential Management**: In compliance with enterprise access control standards, root administrator credentials are managed via directory policy or CLI key rotation. Plaintext passwords are never cached in memory or displayed in the UI.
2. **Local Persistence**: Designed as a standalone desktop application using embedded SQLite WAL mode. For multi-datacenter deployments, the DAO layer is architected to interface with cloud-managed relational databases (PostgreSQL/Cloud SQL).


   ## Team Members


### Krishnna Mudgal
**Team Leader – Machine Learning & Data Processing | Research & Documentation Lead**

**Responsibilities:**
- Dataset preparation and preprocessing
- Feature engineering and ML model development
- Model evaluation and fraud prediction
- Cybersecurity and fraud detection research
- Research on fraud detection techniques
- Project requirements documentation
- Test-case preparation
- Technical documentation and final report
- Presentation preparation


### Piyush Mishra
**Database, Backend & System Integration**

Responsibilities:
- Database architecture
- ER/schema design
- Models/entities
- JDBC connectivity
- Database queries
- Repository/data-access layer
- Indexing
- Data integrity
- Database testing
- Backend integration


### Shashank Chaturvedi
**Frontend & UI/UX**

Responsibilities:
- User interface
- Dashboard
- Transaction input forms
- Result visualization
- Frontend styling
- UI/UX design

### Rohit Ranjan

