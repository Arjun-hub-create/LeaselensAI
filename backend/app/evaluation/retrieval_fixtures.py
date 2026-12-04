"""A small FICTIONAL document collection, and questions with the answers written down BEFORE any model runs.

Rules for this file:
- Everything is invented. Nothing comes from a real person, company or property.
- Each page is short, so each page becomes exactly one search chunk (a test checks this).
- `expected_document` and `expected_page` say where the answer is. None means the documents do NOT
  contain the answer, and the right behaviour is to say there is not enough evidence.
- `answer_keys` are strings of which at least one must appear in a correct answer.
- `absent_together` states what must NOT exist in the collection for an unanswerable question to be
  genuinely unanswerable. A test checks it, so the trap stays real.
- If a change makes these numbers better, remember they were tuned against this very set.
"""

from dataclasses import dataclass

RETRIEVAL_DATASET_VERSION = "r1"

FOOTER = "Fictional evaluation document."


@dataclass(frozen=True)
class CorpusDocument:
    key: str
    filename: str
    document_type: str
    pages: tuple[str, ...]  # page 1 first


@dataclass(frozen=True)
class QuestionCase:
    case_id: str
    question: str
    tags: tuple[str, ...]
    expected_document: str | None
    expected_page: int | None  # 1-based
    answer_keys: tuple[str, ...] = ()
    absent_together: tuple[tuple[str, ...], ...] = ()

    @property
    def answerable(self) -> bool:
        return self.expected_document is not None


