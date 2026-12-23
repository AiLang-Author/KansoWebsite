# kansovcs/core/hardware.py
# Hardware compatibility & booted test database logic.
# MIT License

from __future__ import annotations

from typing import Optional

from . import db

CATEGORIES = (
    "Laptop / Desktop PC",
    "GPU / Display",
    "Wi-Fi / Ethernet",
    "Audio / DAC",
    "Printer / Scanner",
    "Webcam / Capture",
    "Storage / USB / Input",
)

STATUSES = ("works", "partial", "broken")

COMMON_BRANDS = (
    "AMD",
    "ASRock",
    "ASUS",
    "Acer",
    "Apple",
    "Broadcom",
    "Brother",
    "Canon",
    "Dell",
    "Epson",
    "Framework",
    "Generic USB (UAC/UVC/HID)",
    "Gigabyte",
    "HP",
    "Intel",
    "Lenovo",
    "Logitech",
    "MSI",
    "NVIDIA",
    "QEMU / KVM",
    "Qualcomm / Atheros",
    "Realtek",
)


class HardwareError(Exception):
    pass


def seed_baseline(conn, admin_user_id: Optional[int] = None) -> None:
    """Seed baseline known-working USB/PC hardware if table is empty."""
    existing = db.query_scalar(conn, "SELECT COUNT(*) FROM hardware_reports") or 0
    if existing > 0:
        return
    seeds = [
        ("Wi-Fi / Ethernet", "Intel", "Wi-Fi 6 AX210 160MHz (iwlwifi)", "8086:2725", "works", "2026.4-RC1", "6.6.18", None,
         "Tested on bare-metal desktop PC; scans and connects to WPA2-PSK via Network preferences.", True),
        ("GPU / Display", "AMD", "Radeon DRM/KMS (amdgpu)", "1002:*", "works", "2026.4-RC1", "6.6.18", None,
         "Native DRM/KMS modesetting and 2D/3D acceleration verified on bare-metal.", True),
        ("Webcam / Capture", "Logitech", "HD Pro Webcam C920 / UVC Class Webcams", "046d:082d", "works", "2026.4-RC1", "6.6.x", None,
         "Standard USB Video Class (UVC) cameras work via Linux uvcvideo without proprietary drivers.", True),
        ("Storage / USB / Input", "Logitech", "USB Mice, Keyboards & Unifying Receivers (HID)", "046d:*", "works", "2026.4-RC1", "6.6.x", None,
         "Standard USB HID peripherals work out of the box.", True),
        ("Audio / DAC", "Generic USB (UAC/UVC/HID)", "USB Audio Class 1.0 / 2.0 Interfaces & DACs", "USB-UAC", "works", "2026.4-RC1", "6.6.x", None,
         "Class-compliant USB audio interfaces work via ALSA / PipeWire.", True),
        ("Laptop / Desktop PC", "QEMU / KVM", "Standard PC (Q35 / ICH9 + OVMF UEFI)", "qemu-x86_64", "works", "2026.4-RC1", "6.6.18", None,
         "Reference VM target; boots in ~10s with virtio/e1000e/stdvga.", True),
    ]
    for cat, brand, model, dev_id, st, os_v, kern, issue_num, notes, verified in seeds:
        db.execute(
            conn,
            """
            INSERT INTO hardware_reports
                (user_id, category, brand, model, device_id, status, os_version,
                 kernel_version, linked_issue, notes, official_verified, verify_count)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1)
            """,
            (admin_user_id, cat, brand, model, dev_id, st, os_v, kern, issue_num, notes, verified),
            commit=False,
        )
    conn.commit()


