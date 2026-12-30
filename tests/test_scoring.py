from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_dashboard as dashboard
import serve


class MoneyParserTests(unittest.TestCase):
    def test_numeric_values_are_normalized(self) -> None:
        self.assertEqual(dashboard.parse_money(500), (500_000, 500_000, 500_000))
        self.assertEqual(dashboard.parse_money(1_500_000), (1_500_000, 1_500_000, 1_500_000))
        self.assertEqual(dashboard.parse_money(0), (None, None, None))

    def test_unit_and_range_values(self) -> None:
        self.assertEqual(dashboard.parse_money("300 ribu"), (300_000, 300_000, 300_000))
        self.assertEqual(dashboard.parse_money("500rb-1jt"), (750_000, 500_000, 1_000_000))
        self.assertEqual(dashboard.parse_money("500-1jt"), (750_000, 500_000, 1_000_000))
        self.assertEqual(dashboard.parse_money("300.000-500.000"), (400_000, 300_000, 500_000))
        self.assertEqual(dashboard.parse_money("1.500.000rb."), (1_500_000, 1_500_000, 1_500_000))
        self.assertEqual(dashboard.parse_money("300.000.00"), (300_000, 300_000, 300_000))
        self.assertEqual(dashboard.parse_money("Rp500.000,00"), (500_000, 500_000, 500_000))
        self.assertEqual(dashboard.parse_money("Tiga Ratus Ribu"), (300_000, 300_000, 300_000))

    def test_annual_values_are_converted_to_monthly(self) -> None:
        monthly, low, high = dashboard.parse_money("33.000.000/tahun")
        self.assertEqual((monthly, low, high), (2_750_000, 2_750_000, 2_750_000))
        monthly, _, _ = dashboard.parse_money("20jt/thn")
        self.assertEqual(monthly, 1_666_667)

    def test_junk_values_are_null(self) -> None:
        for value in ("-", ".", "Sesuaikan", "Bulanan", "Tidak ada", "?", "0000", "000"):
            self.assertEqual(dashboard.parse_money(value), (None, None, None), value)


class DateParsingTests(unittest.TestCase):
    def test_google_serial_date(self) -> None:
        self.assertEqual(dashboard.date_string(46000), "2025-12-09")

    def test_iso_and_dmy_dates(self) -> None:
        self.assertEqual(dashboard.date_string("2026-11-09"), "2026-11-09")
        self.assertEqual(dashboard.timestamp_string("2026-11-09 10:30:00"), "2026-11-09 10:30")
        self.assertEqual(dashboard.date_string("09/11/2026 10:30", "dmy"), "2026-11-09")
        self.assertEqual(dashboard.date_string("09/11/2026 10:30", "mdy"), "2026-09-11")

    def test_unparseable_date_is_empty(self) -> None:
        self.assertEqual(dashboard.date_string("not a date"), "")
        self.assertEqual(dashboard.timestamp_string("not a date"), "not a date")


class GoogleSheetAdapterTests(unittest.TestCase):
    class FakeWorksheet:
        def __init__(self, title: str, rows: list[list[object]]) -> None:
            self.title = title
            self._rows = rows

        def get_all_values(self, value_render_option: str | None = None) -> list[list[object]]:
            return self._rows

    class FakeSpreadsheet:
        def __init__(self, worksheets: list[object]) -> None:
            self._worksheets = worksheets

        def worksheets(self) -> list[object]:
            return self._worksheets

    def test_duplicate_headers_are_numbered(self) -> None:
        self.assertEqual(
            dashboard.dedupe_headers(
                ["Nama Lengkap", "Nama Lengkap", "MEROKOK", "Merokok", "MEROKOK", "Nama Lengkap"]
            ),
            ["Nama Lengkap", "Nama Lengkap 2", "MEROKOK", "Merokok", "MEROKOK 2", "Nama Lengkap 3"],
        )

    def test_load_sheet_numbers_duplicate_headers(self) -> None:
        workbook = dashboard.openpyxl.Workbook()
        worksheet = workbook.active
        worksheet.append(
            ["Timestamp", "Nama Lengkap", "Nama Lengkap", "Budget Premi / Bulan", "Budget Premi / Bulan"]
        )
        headers, _ = dashboard.load_sheet(worksheet)
        self.assertEqual(
            headers,
            ["Timestamp", "Nama Lengkap", "Nama Lengkap 2", "Budget Premi / Bulan", "Budget Premi / Bulan 2"],
        )
        workbook.close()

    def test_worksheet_name_normalization(self) -> None:
        self.assertEqual(
            dashboard.normalize_worksheet_names(["Form Responses 1, Form Responses 2"]),
            ["Form Responses 1", "Form Responses 2"],
        )
        self.assertIsNone(dashboard.normalize_worksheet_names(""))

    def test_sheet_id_from_url(self) -> None:
        self.assertEqual(
            dashboard.extract_sheet_id(
                "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/edit#gid=0"
            ),
            "1AbCdEfGhIjKlMnOpQrStUvWxYz",
        )
        self.assertEqual(dashboard.extract_sheet_id("1AbCdEfGhIjKlMnOpQrStUvWxYz"), "1AbCdEfGhIjKlMnOpQrStUvWxYz")

    def test_google_workbook_adapter(self) -> None:
        fake = self.FakeSpreadsheet(
            [self.FakeWorksheet("Form Responses 1", [["Timestamp", "Nama Lengkap"], [46000, "Test User"]])]
        )
        with mock.patch.object(dashboard, "google_spreadsheet", return_value=fake):
            workbook = dashboard.load_google_workbook("sheet-id", Path("unused.json"), ["Form Responses 1"])
            try:
                self.assertIn("Form Responses 1", workbook.sheetnames)
                rows = list(workbook["Form Responses 1"].iter_rows(values_only=True))
                self.assertEqual(rows[0][0], "Timestamp")
                self.assertEqual(rows[1][1], "Test User")
            finally:
                workbook.close()

    def test_missing_google_worksheet_raises(self) -> None:
        fake = self.FakeSpreadsheet([self.FakeWorksheet("Form Responses 1", [["Timestamp"]])])
        with mock.patch.object(dashboard, "google_spreadsheet", return_value=fake):
            with self.assertRaises(RuntimeError):
                dashboard.load_google_workbook("sheet-id", Path("unused.json"), ["Missing Sheet"])