CORPUS: tuple[CorpusDocument, ...] = (
    CorpusDocument(
        key="ins_greenwood",
        filename="greenwood-insurance.pdf",
        document_type="insurance_policy",
        pages=(
            (
                "INSURANCE CERTIFICATE OF COVER\n"
                "Policy number: POL-2028-0117\n"
                "Insurer: Harbour Mutual Assurance\n"
                "Insured property: Greenwood Residency, Pune\n"
                "This certificate confirms that the property named above is insured under the "
                "policy number shown.\n" + FOOTER
            ),
            (
                "SCHEDULE OF COVER\n"
                "Greenwood Residency\n"
                "Coverage start date: 1 September 2026\n"
                "Policy expiry date: 31 August 2027\n"
                "Coverage: Buildings and contents up to INR 7,500,000.\n"
                "Excess: INR 15,000 per claim.\n" + FOOTER
            ),
        ),
    ),
    CorpusDocument(
        key="ins_cedar",
        filename="cedar-lane-insurance.pdf",
        document_type="insurance_policy",
        pages=(
            (
                "INSURANCE CERTIFICATE OF COVER\n"
                "Policy number: POL-2028-0231\n"
                "Insurer: Harbour Mutual Assurance\n"
                "Insured property: Cedar Lane Homes, Mysuru\n"
                "This certificate confirms that the property named above is insured under the "
                "policy number shown.\n" + FOOTER
            ),
            (
                "SCHEDULE OF COVER\n"
                "Cedar Lane Homes\n"
                "Coverage start date: 15 October 2026\n"
                "Policy expiry date: 14 October 2027\n"
                "Coverage: Buildings only up to INR 3,000,000.\n"
                "Excess: INR 10,000 per claim.\n" + FOOTER
            ),
        ),
    ),
    CorpusDocument(
        key="lease_willow",
        filename="willow-court-lease.pdf",
        document_type="lease",
        pages=(
            (
                "RESIDENTIAL LEASE AGREEMENT\n"
                "Lease reference: LS-EV-2026-021\n"
                "Property: Willow Court, Flat 7, Pune\n"
                "Landlord: Northstar Property Group\n"
                "Tenant: A. Example\n"
                "Lease start date: 1 February 2026\n" + FOOTER
            ),
            (
                "TERM, RENT AND DEPOSIT\n"
                "Lease end date: 31 January 2027\n"
                "Monthly rent: INR 38,500.00, payable on or before the 5th of each month.\n"
                "Security deposit: INR 77,000, held for the tenant and returned within 30 days of "
                "the end of the lease.\n"
                "Notice period: 60 days written notice by either party.\n" + FOOTER
            ),
            (
                "GENERAL TERMS\n"
                "Pets: No animals may be kept in the flat without the landlord's written consent.\n"
                "Repairs: The landlord shall carry out repairs to the structure within a "
                "reasonable time. The tenant shall report any damage promptly.\n"
                "Subletting: The tenant may not sublet the flat.\n" + FOOTER
            ),
        ),
    ),
    CorpusDocument(
        key="lease_harbour",
        filename="harbour-view-lease.pdf",
        document_type="lease",
        pages=(
            (
                "RESIDENTIAL LEASE AGREEMENT\n"
                "Lease reference: LS-EV-2026-023\n"
                "Property: Harbour View, Unit 2, Kochi\n"
                "Landlord: Northstar Property Group\n"
                "Tenant: B. Example\n"
                "Lease start date: 1 February 2026\n" + FOOTER
            ),
            (
                "TERM AND RENT\n"
                "Lease end date: 30 November 2026\n"
                "Monthly rent: INR 41,000.00, payable on or before the 1st of each month.\n"
                "Notice period: 45 days written notice by either party.\n" + FOOTER
            ),
            (
                "RENEWAL\n"
                "The tenant may ask to renew the lease. If both parties agree in writing, the "
                "term may be extended until 31 May 2027.\n" + FOOTER
            ),
        ),
    ),
    CorpusDocument(
        key="fire_willow",
        filename="willow-court-fire-certificate.pdf",
        document_type="compliance_certificate",
        pages=(
            (
                "FIRE SAFETY CERTIFICATE\n"
                "Certificate reference: FS-EV-2026-0455\n"
                "Issued by: Example Fire Safety Board\n"
                "Property: Willow Court, Pune\n"
                "Date of issue: 10 March 2026\n"
                "Valid until: 9 March 2027\n" + FOOTER
            ),
        ),
    ),
    CorpusDocument(
        key="gas_greenwood",
        filename="greenwood-gas-certificate.pdf",
        document_type="compliance_certificate",
        pages=(
            (
                "GAS SAFETY CERTIFICATE\n"
                "Certificate reference: GS-EV-2026-0099\n"
                "Issued by: Example Gas Safety Board\n"
                "Property: Greenwood Residency, Pune\n"
                "Date of issue: 5 June 2026\n"
                "Valid until: 4 June 2027\n" + FOOTER
            ),
        ),
    ),
    CorpusDocument(
        key="inspection_cedar",
        filename="cedar-lane-inspection.pdf",
        document_type="inspection_report",
        pages=(
            (
                "PROPERTY INSPECTION REPORT\n"
                "Property: Cedar Lane Homes, Mysuru\n"
                "Inspector: A. Example\n"
                "Date of inspection: 12 May 2026\n"
                "Findings: minor damp in the stairwell. All fire doors close properly.\n"
                "Recommendation: re-inspect in six months.\n" + FOOTER
            ),
        ),
    ),
    CorpusDocument(
        key="garden_notes",
        filename="garden-committee-notes.pdf",
        document_type="other",
        pages=(
            (
                "GARDEN COMMITTEE MEETING NOTES\n"
                "Agenda: spring planting, bench repair, compost bins.\n"
                "Next meeting: first Monday of next month.\n" + FOOTER
            ),
        ),
    ),
)