def list_reports(
    conn,
    *,
    category: str = "",
    brand: str = "",
    status: str = "",
    q: str = "",
) -> list[dict]:
    where = ["1=1"]
    params: list = []
    if category:
        where.append("h.category = %s")
        params.append(category)
    if brand:
        where.append("h.brand = %s")
        params.append(brand)
    if status:
        where.append("h.status = %s")
        params.append(status)
    if q:
        where.append("(h.brand ILIKE %s OR h.model ILIKE %s OR h.device_id ILIKE %s OR h.notes ILIKE %s)")
        like = f"%{q}%"
        params.extend([like, like, like, like])

    return db.query(
        conn,
        f"""
        SELECT h.*, u.username AS reporter_name
          FROM hardware_reports h
          LEFT JOIN repo_users u ON u.user_id = h.user_id
         WHERE {' AND '.join(where)}
         ORDER BY h.official_verified DESC, h.verify_count DESC, h.updated_at DESC
        """,
        tuple(params),
    )


def get_counts(conn) -> dict:
    row = db.query_one(
        conn,
        """
        SELECT COUNT(*) AS total,
               COUNT(*) FILTER (WHERE status = 'works') AS works,
               COUNT(*) FILTER (WHERE status = 'partial') AS partial,
               COUNT(*) FILTER (WHERE status = 'broken') AS broken,
               COUNT(*) FILTER (WHERE official_verified) AS verified
          FROM hardware_reports
        """,
    ) or {}
    return {k: int(row.get(k) or 0) for k in ("total", "works", "partial", "broken", "verified")}


def list_brands(conn) -> list[str]:
    rows = db.query(conn, "SELECT DISTINCT brand FROM hardware_reports ORDER BY brand ASC")
    return [r["brand"] for r in rows]


def create_report(
    conn,
    user: dict,
    *,
    category: str,
    brand: str,
    model: str,
    device_id: str = "",
    status: str = "works",
    os_version: str = "2026.4-RC1",
    kernel_version: str = "",
    linked_issue: Optional[int] = None,
    notes: str = "",
) -> int:
    if not user:
        raise HardwareError("Sign in to submit a hardware report.")
    if category not in CATEGORIES:
        raise HardwareError("Invalid hardware category.")
    if status not in STATUSES:
        raise HardwareError("Invalid status.")
    clean_brand = brand.strip()[:80]
    clean_model = model.strip()[:160]
    if not clean_brand or not clean_model:
        raise HardwareError("Brand and Model are required.")

    rid = db.query_scalar(
        conn,
        """
        INSERT INTO hardware_reports
            (user_id, category, brand, model, device_id, status, os_version,
             kernel_version, linked_issue, notes, official_verified, verify_count)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1)
        RETURNING report_id
        """,
        (
            user["user_id"],
            category,
            clean_brand,
            clean_model,
            device_id.strip()[:64],
            status,
            (os_version or "2026.4-RC1").strip()[:64],
            kernel_version.strip()[:64],
            linked_issue,
            notes.strip()[:2000],
            user["role"] in ("zeus", "olympian"),
        ),
    )
    conn.commit()
    return rid


def verify_report(conn, user: dict, report_id: int) -> None:
    if not user:
        raise HardwareError("Sign in to verify hardware.")
    exists = db.query_scalar(conn, "SELECT 1 FROM hardware_reports WHERE report_id = %s", (report_id,))
    if not exists:
        raise HardwareError("Hardware report not found.")
    already = db.query_scalar(
        conn,
        "SELECT 1 FROM hardware_verifications WHERE report_id = %s AND user_id = %s",
        (report_id, user["user_id"]),
    )
    if not already:
        db.execute(
            conn,
            "INSERT INTO hardware_verifications (report_id, user_id) VALUES (%s, %s)",
            (report_id, user["user_id"]),
            commit=False,
        )
        db.execute(
            conn,
            "UPDATE hardware_reports SET verify_count = verify_count + 1, updated_at = NOW() WHERE report_id = %s",
            (report_id,),
            commit=False,
        )
    if user["role"] in ("zeus", "olympian"):
        db.execute(
            conn,
            "UPDATE hardware_reports SET official_verified = TRUE, updated_at = NOW() WHERE report_id = %s",
            (report_id,),
            commit=False,
        )
    conn.commit()
