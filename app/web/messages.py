"""Indonesian messages after an officer action and next to a field of the applicant form."""

from dataclasses import dataclass
from typing import Literal

from app.domain.status import InvalidTransition
from app.officer_actions import (
    ActionRefused,
    AlreadyDisbursed,
    DifferentOfficerRequired,
    IdempotencyKeyReused,
    NoteRequired,
    RequestInProgress,
)
from app.web import display


@dataclass(frozen=True)
class Message:
    kind: Literal["success", "error"]
    text: str


def refusal(exc: ActionRefused | InvalidTransition) -> tuple[int, Message]:
    """The status code of the JSON API (feature 004) and what the officer reads."""
    match exc:
        case InvalidTransition():
            status = 409
            text = (
                "Tindakan ini tidak dilakukan karena status pengajuan sekarang "
                f"“{display.STATUS[exc.current]}”."
            )
        case NoteRequired():
            status = 422
            text = (
                "Pengajuan belum disetujui. Pemeriksaan akhir tidak lolos, jadi persetujuan "
                "adalah pengecualian kebijakan dan catatan wajib diisi."
            )
        case DifferentOfficerRequired():
            status = 403
            text = (
                "Pinjaman tidak dicairkan. Petugas yang menyetujui tidak boleh mencairkannya; "
                "petugas lain yang harus melakukannya."
            )
        case AlreadyDisbursed():
            status = 409
            text = "Pinjaman ini sudah dicairkan sebelumnya. Tidak ada pencairan kedua."
        case RequestInProgress():
            status = 409
            text = (
                "Permintaan lain untuk pengajuan ini masih diproses. Tekan lagi sebentar lagi; "
                "pinjaman tidak akan dicairkan dua kali."
            )
        case IdempotencyKeyReused():
            status = 409
            text = "Pinjaman tidak dicairkan. Buka kembali halaman ini, lalu coba lagi."
        case _:
            raise exc
    return status, Message("error", text)


FIELD_ERRORS = {
    "full_name": "Isi nama lengkap, paling banyak 100 karakter.",
    "nik": "NIK harus 16 digit dan diawali 00.",
    "birth_date": "Isi tanggal lahir yang benar.",
    "monthly_income": "Isi penghasilan dengan angka bulat, misalnya 10.000.000.",
    "requested_amount": "Isi jumlah pinjaman dengan angka bulat, misalnya 20.000.000.",
    "tenor_months": "Isi tenor dengan angka bulat, 1 sampai 600 bulan.",
    "purpose": "Isi tujuan pinjaman, paling banyak 500 karakter.",
}
FUTURE_BIRTH_DATE = "Tanggal lahir tidak boleh di masa depan."
AI_QUOTA_USED_UP = (
    "Kuota AI untuk hari ini sudah habis, jadi pengajuan ini langsung diperiksa oleh petugas. "
    "Peninjauan AI berjalan lagi besok mulai pukul 00.00 WIB."
)
NOTE_TOO_LONG = "Keputusan tidak disimpan. Catatan paling banyak 500 karakter."
WRONG_SIGN_IN = "Identitas petugas atau kunci salah."


def visitor_limit(limit: int) -> str:
    return (
        f"Batas {limit} pengajuan per hari untuk satu pengunjung sudah tercapai. Anda dapat "
        "mengirim pengajuan lagi besok mulai pukul 00.00 WIB. Status pengajuan dan konsol petugas "
        "tetap dapat dibuka."
    )
