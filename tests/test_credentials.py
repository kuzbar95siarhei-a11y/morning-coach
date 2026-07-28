import json
import unittest
from unittest.mock import MagicMock, patch

import google_sheets


class CredentialSourceTests(unittest.TestCase):
    def setUp(self) -> None:
        google_sheets._spreadsheet = None

    def tearDown(self) -> None:
        google_sheets._spreadsheet = None

    def test_credentials_json_environment_variable(self) -> None:
        client = MagicMock()
        spreadsheet = MagicMock()
        client.open_by_key.return_value = spreadsheet
        payload = json.dumps({"type": "service_account", "client_email": "x@example.com"})
        with (
            patch.dict(
                google_sheets.os.environ,
                {
                    "GOOGLE_CREDENTIALS_JSON": payload,
                    "GOOGLE_SHEET_ID": "sheet-id",
                },
                clear=False,
            ),
            patch.object(
                google_sheets.gspread,
                "service_account_from_dict",
                return_value=client,
            ) as from_dict,
            patch.object(google_sheets, "ensure_sheet_structure"),
        ):
            result = google_sheets.init_google()
        self.assertIs(result, spreadsheet)
        from_dict.assert_called_once()

    def test_credentials_file_fallback(self) -> None:
        client = MagicMock()
        spreadsheet = MagicMock()
        client.open_by_key.return_value = spreadsheet
        with (
            patch.dict(
                google_sheets.os.environ,
                {
                    "GOOGLE_CREDENTIALS_JSON": "",
                    "GOOGLE_SHEET_ID": "sheet-id",
                },
                clear=False,
            ),
            patch.object(google_sheets.Path, "is_file", return_value=True),
            patch.object(
                google_sheets.gspread,
                "service_account",
                return_value=client,
            ) as from_file,
            patch.object(google_sheets, "ensure_sheet_structure"),
        ):
            result = google_sheets.init_google()
        self.assertIs(result, spreadsheet)
        from_file.assert_called_once()


if __name__ == "__main__":
    unittest.main()
