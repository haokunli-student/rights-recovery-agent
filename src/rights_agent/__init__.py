"""Local-first personal Rights Recovery Agent."""

from .adapters import ImapVoucherScanner, LiveVerificationService, MultimodalVoucherAdapter
from .evidence_pdf import build_evidence_binder_pdf
from .models import (
    AgentRunResult,
    CalendarReminder,
    ClaimPacket,
    ClaimTrackingRecord,
    EligibilityAssessment,
    EscalationLetter,
    VerificationResult,
    VoucherRecord,
)
from .orchestrator import RightsRecoveryAgent
from .parser import (
    DirectoryScanResult,
    load_cn_demo_vouchers,
    load_demo_vouchers,
    load_extended_demo_vouchers,
    load_vouchers_from_directory,
    load_vouchers_from_path,
    scan_voucher_directory,
)
from .pdf_adapter import PdfDependencyError, extract_text_from_pdf
from .tracker import ClaimTracker

__all__ = [
    "AgentRunResult",
    "CalendarReminder",
    "ClaimPacket",
    "ClaimTracker",
    "ClaimTrackingRecord",
    "DirectoryScanResult",
    "EligibilityAssessment",
    "EscalationLetter",
    "ImapVoucherScanner",
    "LiveVerificationService",
    "MultimodalVoucherAdapter",
    "PdfDependencyError",
    "RightsRecoveryAgent",
    "VerificationResult",
    "VoucherRecord",
    "build_evidence_binder_pdf",
    "extract_text_from_pdf",
    "load_cn_demo_vouchers",
    "load_demo_vouchers",
    "load_extended_demo_vouchers",
    "load_vouchers_from_directory",
    "load_vouchers_from_path",
    "scan_voucher_directory",
]
