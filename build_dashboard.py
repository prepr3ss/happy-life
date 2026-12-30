#!/usr/bin/env python3
"""Build the Insurance Lead Scoring dashboard from the Google Forms Excel export."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import sys
import time
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

import openpyxl

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = BASE_DIR / "config.json"
DEFAULT_OUTPUT = BASE_DIR / "dashboard.html"
DATA_DIR = BASE_DIR / "data"
WEB_DIR = BASE_DIR / "web"
ASSETS_DIR = BASE_DIR / "assets"

SHEET_PRIORITY = [
    "Form Responses 3",
    "Form Responses 4",
    "Form Responses 2",
    "Form Responses 1",
]

PRODUCT_MAP = {
    "KESEHATAN": "Health",
    "JIWA": "Life",
    "SAKIT KRITIS": "Critical Illness",
    "PENDIDIKAN": "Education",
    "WARISAN": "Legacy",
    "PENSIUN": "Pension",
    "PERJALANAN": "Travel",
}

PRODUCT_ORDER = [
    "Health",
    "Life",
    "Critical Illness",
    "Education",
    "Pension",
    "Legacy",
    "Travel",
    "Other",
]

COVERAGE_MAP = {
    "PRIBADI": "Pribadi",
    "KELUARGA": "Keluarga",
    "ORANG TUA": "Orang Tua",
}

COVERAGE_ORDER = ["Pribadi", "Keluarga", "Orang Tua", "Unknown"]

OCCUPATION_ORDER = [
    "Karyawan Swasta",
    "Wiraswasta/Pengusaha",
    "Ibu Rumah Tangga",
    "PNS/TNI/Polri",
    "Profesional",
    "Pelajar/Mahasiswa",
    "Freelance/Kontrak",
    "Pensiunan",
    "Belum Bekerja",
    "Lainnya",
    "Unknown",
]

AGE_BUCKETS = ["0-17", "18-25", "26-35", "36-45", "46-55", "56+", "Unknown"]

STATUS_ORDER = ["Hot", "Warm", "Cold"]

SLOT_SPECS = [
    {
        "slot": 0,
        "name": "Nama Lengkap",
        "budget": "Budget Premi / Bulan",
        "smoking": "MEROKOK",
        "history": "Riwayat Penyakit",
        "age": "Usia",
        "job": "Pekerjaan",
    },
    {
        "slot": 1,
        "name": "Nama Lengkap 2",
        "budget": "Budget Premi / Bulan 2",
        "smoking": "Merokok",
        "history": "Riwayat Penyakit 2",
        "age": "Usia 2",
        "job": None,
    },
    {
        "slot": 2,
        "name": "Nama Lengkap 3",
        "budget": "Budget Premi / Bulan 3",
        "smoking": "Merokok 2",
        "history": "Riwayat Penyakit 3",
        "age": "Usia 3",
        "job": None,
    },
    {
        "slot": 3,
        "name": "Nama Lengkap 4",
        "budget": "Budget Premi / Bulan 4",
        "smoking": "Merokok 3",
        "history": "Riwayat Penyakit 4",
        "age": "Usia 4",
        "job": None,
    },
    {
        "slot": 4,
        "name": "Nama Lengkap 5",
        "budget": "Budget Premi / Bulan 5",
        "smoking": "MEROKOK 2",
        "history": "Riwayat Penyakit 5",
        "age": "Usia 5",
        "job": "Pekerjaan 2",
    },
    {
        "slot": 5,
        "name": "Nama Lengkap 6",
        "budget": "Budget Premi / Bulan 6",
        "smoking": "MEROKOK 3",
        "history": "Riwayat Penyakit 6",
        "age": "Usia 6",
        "job": "Pekerjaan 3",
    },
]

INVALID_PERSON_NAMES = {
    "",
    "-",
    ".",
    "o",
    "0",
    "0.0",
    "tidak",
    "tidak ada",
    "tidak adaf",
    "belum ada",
    "belom ada",
    "tanpa nama",
    "na",
    "n/a",
    "none",
}

WORD_BUDGETS = {
    "tiga ratus ribu": 300_000,
    "dua ratus ribu": 200_000,
    "lima ratus ribu": 500_000,
    "satu juta": 1_000_000,
    "dua juta": 2_000_000,
    "tiga juta": 3_000_000,
    "lima juta": 5_000_000,
}

JUNK_BUDGETS = {
    "",
    "-",
    ".",
    "0",
    "0.0",
    "tidak ada",
    "tidak",
    "tidak adaf",
    "bulanan",
    "bulan",
    "menyesuaikan",
    "sesuaikan",
    "di sesuaikan",
    "sesusikan",
    "sesuai",
    "?",
    "belum tau",
    "belum tahu",
    "na",
    "o",
    "hitungkan",
    "flexibel",
    "minimal",
    "pertimbangan",
    "standar",
    "relatif",
    "tidak tau",
    "…",
    ".....",
    "....",
    "ratusan ribu",
}

DISEASE_RE = re.compile(
    r"("
    r"asma|diabet|gula darah|hipertensi|darah tinggi|darah rendah|jantung|"
    r"kolesterol|asam urat|maag|magh|asam lambung|lambung|gerd|tipes|tifus|"
    r"kanker|stroke|ginjal|hati|liver|hepatitis|tbc|paru|epilepsi|kejang|"
    r"autis|speech|delay|alergi|sinus|amandel|tyroid|tiroid|kista|miom|"
    r"hernia|hnp|saraf|depresi|anxiety|autoimun|auto imun|lupus|thalasemia|"
    r"hemofilia|vertigo|migrain|opname|operasi|polip|wasir|ambeien|batu|"
    r"sesak|batuk|pilek|flu|demam|muntah|diare|sembelit|mata|telinga|"
    r"hidung|gigi|kulit|patah|retak|cedera|tumor|benjolan|infeksi|radang|"
    r"bronkitis|broncho|pneumonia|covid|hiv|aids|anemia|obesitas|kelainan|"
    r"disabilitas|buta|tuli|lumpuh|katarak|glaukoma|rabun|minus|silinder|"
    r"adhd|down syndrome|cerebral palsy|laringomalasia|gangguan|sindrom|"
    r"virus|bakteri|parasit|cacing|ispa|kecelakaan|fraktur|keseleo|luka|"
    r"bakar|jatuh|pingsan|step|dbd|malaria|tifoid|muntaber|eksim|"
    r"usus buntu|ambien"
    r")",
    re.I,
)

HEALTHY_RE = re.compile(
    r"^("
    r"tidak(\s*ada|\s*ad)?|tudak ada|tdk ada|tdk|gak ada|ga ada|nggak ada|"
    r"ngga ada|enggak ada|belum ada|belum pernah|belum diketahui|nihil|none|"
    r"n/?a|no|normal|sehat|baik|aman|oke?|tidak ada penyakit|tidak ada keluhan|"
    r"tidak ada masalah|tidak ada kelainan|tidak ada gejala|tidak ada kondisi|"
    r"tidak ada riwayat( penyakit)?|saat ini tidak ada|saat ini tidak|"
    r"tidak pernah( sakit)?|tidak memiliki( penyakit)?|tidak sakit|"
    r"tidak ada gangguan|0(\.0)?|-|\.|…"
    r")$",
    re.I,
)

MISSING_HEALTH_RE = re.compile(r"^(belum diketahui|belum tau|tidak tau|\?)$", re.I)


def clean_cell(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def load_sheet(ws: Any) -> tuple[list[str], list[tuple[Any, ...]]]:
    rows = list(ws.iter_rows(values_only=True))
    header_index = None
    for index, row in enumerate(rows):
        if any(clean_cell(cell) for cell in row):
            header_index = index
            break
    if header_index is None:
        return [], []

    headers = dedupe_headers(clean_cell(cell) for cell in rows[header_index])
    data: list[tuple[Any, ...]] = []
    for row in rows[header_index + 1 :]:
        if any(clean_cell(cell) for cell in row):
            data.append(row)
    return headers, data


def dedupe_headers(headers: Iterable[str]) -> list[str]:
    counts: Counter[str] = Counter()
    result: list[str] = []
    for header in headers:
        if not header:
            result.append(header)
            continue
        counts[header] += 1
        if counts[header] == 1:
            result.append(header)
        else:
            result.append(f"{header} {counts[header]}")
    return result


def build_index(headers: Iterable[str]) -> dict[str, int]:
    index: dict[str, int] = {}
    for position, header in enumerate(headers):
        if header and header not in index:
            index[header] = position
    return index


def get_value(row: tuple[Any, ...], index: dict[str, int], name: str | None) -> Any:
    if not name:
        return None
    position = index.get(name)
    if position is None or position >= len(row):
        return None
    return row[position]


def normalize_name(value: Any) -> str:
    return re.sub(r"[^a-z0-9 ]", "", clean_cell(value).lower()).strip()


def record_key(timestamp: Any, phone: Any, name: Any) -> str:
    source = f"{clean_cell(timestamp)}|{clean_cell(phone)}|{normalize_name(name)}"
    return hashlib.sha1(source.encode("utf-8")).hexdigest()[:16]


def is_valid_person_name(value: Any) -> bool:
    key = normalize_name(value)
    if not key or key in INVALID_PERSON_NAMES:
        return False
    return bool(re.search(r"[a-z]", key))


def normalize_phone(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        if isinstance(value, float) and math.isnan(value):
            return ""
        raw = str(int(value))
        international = False
    else:
        raw = clean_cell(value)
        raw = re.sub(r"^(\d+)\.0$", r"\1", raw)
        international = raw.startswith(("+", "±", "00"))

    compact = re.sub(r"[\s\-().]", "", raw)
    if international:
        match = re.search(r"\+?\d{9,15}", compact)
        if match:
            compact = match.group(0)
    elif re.search(r"[^\d+\s\-().]", raw):
        match = re.search(r"(?:\+?62|0)?8\d{8,12}", compact)
        if match:
            compact = match.group(0)

    digits = re.sub(r"\D", "", compact)
    if not digits:
        return ""
    if international:
        if digits.startswith("00"):
            digits = digits[2:]
        if digits.startswith("62"):
            return "0" + digits[2:]
        return digits
    if digits.startswith("62"):
        return "0" + digits[2:]
    if digits.startswith("8"):
        return "0" + digits
    return digits


def phone_type(value: Any) -> str:
    phone = normalize_phone(value)
    if phone.startswith("08"):
        return "mobile"
    if phone.startswith("0"):
        return "landline"
    return "international"


def is_valid_phone(value: Any) -> bool:
    phone = normalize_phone(value)
    if not phone:
        return False
    if phone.startswith("08"):
        return bool(re.fullmatch(r"08\d{8,12}", phone)) and len(set(phone[2:])) > 1
    if phone.startswith("0"):
        return bool(re.fullmatch(r"0[2-7]\d{7,12}", phone)) and len(set(phone[1:])) > 1
    return bool(re.fullmatch(r"[1-9]\d{8,14}", phone)) and len(set(phone)) > 1


def parse_age_years(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        if math.isnan(float(value)):
            return None
        return float(value)
    text = clean_cell(value).lower()
    match = re.search(r"(\d+(?:[.,]\d+)?)", text)
    if not match:
        return None
    number = float(match.group(1).replace(",", "."))
    if "bulan" in text:
        return number / 12
    return number


def age_bucket(age: float | None) -> str:
    if age is None:
        return "Unknown"
    if age < 18:
        return "0-17"
    if age <= 25:
        return "18-25"
    if age <= 35:
        return "26-35"
    if age <= 45:
        return "36-45"
    if age <= 55:
        return "46-55"
    return "56+"


def classify_smoking(value: Any) -> str:
    text = clean_cell(value).lower()
    if text in {"", "-", "."}:
        return "unknown"
    if re.search(r"\bya\b|merokok|rokok|perokok|yes", text):
        return "smoker"
    if re.search(r"tidak|tdk|no|bukan|gak|ngga", text):
        return "non_smoker"
    return "unknown"


def classify_history(value: Any) -> str:
    text = re.sub(r"[.,;:]+", " ", clean_cell(value).lower())
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return "unknown"
    if MISSING_HEALTH_RE.match(text):
        return "unknown"
    if DISEASE_RE.search(text):
        return "has_history"
    if HEALTHY_RE.match(text):
        return "healthy"
    if text in JUNK_BUDGETS:
        return "unknown"
    return "has_history"


def normalize_occupation(value: Any) -> str:
    text = clean_cell(value).lower()
    if text in {"", "-", ".", "o"}:
        return "Unknown"

    def has(*words: str) -> bool:
        return any(re.search(r"\b" + re.escape(word) + r"\b", text) for word in words)

    if has("pensiun", "pensiunan", "purnawirawan"):
        return "Pensiunan"
    if has("belum bekerja", "tidak bekerja", "tidak kerja", "nganggur", "pengangguran", "belum kerja"):
        return "Belum Bekerja"
    if has("pelajar", "siswa", "mahasiswa", "mahasiswi", "student", "murid"):
        return "Pelajar/Mahasiswa"
    if has("ibu rumah tangga", "irt", "rumah tangga", "housewife", "mengurus rumah"):
        return "Ibu Rumah Tangga"
    if has("pns", "asn", "tni", "polri", "polisi", "tentara", "pemerintah", "aparatur"):
        return "PNS/TNI/Polri"
    if has(
        "dokter",
        "perawat",
        "bidan",
        "apoteker",
        "guru",
        "dosen",
        "pengacara",
        "lawyer",
        "akuntan",
        "konsultan",
        "arsitek",
        "engineer",
        "insinyur",
        "programmer",
        "developer",
        "it",
        "analis",
        "auditor",
        "notaris",
        "psikolog",
        "fisioterapis",
        "terapis",
        "nutrisionis",
        "dietisien",
    ):
        return "Profesional"
    if has(
        "wiraswasta",
        "wirausaha",
        "pengusaha",
        "owner",
        "bisnis",
        "dagang",
        "pedagang",
        "umkm",
        "toko",
        "usaha",
        "enterpreneur",
        "entrepreneur",
    ):
        return "Wiraswasta/Pengusaha"
    if has("freelance", "freelancer", "kontrak", "honorer", "paruh waktu", "part time", "ojol", "driver", "kurir", "supir", "sopir"):
        return "Freelance/Kontrak"
    if has(
        "buruh",
        "pabrik",
        "prt",
        "pembantu",
        "cleaning",
        "security",
        "satpam",
        "petani",
        "nelayan",
        "tukang",
        "kuli",
        "montir",
        "barista",
        "pelayan",
        "kasir",
        "resepsionis",
        "admin",
        "staff",
        "staf",
        "karyawan",
        "pegawai",
        "swasta",
    ):
        return "Karyawan Swasta"
    return "Lainnya"


def normalize_product(value: Any) -> str:
    text = clean_cell(value).upper()
    if not text:
        return "Other"
    return PRODUCT_MAP.get(text, "Other")


def normalize_coverage(value: Any) -> str:
    text = clean_cell(value).upper()
    if not text:
        return "Unknown"
    return COVERAGE_MAP.get(text, "Unknown")


def clean_number(text: str) -> tuple[float, bool]:
    text = text.strip().strip(".,")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+\.\d{4}", text) and text.endswith("0"):
        text = text[:-1]
    if re.fullmatch(r"\d+\.\d{4}", text) and text.endswith("0"):
        text = text[:-1]
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+[,.]\d{1,2}", text):
        text = re.sub(r"[,.]\d{1,2}$", "", text)
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", text):
        return float(text.replace(".", "")), True
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+", text):
        return float(text.replace(",", "")), True
    if re.fullmatch(r"\d+[.,]\d{1,2}", text):
        return float(text.replace(",", ".")), False
    if re.fullmatch(r"\d+", text):
        return float(text), False
    return float(re.sub(r"[.,]", "", text) or 0), False


def parse_money(value: Any) -> tuple[int | None, int | None, int | None]:
    if value is None:
        return None, None, None
    if isinstance(value, (int, float)):
        number = float(value)
        if math.isnan(number) or number <= 0:
            return None, None, None
        amount = round(number * 1000) if number < 10000 else round(number)
        return amount, amount, amount

    text = clean_cell(value).lower()
    if text in JUNK_BUDGETS:
        return None, None, None
    if text in WORD_BUDGETS:
        amount = WORD_BUDGETS[text]
        return amount, amount, amount

    annual = bool(re.search(r"(per\s*tahun|pertahun|/\s*thn|thn|tahun|annual)", text))
    text = re.sub(r"(per\s*bulan|perbulan|/\s*bulan|bulanan|bulan)", "", text)
    text = text.replace("rp", "").replace("idr", "").replace("rupiah", "").strip()
    if text in JUNK_BUDGETS:
        return None, None, None

    parts = [part for part in re.split(r"\s*(?:-|–|s\.d\.?|sampai|hingga)\s*", text) if part]
    values: list[list[float | int | None]] = []
    for part in parts[:2]:
        match = re.search(r"\d[\d.,]*\d|\d", part)
        if not match:
            continue
        number, thousand_sep = clean_number(match.group(0))
        if thousand_sep and number >= 1_000_000:
            unit: int | None = 1
        elif thousand_sep and re.search(r"(jt|juta)", part) and number >= 1000:
            unit = 1_000
        elif re.search(r"(jt|juta|mio|million)", part):
            unit = 1_000_000
        elif re.search(r"(rb|ribu|k\b)", part):
            unit = 1_000
        elif thousand_sep or number >= 1000:
            unit = 1
        else:
            unit = None
        values.append([number, unit])

    if not values:
        return None, None, None

    if len(values) == 1:
        number, unit = values[0]
        if unit is None:
            unit = 1_000_000 if number <= 10 else 1_000
        amount = number * unit
        low = high = amount
    else:
        (number1, unit1), (number2, unit2) = values[0], values[1]
        if unit1 is None and unit2 is None:
            unit = 1_000_000 if max(number1, number2) <= 10 else 1_000
            unit1 = unit2 = unit
        elif unit1 is None:
            unit1 = next((candidate for candidate in (1_000_000, 1_000, 1) if number1 * candidate <= number2 * unit2), 1_000)
        elif unit2 is None:
            unit2 = next((candidate for candidate in (1_000_000, 1_000, 1) if number1 * unit1 <= number2 * candidate), 1_000)
        amount1 = number1 * unit1
        amount2 = number2 * unit2
        if amount1 > amount2:
            amount1, amount2 = amount2, amount1
        low, high = amount1, amount2
        amount = (amount1 + amount2) / 2

    if annual:
        amount /= 12
        low /= 12
        high /= 12
    if amount <= 0:
        return None, None, None
    return round(amount), round(low), round(high)


def load_config(path: Path) -> dict[str, Any]:
    defaults = {
        "warm_min": 500_000,
        "hot_min": 1_000_000,
        "outlier_cap": 20_000_000,
        "risk_scope": "household",
        "budget_mode": "midpoint",
        "dedupe_phone": False,
        "hot_requires_healthy": True,
        "cap_outliers": True,
    }
    if path.exists():
        with path.open("r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        if isinstance(loaded, dict):
            defaults.update(loaded)
    return defaults


def parse_datetime_value(value: Any, date_order: str = "dmy") -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, (int, float)):
        number = float(value)
        if not math.isnan(number) and 20000 <= number <= 80000:
            return datetime(1899, 12, 30) + timedelta(days=number)

    text = clean_cell(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        number = float(text)
        if 20000 <= number <= 80000:
            return datetime(1899, 12, 30) + timedelta(days=number)

    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        pass

    iso_formats = [
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
    ]
    day_first_formats = [
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d-%m-%Y",
    ]
    month_first_formats = [
        "%m/%d/%Y %H:%M:%S",
        "%m/%d/%Y %H:%M",
        "%m/%d/%Y",
        "%m-%d-%Y %H:%M:%S",
        "%m-%d-%Y %H:%M",
        "%m-%d-%Y",
    ]
    formats = day_first_formats + month_first_formats
    if date_order == "mdy":
        formats = month_first_formats + day_first_formats
    for fmt in iso_formats + formats:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def date_string(value: Any, date_order: str = "dmy") -> str:
    parsed = parse_datetime_value(value, date_order)
    return parsed.strftime("%Y-%m-%d") if parsed else ""


def timestamp_string(value: Any, date_order: str = "dmy") -> str:
    parsed = parse_datetime_value(value, date_order)
    if parsed:
        return parsed.strftime("%Y-%m-%d %H:%M")
    return clean_cell(value)


def budget_for_mode(row: dict[str, Any], mode: str) -> int | None:
    if mode == "low":
        return row.get("budget_low_total") or row.get("budget_total")
    if mode == "high":
        return row.get("budget_high_total") or row.get("budget_total")
    return row.get("budget_total")


def risk_for_row(row: dict[str, Any], scope: str) -> tuple[bool, bool, bool]:
    if scope == "primary":
        return (
            bool(row.get("primary_health_known")),
            row.get("primary_smoker") == "smoker",
            row.get("primary_history") == "has_history",
        )
    return (
        bool(row.get("health_known")),
        bool(row.get("smoker_any")),
        bool(row.get("history_any")),
    )


def score_row(row: dict[str, Any], config: dict[str, Any]) -> tuple[str, str]:
    budget = budget_for_mode(row, config.get("budget_mode", "midpoint"))
    missing = []
    if not row.get("name"):
        missing.append("name")
    if not row.get("phone_valid"):
        missing.append("valid phone")
    if not (row.get("product") or row.get("product_raw")):
        missing.append("insurance type")
    if budget is None:
        missing.append("budget")
    if missing:
        return "Cold", "Incomplete: missing " + ", ".join(missing)

    known, smoker, history = risk_for_row(row, config.get("risk_scope", "household"))
    healthy = known and not smoker and not history
    hot_min = int(config.get("hot_min", 1_000_000))
    warm_min = int(config.get("warm_min", 500_000))
    requires_healthy = bool(config.get("hot_requires_healthy", True))

    if budget >= hot_min and (healthy or not requires_healthy):
        if requires_healthy:
            return "Hot", "High budget; healthy; non-smoker; valid phone"
        return "Hot", "High budget; valid phone"

    if budget >= warm_min:
        if budget >= hot_min and (smoker or history):
            return "Warm", "High budget but smoker/medical history"
        if not known:
            return "Warm", "Budget qualifies; health data needs verification"
        return "Warm", "Medium budget"

    if not known:
        return "Cold", "Low budget; health data unknown"
    return "Cold", "Low budget"


def build_persons(row: tuple[Any, ...], index: dict[str, int]) -> list[dict[str, Any]]:
    persons: list[dict[str, Any]] = []
    for spec in SLOT_SPECS:
        raw_name = get_value(row, index, spec["name"])
        if not is_valid_person_name(raw_name):
            continue
        budget_mid, budget_low, budget_high = parse_money(get_value(row, index, spec["budget"]))
        persons.append(
            {
                "slot": spec["slot"],
                "name": clean_cell(raw_name),
                "name_key": normalize_name(raw_name),
                "budget": budget_mid,
                "budget_low": budget_low,
                "budget_high": budget_high,
                "budget_raw": clean_cell(get_value(row, index, spec["budget"])),
                "smoking": classify_smoking(get_value(row, index, spec["smoking"])),
                "history": classify_history(get_value(row, index, spec["history"])),
                "age": parse_age_years(get_value(row, index, spec["age"])),
                "job": clean_cell(get_value(row, index, spec["job"])) if spec["job"] else "",
            }
        )

    unique: list[dict[str, Any]] = []
    seen: dict[str, dict[str, Any]] = {}
    for person in persons:
        key = person["name_key"]
        if key in seen:
            existing = seen[key]
            for field in ("budget", "budget_low", "budget_high", "job"):
                if existing.get(field) in (None, "") and person.get(field) not in (None, ""):
                    existing[field] = person[field]
            for field in ("smoking", "history"):
                if existing.get(field) == "unknown" and person.get(field) != "unknown":
                    existing[field] = person[field]
            if existing.get("age") is None and person.get("age") is not None:
                existing["age"] = person["age"]
            if not existing.get("budget_raw") and person.get("budget_raw"):
                existing["budget_raw"] = person["budget_raw"]
            continue
        seen[key] = person
        unique.append(person)
    return unique


def select_primary(persons: list[dict[str, Any]], main_name: Any) -> dict[str, Any] | None:
    if not persons:
        return None
    main_person = next((person for person in persons if person["slot"] == 0), None)
    if main_person and is_valid_person_name(main_name):
        return main_person
    with_age = [person for person in persons if person["age"] is not None]
    if with_age:
        return max(with_age, key=lambda person: person["age"])
    return persons[0]


def build_records(workbook: Any, date_order: str = "dmy") -> tuple[list[dict[str, Any]], Counter]:
    seen_timestamps: set[str] = set()
    records: list[dict[str, Any]] = []
    sheets: Counter = Counter()
    sheet_names = [name for name in SHEET_PRIORITY if name in workbook.sheetnames]
    sheet_names.extend(name for name in workbook.sheetnames if name not in sheet_names)

    for sheet_name in sheet_names:
        ws = workbook[sheet_name]
        headers, data = load_sheet(ws)
        if not headers:
            continue
        index = build_index(headers)
        added = 0
        for row_number, row in enumerate(data, start=2):
            timestamp_value = get_value(row, index, "Timestamp")
            parsed_timestamp = parse_datetime_value(timestamp_value, date_order)
            timestamp_key = (
                parsed_timestamp.isoformat()
                if parsed_timestamp
                else (repr(timestamp_value) if timestamp_value is not None else "")
            )
            if not timestamp_key:
                timestamp_key = f"{sheet_name}:{row_number}"
            if timestamp_key in seen_timestamps:
                continue
            seen_timestamps.add(timestamp_key)

            persons = build_persons(row, index)
            main_name = get_value(row, index, "Nama Lengkap")
            fallback_used = False
            if not persons:
                main_budget, main_budget_low, main_budget_high = parse_money(
                    get_value(row, index, "Budget Premi / Bulan")
                )
                main_smoking = classify_smoking(get_value(row, index, "MEROKOK"))
                main_history = classify_history(get_value(row, index, "Riwayat Penyakit"))
                main_age = parse_age_years(get_value(row, index, "Usia"))
                main_job = clean_cell(get_value(row, index, "Pekerjaan"))
                main_phone = get_value(row, index, "No HP / WA")
                if main_budget is not None or clean_cell(main_name) or is_valid_phone(main_phone):
                    persons = [
                        {
                            "slot": 0,
                            "name": clean_cell(main_name) if is_valid_person_name(main_name) else "",
                            "name_key": normalize_name(main_name),
                            "budget": main_budget,
                            "budget_low": main_budget_low,
                            "budget_high": main_budget_high,
                            "budget_raw": clean_cell(get_value(row, index, "Budget Premi / Bulan")),
                            "smoking": main_smoking,
                            "history": main_history,
                            "age": main_age,
                            "job": main_job,
                        }
                    ]
                    fallback_used = True
            primary = select_primary(persons, main_name)
            main_person = next((person for person in persons if person["slot"] == 0), None)
            member_only = bool(persons) and not fallback_used and (
                main_person is None or not is_valid_person_name(main_name)
            )

            budgets = [person["budget"] for person in persons if person["budget"] is not None]
            budgets_low = [person["budget_low"] for person in persons if person["budget_low"] is not None]
            budgets_high = [person["budget_high"] for person in persons if person["budget_high"] is not None]
            budget_total = sum(budgets) if budgets else None
            budget_low_total = sum(budgets_low) if budgets_low else None
            budget_high_total = sum(budgets_high) if budgets_high else None

            smoker_any = any(person["smoking"] == "smoker" for person in persons)
            history_any = any(person["history"] == "has_history" for person in persons)
            health_known = any(person["smoking"] != "unknown" or person["history"] != "unknown" for person in persons)

            primary_smoker = primary["smoking"] if primary else "unknown"
            primary_history = primary["history"] if primary else "unknown"
            primary_health_known = bool(primary and (primary["smoking"] != "unknown" or primary["history"] != "unknown"))
            primary_age = primary["age"] if primary else None
            if primary_age is None:
                ages = [person["age"] for person in persons if person["age"] is not None]
                primary_age = max(ages) if ages else None

            primary_job = ""
            if primary and primary["job"]:
                primary_job = primary["job"]
            else:
                jobs = [person["job"] for person in persons if person["job"]]
                primary_job = jobs[0] if jobs else ""

            raw_product = clean_cell(get_value(row, index, "JENIS ASURANSI"))
            raw_coverage = clean_cell(get_value(row, index, "Asuransi"))
            raw_phone = clean_cell(get_value(row, index, "No HP / WA"))
            phone = normalize_phone(raw_phone)
            phone_valid = is_valid_phone(raw_phone)
            name = primary["name"] if primary else clean_cell(main_name)

            record = {
                "id": f"R{len(records) + 1:05d}",
                "key": record_key(
                    parsed_timestamp.isoformat() if parsed_timestamp else timestamp_key,
                    phone,
                    name,
                ),
                "source_sheet": sheet_name,
                "source_row": row_number,
                "timestamp": timestamp_string(timestamp_value, date_order),
                "response_date": date_string(timestamp_value, date_order),
                "name": name,
                "email": clean_cell(get_value(row, index, "Email")),
                "phone": phone,
                "phone_raw": raw_phone,
                "phone_valid": phone_valid,
                "phone_type": phone_type(raw_phone),
                "product": normalize_product(raw_product),
                "product_raw": raw_product,
                "coverage": normalize_coverage(raw_coverage),
                "coverage_raw": raw_coverage,
                "persons_count": len(persons),
                "member_only": member_only,
                "budget_total": budget_total,
                "budget_low_total": budget_low_total,
                "budget_high_total": budget_high_total,
                "budget_primary": primary["budget"] if primary else None,
                "budget_raw": [person["budget_raw"] for person in persons if person["budget_raw"]],
                "smoker_any": smoker_any,
                "history_any": history_any,
                "health_known": health_known,
                "primary_smoker": primary_smoker,
                "primary_history": primary_history,
                "primary_health_known": primary_health_known,
                "age": primary_age,
                "age_bucket": age_bucket(primary_age),
                "occupation": normalize_occupation(primary_job),
                "occupation_raw": primary_job,
                "persons": [
                    {
                        "slot": person["slot"],
                        "name": person["name"],
                        "age": person["age"],
                        "smoking": person["smoking"],
                        "history": person["history"],
                        "budget": person["budget"],
                        "budget_low": person["budget_low"],
                        "budget_high": person["budget_high"],
                        "budget_raw": person["budget_raw"],
                        "job": person["job"],
                    }
                    for person in persons
                ],
            }
            records.append(record)
            added += 1
        sheets[sheet_name] += added
    return records, sheets


def add_quality_flags(records: list[dict[str, Any]], config: dict[str, Any]) -> Counter:
    phone_counts = Counter(record["phone"] for record in records if record["phone"])
    outlier_cap = int(config.get("outlier_cap", 20_000_000))
    metrics: Counter = Counter()
    for record in records:
        flags: list[str] = []
        if not record["name"]:
            flags.append("missing_name")
            metrics["missing_name"] += 1
        if not record["phone_valid"]:
            flags.append("invalid_phone")
            metrics["invalid_phone"] += 1
        if not record["product_raw"]:
            flags.append("missing_product")
            metrics["missing_product"] += 1
        if record["budget_total"] is None:
            flags.append("missing_budget")
            metrics["missing_budget"] += 1
        if record["budget_total"] is not None and record["budget_total"] > outlier_cap:
            flags.append("outlier_budget")
            metrics["outlier_budget"] += 1
        if not record["health_known"]:
            flags.append("health_unknown")
            metrics["health_unknown"] += 1
        if record["persons_count"] > 1:
            flags.append("multi_person")
            metrics["multi_person"] += 1
        if record["member_only"]:
            flags.append("member_only_applicant")
            metrics["member_only_applicant"] += 1
        if record["phone"] and phone_counts[record["phone"]] > 1:
            flags.append("duplicate_phone")
            metrics["duplicate_phone"] += 1
        if record["budget_low_total"] is not None and record["budget_high_total"] is not None:
            if record["budget_low_total"] != record["budget_high_total"]:
                flags.append("range_budget")
                metrics["range_budget"] += 1
        record["duplicate_phone"] = bool(record["phone"] and phone_counts[record["phone"]] > 1)
        record["outlier"] = record["budget_total"] is not None and record["budget_total"] > outlier_cap
        record["flags"] = flags
    metrics["duplicate_phone_groups"] = sum(1 for count in phone_counts.values() if count > 1)
    metrics["duplicate_phone_extra_rows"] = sum(count - 1 for count in phone_counts.values() if count > 1)
    metrics["unique_phones"] = len(phone_counts)
    return metrics


def enrich_scores(records: list[dict[str, Any]], config: dict[str, Any]) -> Counter:
    statuses: Counter = Counter()
    for record in records:
        status, reason = score_row(record, config)
        record["default_status"] = status
        record["default_reason"] = reason
        statuses[status] += 1
    return statuses


def potential_sum(records: list[dict[str, Any]], config: dict[str, Any], cap: bool) -> int:
    total = 0
    limit = int(config.get("outlier_cap", 20_000_000))
    for record in records:
        value = budget_for_mode(record, config.get("budget_mode", "midpoint"))
        if value is None:
            continue
        total += min(value, limit) if cap else value
    return total


def build_summary(records: list[dict[str, Any]], metrics: Counter, sheets: Counter, config: dict[str, Any]) -> dict[str, Any]:
    statuses = Counter(record["default_status"] for record in records)
    dates = sorted(record["response_date"] for record in records if record["response_date"])
    total = len(records)
    return {
        "total_responses": total,
        "statuses": {status: statuses.get(status, 0) for status in STATUS_ORDER},
        "status_pct": {status: round(statuses.get(status, 0) / total * 100, 1) if total else 0 for status in STATUS_ORDER},
        "potential_raw": potential_sum(records, config, cap=False),
        "potential_capped": potential_sum(records, config, cap=True),
        "hot_potential_raw": potential_sum([record for record in records if record["default_status"] == "Hot"], config, cap=False),
        "hot_potential_capped": potential_sum([record for record in records if record["default_status"] == "Hot"], config, cap=True),
        "date_min": dates[0] if dates else "",
        "date_max": dates[-1] if dates else "",
        "sheets": dict(sheets),
        "metrics": dict(metrics),
        "products": dict(Counter(record["product"] for record in records)),
        "coverages": dict(Counter(record["coverage"] for record in records)),
        "occupations": dict(Counter(record["occupation"] for record in records)),
        "age_buckets": dict(Counter(record["age_bucket"] for record in records)),
    }


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_rows: list[dict[str, Any]] = []
    for row in rows:
        safe_row: dict[str, Any] = {}
        for key, value in row.items():
            if isinstance(value, (list, tuple)):
                value = "; ".join(str(item) for item in value)
            if isinstance(value, str) and value[:1] in {"=", "+", "-", "@"}:
                value = "'" + value
            safe_row[key] = value
        safe_rows.append(safe_row)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(safe_rows)


def write_data_outputs(data: dict[str, Any], records: list[dict[str, Any]], config: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "dashboard_data.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    (DATA_DIR / "summary.json").write_text(json.dumps(data["summary"], ensure_ascii=False, indent=2), encoding="utf-8")

    response_fields = [
        "id",
        "key",
        "source_sheet",
        "source_row",
        "timestamp",
        "response_date",
        "name",
        "phone",
        "phone_valid",
        "phone_type",
        "email",
        "product",
        "product_raw",
        "coverage",
        "coverage_raw",
        "persons_count",
        "member_only",
        "budget_total",
        "budget_low_total",
        "budget_high_total",
        "budget_primary",
        "smoker_any",
        "history_any",
        "health_known",
        "primary_smoker",
        "primary_history",
        "age",
        "age_bucket",
        "occupation",
        "occupation_raw",
        "outlier",
        "duplicate_phone",
        "default_status",
        "default_reason",
        "flags",
    ]
    write_csv(DATA_DIR / "cleaned_responses.csv", records, response_fields)

    person_rows: list[dict[str, Any]] = []
    for record in records:
        for person in record["persons"]:
            person_rows.append(
                {
                    "response_id": record["id"],
                    "response_date": record["response_date"],
                    "source_sheet": record["source_sheet"],
                    "slot": person["slot"],
                    "name": person["name"],
                    "age": person["age"],
                    "smoking": person["smoking"],
                    "history": person["history"],
                    "budget": person["budget"],
                    "budget_low": person["budget_low"],
                    "budget_high": person["budget_high"],
                    "budget_raw": person["budget_raw"],
                    "job": person["job"],
                }
            )
    write_csv(
        DATA_DIR / "persons.csv",
        person_rows,
        [
            "response_id",
            "response_date",
            "source_sheet",
            "slot",
            "name",
            "age",
            "smoking",
            "history",
            "budget",
            "budget_low",
            "budget_high",
            "budget_raw",
            "job",
        ],
    )

    flagged = [record for record in records if record["flags"]]
    write_csv(DATA_DIR / "flagged_responses.csv", flagged, response_fields)

    quality_rows = [{"metric": key, "value": value} for key, value in sorted(data["summary"]["metrics"].items())]
    quality_rows.extend(
        [
            {"metric": "total_responses", "value": data["summary"]["total_responses"]},
            {"metric": "date_min", "value": data["summary"]["date_min"]},
            {"metric": "date_max", "value": data["summary"]["date_max"]},
            {"metric": "potential_raw", "value": data["summary"]["potential_raw"]},
            {"metric": "potential_capped", "value": data["summary"]["potential_capped"]},
        ]
    )
    quality_rows.extend(
        {"metric": f"status_{status.lower()}", "value": count}
        for status, count in data["summary"]["statuses"].items()
    )
    write_csv(DATA_DIR / "data_quality_report.csv", quality_rows, ["metric", "value"])


def render_dashboard(data: dict[str, Any], output_path: Path) -> None:
    template_path = WEB_DIR / "index.template.html"
    styles_path = WEB_DIR / "styles.css"
    app_path = WEB_DIR / "app.js"
    chart_path = ASSETS_DIR / "chart.umd.min.js"

    for path in (template_path, styles_path, app_path, chart_path):
        if not path.exists():
            raise FileNotFoundError(f"Missing required asset: {path}")

    template = template_path.read_text(encoding="utf-8")
    styles = styles_path.read_text(encoding="utf-8")
    app_js = app_path.read_text(encoding="utf-8").replace("</script", "<\\/script")
    chart_js = chart_path.read_text(encoding="utf-8").replace("</script", "<\\/script")
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")

    html = (
        template.replace("/*__STYLES__*/", styles)
        .replace("/*__CHART_JS__*/", chart_js)
        .replace("/*__APP_JS__*/", app_js)
        .replace("__DASHBOARD_DATA__", payload)
        .replace("__GENERATED_AT__", data["generated_at"])
    )
    temporary = output_path.with_name(output_path.name + ".tmp")
    temporary.write_text(html, encoding="utf-8")
    for attempt in range(5):
        try:
            os.replace(temporary, output_path)
            break
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.2)


def extract_sheet_id(value: Any) -> str:
    text = clean_cell(value)
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", text)
    return match.group(1) if match else text


def load_google_config(path: Path) -> dict[str, Any]:
    if path and path.exists():
        with path.open("r", encoding="utf-8") as handle:
            loaded = json.load(handle)
        if isinstance(loaded, dict):
            return loaded
    return {}


def normalize_worksheet_names(value: Any) -> list[str] | None:
    if not value:
        return None
    if isinstance(value, str):
        parts = [value]
    elif isinstance(value, list):
        parts = [str(part) for part in value]
    else:
        return None
    names: list[str] = []
    for part in parts:
        names.extend(item.strip() for item in part.split(",") if item.strip())
    return names or None


def google_spreadsheet(sheet_id: str, credentials_path: Path) -> Any:
    try:
        import gspread
        from google.oauth2.service_account import Credentials
    except ImportError as exc:
        raise RuntimeError(
            "Google Sheets support requires gspread and google-auth. "
            "Run: pip install -r requirements-google.txt"
        ) from exc

    if not credentials_path.exists():
        raise RuntimeError(f"Google service account file not found: {credentials_path}")

    scopes = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
    credentials = Credentials.from_service_account_file(str(credentials_path), scopes=scopes)
    client = gspread.authorize(credentials)
    return client.open_by_key(sheet_id)


def list_google_worksheets(sheet_id: str, credentials_path: Path) -> list[str]:
    spreadsheet = google_spreadsheet(sheet_id, credentials_path)
    return [worksheet.title for worksheet in spreadsheet.worksheets()]


def load_google_workbook(
    sheet_id: str,
    credentials_path: Path,
    worksheet_names: list[str] | None = None,
) -> Any:
    spreadsheet = google_spreadsheet(sheet_id, credentials_path)
    worksheets = spreadsheet.worksheets()
    if worksheet_names:
        wanted = set(worksheet_names)
        selected = [worksheet for worksheet in worksheets if worksheet.title in wanted]
        missing = wanted - {worksheet.title for worksheet in selected}
        if missing:
            available = ", ".join(worksheet.title for worksheet in worksheets)
            raise RuntimeError(
                f"Worksheet(s) not found: {', '.join(sorted(missing))}. Available: {available}"
            )
    else:
        selected = worksheets

    if not selected:
        raise RuntimeError("No worksheets found in the Google Sheet.")

    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    for worksheet in selected:
        values = worksheet.get_all_values(value_render_option="UNFORMATTED_VALUE")
        target = workbook.create_sheet(title=worksheet.title[:31] or "Responses")
        for row in values:
            target.append(row)
    return workbook


def find_default_input() -> Path | None:
    candidates = sorted(BASE_DIR.glob("*.xlsx"))
    return candidates[0] if candidates else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the Insurance Lead Scoring dashboard.")
    parser.add_argument(
        "--source",
        choices=["excel", "google"],
        default="excel",
        help="Read from the Excel export or directly from Google Sheets.",
    )
    parser.add_argument("--input", type=Path, default=None, help="Path to the Google Forms Excel export.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Path to write dashboard.html.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="Path to config.json.")
    parser.add_argument("--warm-min", type=int, default=None, help="Override warm threshold.")
    parser.add_argument("--hot-min", type=int, default=None, help="Override hot threshold.")
    parser.add_argument("--outlier-cap", type=int, default=None, help="Override outlier cap.")
    parser.add_argument("--sheet-id", default=None, help="Google Sheet ID for --source google.")
    parser.add_argument(
        "--worksheet",
        action="append",
        default=None,
        help="Google worksheet title. Repeat the flag or use a comma-separated list.",
    )
    parser.add_argument(
        "--google-credentials",
        type=Path,
        default=None,
        help="Path to the Google service account JSON key.",
    )
    parser.add_argument(
        "--google-config",
        type=Path,
        default=BASE_DIR / "config.google.json",
        help="Optional JSON file with sheet_id, worksheet, and credentials_file.",
    )
    parser.add_argument(
        "--list-worksheets",
        action="store_true",
        help="List Google Sheet worksheet titles and exit.",
    )
    parser.add_argument(
        "--date-order",
        choices=["dmy", "mdy"],
        default="dmy",
        help="Interpret ambiguous slash dates as day-first or month-first.",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    if args.warm_min is not None:
        config["warm_min"] = args.warm_min
    if args.hot_min is not None:
        config["hot_min"] = args.hot_min
    if args.outlier_cap is not None:
        config["outlier_cap"] = args.outlier_cap
    if not (0 < int(config["warm_min"]) < int(config["hot_min"])):
        print("ERROR: warm_min must be greater than 0 and lower than hot_min.", file=sys.stderr)
        return 1

    google_config = load_google_config(args.google_config)
    worksheet_value = (
        args.worksheet
        or google_config.get("worksheets")
        or google_config.get("worksheet")
    )
    worksheet_names = normalize_worksheet_names(worksheet_value)
    sheet_id = args.sheet_id or os.environ.get("GOOGLE_SHEET_ID") or google_config.get("sheet_id")
    if sheet_id:
        sheet_id = extract_sheet_id(sheet_id)
    credentials_value = (
        args.google_credentials
        or os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
        or google_config.get("credentials_file")
    )
    credentials_path = Path(credentials_value) if credentials_value else None
    if credentials_path and not credentials_path.is_absolute():
        credentials_path = BASE_DIR / credentials_path

    if args.list_worksheets:
        args.source = "google"

    if args.source == "google":
        if not sheet_id:
            print(
                "ERROR: Google Sheet ID is required. Use --sheet-id, GOOGLE_SHEET_ID, "
                "or config.google.json.",
                file=sys.stderr,
            )
            return 1
        if not credentials_path:
            print(
                "ERROR: Google service account file is required. Use --google-credentials, "
                "GOOGLE_APPLICATION_CREDENTIALS, or config.google.json.",
                file=sys.stderr,
            )
            return 1
        if args.list_worksheets:
            try:
                names = list_google_worksheets(sheet_id, credentials_path)
            except Exception as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                return 1
            print("Google Sheet worksheets:")
            for name in names:
                print(f"  - {name}")
            return 0
        print(f"Reading Google Sheet: {sheet_id}")
        print(f"  Worksheets: {', '.join(worksheet_names) if worksheet_names else 'all'}")
        try:
            workbook = load_google_workbook(sheet_id, credentials_path, worksheet_names)
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        source_label = "Google Sheets"
    else:
        input_path = args.input or find_default_input()
        if not input_path or not input_path.exists():
            print("ERROR: Excel input file not found. Use --input <path>.", file=sys.stderr)
            return 1
        print(f"Reading: {input_path}")
        workbook = openpyxl.load_workbook(input_path, data_only=True, read_only=True)
        source_label = input_path.name

    try:
        records, sheets = build_records(workbook, date_order=args.date_order)
    finally:
        workbook.close()

    metrics = add_quality_flags(records, config)
    statuses = enrich_scores(records, config)
    summary = build_summary(records, metrics, sheets, config)

    data = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "source_file": source_label,
        "config": config,
        "summary": summary,
        "orders": {
            "status": STATUS_ORDER,
            "product": PRODUCT_ORDER,
            "coverage": COVERAGE_ORDER,
            "occupation": OCCUPATION_ORDER,
            "age": AGE_BUCKETS,
        },
        "rows": records,
    }

    write_data_outputs(data, records, config)
    render_dashboard(data, args.output)

    print("")
    print("Build complete")
    print(f"  Responses: {summary['total_responses']}")
    print(f"  Sheets: {summary['sheets']}")
    print(f"  Status: {summary['statuses']} ({summary['status_pct']})")
    print(f"  Potential raw: Rp {summary['potential_raw']:,}")
    print(f"  Potential capped: Rp {summary['potential_capped']:,}")
    print(f"  Hot pipeline raw: Rp {summary['hot_potential_raw']:,}")
    print(f"  Hot pipeline capped: Rp {summary['hot_potential_capped']:,}")
    print(f"  Data quality: {summary['metrics']}")
    print(f"  Dashboard: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())