class RecordKeyTests(unittest.TestCase):
    def test_record_key_is_stable(self) -> None:
        first = dashboard.record_key("2026-01-01T10:00:00", "081234567890", "Test User")
        second = dashboard.record_key("2026-01-01T10:00:00", "081234567890", "Test User")
        self.assertEqual(first, second)
        self.assertEqual(len(first), 16)
        self.assertNotEqual(first, dashboard.record_key("2026-01-01T10:00:00", "081234567890", "Other"))


class FollowupStoreTests(unittest.TestCase):
    def test_payload_validation(self) -> None:
        self.assertEqual(
            serve.validate_followup_payload({"id": "abc", "status": "followed_up", "note": "called"}),
            ("abc", "followed_up", "called"),
        )
        with self.assertRaises(ValueError):
            serve.validate_followup_payload({"id": "abc", "status": "invalid"})
        with self.assertRaises(ValueError):
            serve.validate_followup_payload({"status": "contacted"})

    def test_followup_store_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "followups.json"
            with mock.patch.object(serve, "FOLLOWUPS_PATH", path):
                entry = serve.update_followup("key-1", "contacted", "Called the prospect")
                self.assertEqual(entry["status"], "contacted")
                self.assertEqual(serve.read_followups()["key-1"]["note"], "Called the prospect")
                serve.update_followup("key-1", "new", "")
                self.assertNotIn("key-1", serve.read_followups())


class PhoneTests(unittest.TestCase):
    def test_phone_normalization(self) -> None:
        self.assertEqual(dashboard.normalize_phone("+62 812-3456-7890"), "081234567890")
        self.assertEqual(dashboard.normalize_phone("0812 3456 7890"), "081234567890")
        self.assertEqual(dashboard.normalize_phone(8566771033.0), "08566771033")
        self.assertEqual(dashboard.normalize_phone("+852 5929 4862"), "85259294862")

    def test_phone_validity(self) -> None:
        self.assertTrue(dashboard.is_valid_phone("081234567890"))
        self.assertTrue(dashboard.is_valid_phone("+62 812 3456 7890"))
        self.assertTrue(dashboard.is_valid_phone(8566771033.0))
        self.assertTrue(dashboard.is_valid_phone("+852 5929 4862"))
        self.assertTrue(dashboard.is_valid_phone("07118860838"))
        self.assertTrue(dashboard.is_valid_phone("08111771117"))
        self.assertFalse(dashboard.is_valid_phone("123"))
        self.assertFalse(dashboard.is_valid_phone(""))
        self.assertFalse(dashboard.is_valid_phone("09152798155"))
        self.assertFalse(dashboard.is_valid_phone("081111111111"))


class HealthTests(unittest.TestCase):
    def test_health_history(self) -> None:
        self.assertEqual(dashboard.classify_history("Tidak ada"), "healthy")
        self.assertEqual(dashboard.classify_history("tidak ada riwayat penyakit"), "healthy")
        self.assertEqual(dashboard.classify_history("Tidak.ada"), "healthy")
        self.assertEqual(dashboard.classify_history("Asma"), "has_history")
        self.assertEqual(dashboard.classify_history("Tidak ada, hanya asam lambung"), "has_history")
        self.assertEqual(dashboard.classify_history("Belum diketahui"), "unknown")
        self.assertEqual(dashboard.classify_history(""), "unknown")

    def test_smoking(self) -> None:
        self.assertEqual(dashboard.classify_smoking("YA"), "smoker")
        self.assertEqual(dashboard.classify_smoking("TIDAK"), "non_smoker")
        self.assertEqual(dashboard.classify_smoking("-"), "unknown")