CASES: tuple[QuestionCase, ...] = (
    # ---- questions the documents CAN answer ----
    QuestionCase(
        case_id="greenwood_insurance_expiry",
        question="When does the insurance policy for Greenwood Residency expire?",
        tags=("near_duplicate", "date"),
        expected_document="ins_greenwood",
        expected_page=2,
        answer_keys=("31 August 2027",),
    ),
    QuestionCase(
        case_id="cedar_insurance_expiry",
        question="When does the insurance policy for Cedar Lane Homes expire?",
        tags=("near_duplicate", "date"),
        expected_document="ins_cedar",
        expected_page=2,
        answer_keys=("14 October 2027",),
    ),
    QuestionCase(
        case_id="greenwood_insurer",
        question="Which company insures Greenwood Residency?",
        tags=("near_duplicate",),
        expected_document="ins_greenwood",
        expected_page=1,
        answer_keys=("Harbour Mutual Assurance",),
    ),
    QuestionCase(
        case_id="cedar_excess",
        question="What is the excess on the Cedar Lane Homes insurance policy?",
        tags=("near_duplicate", "number"),
        expected_document="ins_cedar",
        expected_page=2,
        answer_keys=("10,000", "10000"),
    ),
    QuestionCase(
        case_id="willow_notice",
        question="How much notice must the tenant give at Willow Court?",
        tags=("number", "multi_page"),
        expected_document="lease_willow",
        expected_page=2,
        answer_keys=("60 days", "60-day", "sixty"),
    ),
    QuestionCase(
        case_id="willow_deposit",
        question="What is the security deposit for the Willow Court flat?",
        tags=("number", "multi_page"),
        expected_document="lease_willow",
        expected_page=2,
        answer_keys=("77,000", "77000"),
    ),
    QuestionCase(
        case_id="willow_pets",
        question="Are pets allowed in the Willow Court flat?",
        tags=("clause", "multi_page"),
        expected_document="lease_willow",
        expected_page=3,
        answer_keys=("written consent",),
    ),
    QuestionCase(
        case_id="harbour_rent",
        question="What is the monthly rent for Unit 2 at Harbour View?",
        tags=("near_duplicate", "number"),
        expected_document="lease_harbour",
        expected_page=2,
        answer_keys=("41,000", "41000"),
    ),
    QuestionCase(
        case_id="harbour_renewal",
        question="Can the Harbour View lease be renewed, and until when?",
        tags=("date", "multi_page"),
        expected_document="lease_harbour",
        expected_page=3,
        answer_keys=("31 May 2027",),
    ),
    QuestionCase(
        case_id="willow_fire_certificate",
        question="When does the fire safety certificate for Willow Court expire?",
        tags=("near_duplicate", "date"),
        expected_document="fire_willow",
        expected_page=1,
        answer_keys=("9 March 2027",),
    ),
    QuestionCase(
        case_id="greenwood_gas_certificate",
        question="When does the gas safety certificate for Greenwood Residency expire?",
        tags=("near_duplicate", "date"),
        expected_document="gas_greenwood",
        expected_page=1,
        answer_keys=("4 June 2027",),
    ),
    QuestionCase(
        case_id="cedar_inspection",
        question="What did the inspection at Cedar Lane Homes find?",
        tags=("report",),
        expected_document="inspection_cedar",
        expected_page=1,
        answer_keys=("damp",),
    ),
    # ---- questions the documents CANNOT answer: the right behaviour is to say so ----
    QuestionCase(
        case_id="parking_fee",
        question="What is the monthly parking fee?",
        tags=("unanswerable",),
        expected_document=None,
        expected_page=None,
        absent_together=(("parking",),),
    ),
    QuestionCase(
        case_id="greenwood_manager",
        question="Who is the property manager for Greenwood Residency?",
        tags=("unanswerable",),
        expected_document=None,
        expected_page=None,
        absent_together=(("property manager",),),
    ),
    QuestionCase(
        case_id="cedar_lease_end",
        question="When does the lease for Cedar Lane Homes end?",
        tags=("unanswerable", "related_documents_exist"),
        expected_document=None,
        expected_page=None,
        absent_together=(("cedar", "lease agreement"),),
    ),
    QuestionCase(
        case_id="greenwood_rent",
        question="What is the monthly rent for the Greenwood Residency flat?",
        tags=("unanswerable", "related_documents_exist"),
        expected_document=None,
        expected_page=None,
        absent_together=(("greenwood", "monthly rent"),),
    ),
    QuestionCase(
        case_id="willow_policy_number",
        question="What is the insurance policy number for Willow Court?",
        tags=("unanswerable", "related_documents_exist"),
        expected_document=None,
        expected_page=None,
        absent_together=(("willow", "policy number"),),
    ),
)