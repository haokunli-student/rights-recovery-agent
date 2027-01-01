"""Local-first personal Rights Recovery Agent."""

from .adapters import ImapVoucherScanner, LiveVerificationService, MultimodalVoucherAdapter
from .cn_laws import LegalCitation, format_cn_legal_basis, get_cn_legal_citations
from .evidence_pdf import (
    build_evidence_binder_html,
    build_evidence_binder_pdf,
    contains_cjk,
    has_reportlab_cjk_support,
    merge_evidence_binder_pdf,
)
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
from .ocr_adapter import (
    IMAGE_EXTENSIONS,
    OcrDependencyError,
    extract_text_from_image_bytes,
    extract_text_from_image_file,
    has_local_ocr_support,
)
from .cn_scenarios import load_cn_extended_demo_vouchers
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
from .privacy import RedactionResult, redact_pii, restore_pii
from .rebuttal import REFUSAL_SCENARIOS, RebuttalPlaybook, generate_refusal_rebuttal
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
    "IMAGE_EXTENSIONS",
    "ImapVoucherScanner",
    "LegalCitation",
    "LiveVerificationService",
    "MultimodalVoucherAdapter",
    "OcrDependencyError",
    "PdfDependencyError",
    "REFUSAL_SCENARIOS",
    "RebuttalPlaybook",
    "RedactionResult",
    "RightsRecoveryAgent",
    "VerificationResult",
    "VoucherRecord",
    "build_evidence_binder_html",
    "build_evidence_binder_pdf",
    "contains_cjk",
    "extract_text_from_image_bytes",
    "extract_text_from_image_file",
    "extract_text_from_pdf",
    "format_cn_legal_basis",
    "generate_refusal_rebuttal",
    "get_cn_legal_citations",
    "has_local_ocr_support",
    "has_reportlab_cjk_support",
    "load_cn_demo_vouchers",
    "load_cn_extended_demo_vouchers",
    "load_demo_vouchers",
    "load_extended_demo_vouchers",
    "load_vouchers_from_directory",
    "load_vouchers_from_path",
    "merge_evidence_binder_pdf",
    "redact_pii",
    "restore_pii",
    "scan_voucher_directory",
]