class OccupationTests(unittest.TestCase):
    def test_occupation_mapping(self) -> None:
        self.assertEqual(dashboard.normalize_occupation("Karyawan Swasta"), "Karyawan Swasta")
        self.assertEqual(dashboard.normalize_occupation("Ibu Rumah Tangga"), "Ibu Rumah Tangga")
        self.assertEqual(dashboard.normalize_occupation("Wiraswasta"), "Wiraswasta/Pengusaha")
        self.assertEqual(dashboard.normalize_occupation("PNS"), "PNS/TNI/Polri")
        self.assertEqual(dashboard.normalize_occupation("Dokter"), "Profesional")
        self.assertEqual(dashboard.normalize_occupation("Pelajar"), "Pelajar/Mahasiswa")
        self.assertEqual(dashboard.normalize_occupation(""), "Unknown")


class ScoringTests(unittest.TestCase):
    def base_row(self, **overrides: object) -> dict[str, object]:
        row: dict[str, object] = {
            "name": "Test User",
            "phone_valid": True,
            "product_raw": "KESEHATAN",
            "budget_total": 1_500_000,
            "budget_low_total": 1_500_000,
            "budget_high_total": 1_500_000,
            "health_known": True,
            "smoker_any": False,
            "history_any": False,
            "primary_health_known": True,
            "primary_smoker": "non_smoker",
            "primary_history": "healthy",
        }
        row.update(overrides)
        return row

    def config(self, **overrides: object) -> dict[str, object]:
        config: dict[str, object] = {
            "warm_min": 500_000,
            "hot_min": 1_000_000,
            "outlier_cap": 20_000_000,
            "risk_scope": "household",
            "budget_mode": "midpoint",
            "dedupe_phone": False,
            "hot_requires_healthy": True,
            "cap_outliers": True,
        }
        config.update(overrides)
        return config

    def test_hot_lead(self) -> None:
        status, _ = dashboard.score_row(self.base_row(), self.config())
        self.assertEqual(status, "Hot")

    def test_high_budget_with_history_is_warm(self) -> None:
        status, _ = dashboard.score_row(self.base_row(history_any=True), self.config())
        self.assertEqual(status, "Warm")

    def test_high_budget_with_smoker_is_warm(self) -> None:
        status, _ = dashboard.score_row(self.base_row(smoker_any=True), self.config())
        self.assertEqual(status, "Warm")

    def test_medium_budget_is_warm(self) -> None:
        status, _ = dashboard.score_row(self.base_row(budget_total=600_000), self.config())
        self.assertEqual(status, "Warm")

    def test_low_budget_is_cold(self) -> None:
        status, _ = dashboard.score_row(self.base_row(budget_total=200_000), self.config())
        self.assertEqual(status, "Cold")

    def test_invalid_phone_is_cold(self) -> None:
        status, _ = dashboard.score_row(self.base_row(phone_valid=False), self.config())
        self.assertEqual(status, "Cold")

    def test_missing_budget_is_cold(self) -> None:
        status, _ = dashboard.score_row(self.base_row(budget_total=None), self.config())
        self.assertEqual(status, "Cold")

    def test_unknown_health_is_not_hot(self) -> None:
        status, _ = dashboard.score_row(self.base_row(health_known=False), self.config())
        self.assertEqual(status, "Warm")

    def test_hot_without_health_requirement(self) -> None:
        row = self.base_row(health_known=False, history_any=True)
        status, _ = dashboard.score_row(row, self.config(hot_requires_healthy=False))
        self.assertEqual(status, "Hot")

    def test_primary_scope_uses_primary_person(self) -> None:
        row = self.base_row(primary_history="healthy", history_any=True)
        status, _ = dashboard.score_row(row, self.config(risk_scope="primary"))
        self.assertEqual(status, "Hot")

    def test_lower_bound_budget_mode(self) -> None:
        row = self.base_row(budget_total=1_500_000, budget_low_total=600_000, budget_high_total=2_000_000)
        status, _ = dashboard.score_row(row, self.config(budget_mode="low"))
        self.assertEqual(status, "Warm")

    def test_config_thresholds_are_respected(self) -> None:
        row = self.base_row(budget_total=800_000)
        self.assertEqual(dashboard.score_row(row, self.config(warm_min=500_000, hot_min=1_000_000))[0], "Warm")
        self.assertEqual(dashboard.score_row(row, self.config(warm_min=900_000, hot_min=1_500_000))[0], "Cold")
        self.assertEqual(dashboard.score_row(row, self.config(warm_min=300_000, hot_min=700_000))[0], "Hot")


if __name__ == "__main__":
    unittest.main()