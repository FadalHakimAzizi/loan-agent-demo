"""Ready-made synthetic applicants, one for each main category of the credit bureau (FR-011).

NIK and name are those of a bureau profile (mcp_bureau/dataset), so the review finds a report. The
other values are chosen so that only the credit history makes the difference.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class DemoApplicant:
    key: str  # The bureau category.
    label: str
    full_name: str
    nik: str
    purpose: str
    birth_date: str = "1994-05-14"
    monthly_income: str = "10.000.000"
    requested_amount: str = "20.000.000"
    tenor_months: str = "12"


DEMO_APPLICANTS = {
    applicant.key: applicant
    for applicant in (
        DemoApplicant(
            "strong_history",
            "Riwayat kredit baik",
            "Contoh Riwayat Kuat",
            "0000000000000001",
            "Menambah stok warung kelontong",
        ),
        DemoApplicant(
            "thin_file",
            "Belum punya riwayat kredit",
            "Contoh Riwayat Tipis",
            "0000000000000002",
            "Membeli laptop untuk kuliah",
        ),
        DemoApplicant(
            "past_delinquency",
            "Pernah menunggak",
            "Contoh Tunggakan Lampau",
            "0000000000000003",
            "Memperbaiki atap rumah",
        ),
        DemoApplicant(
            "current_delinquency",
            "Sedang menunggak",
            "Contoh Tunggakan Berjalan",
            "0000000000000004",
            "Membayar biaya sekolah anak",
        ),
        DemoApplicant(
            "high_existing_debt",
            "Cicilan berjalan tinggi",
            "Contoh Cicilan Tinggi Satu",
            "0000000000000023",
            "Membeli mesin jahit",
        ),
        DemoApplicant(
            "borderline",
            "Skor tepat di batas",
            "Contoh Batas Skor Tepat",
            "0000000000000028",
            "Membeli sepeda motor bekas",
        ),
        DemoApplicant(
            "temporarily_unavailable",
            "Biro kredit terganggu",
            "Contoh Gangguan Layanan",
            "0000000000000005",
            "Membeli etalase toko",
        ),
        DemoApplicant(
            "slow_answer",
            "Biro kredit lambat",
            "Contoh Respons Lambat",
            "0000000000000006",
            "Menyewa kios di pasar",
        ),
    )
}
