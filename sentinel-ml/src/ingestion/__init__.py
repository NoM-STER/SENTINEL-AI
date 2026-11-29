"""
SENTINEL AI - Verified Label Ingestion Module
Phase 9 implementation of verified label collection, matching, lifecycle management,
audit sampling, and point-in-time dataset export.
"""

from src.ingestion.migration import (
    verify_database_integrity,
    backup_database,
    restore_database,
    get_schema_version,
    apply_migrations,
    SCHEMA_V1_DDL,
)
from src.ingestion.matching import (
    DeterministicTransactionMatcher,
)
from src.ingestion.label_lifecycle import (
    LabelLifecycleEngine,
    DEFAULT_HORIZONS,
)
from src.ingestion.audit_sampling import (
    AuditSamplingController,
)
from src.ingestion.csv_ingestion import (
    DisputeBatchIngestionEngine,
    compute_file_sha256,
    REQUIRED_HEADERS,
    VALID_OUTCOME_STATUSES,
)
from src.ingestion.dataset_exporter import (
    VersionedDatasetExporter,
    pseudonymize_identifier,
    EXPORT_COLUMNS,
    EXPORT_METADATA_FIELDS,
)
from src.ingestion.admission_gates import (
    NativeDatasetAdmissionGates,
)
from src.ingestion.reviewer_workflow import (
    ReviewerWorkflowEngine,
)
from src.ingestion.operations_reporter import (
    VerifiedDataOperationsReporter,
)
from src.ingestion.evidence_governance import (
    EvidenceGovernanceEngine,
    GovernanceStage,
)

__all__ = [
    "verify_database_integrity",
    "backup_database",
    "restore_database",
    "get_schema_version",
    "apply_migrations",
    "SCHEMA_V1_DDL",
    "DeterministicTransactionMatcher",
    "LabelLifecycleEngine",
    "DEFAULT_HORIZONS",
    "AuditSamplingController",
    "DisputeBatchIngestionEngine",
    "compute_file_sha256",
    "REQUIRED_HEADERS",
    "VALID_OUTCOME_STATUSES",
    "VersionedDatasetExporter",
    "pseudonymize_identifier",
    "EXPORT_COLUMNS",
    "EXPORT_METADATA_FIELDS",
    "NativeDatasetAdmissionGates",
    "ReviewerWorkflowEngine",
    "VerifiedDataOperationsReporter",
    "EvidenceGovernanceEngine",
    "GovernanceStage",
]

