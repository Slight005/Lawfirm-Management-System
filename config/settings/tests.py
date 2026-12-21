from unittest.mock import patch

from django.test import SimpleTestCase

from config.settings.base import _database_config


class DatabaseConfigTests(SimpleTestCase):
    def test_reads_neon_connection_url(self):
        with patch.dict(
            "os.environ",
            {
                "DB_URL": "postgresql://db%40user:p%40ss@ep-example.neon.tech:5432/lfms?sslmode=require&channel_binding=require",
                "DB_SSLMODE": "",
            },
        ):
            config = _database_config()

        self.assertEqual(config["NAME"], "lfms")
        self.assertEqual(config["USER"], "db@user")
        self.assertEqual(config["PASSWORD"], "p@ss")
        self.assertEqual(config["HOST"], "ep-example.neon.tech")
        self.assertEqual(config["PORT"], 5432)
        self.assertEqual(config["OPTIONS"], {"sslmode": "require", "channel_binding": "require"})

    def test_rejects_non_postgresql_url(self):
        with patch.dict("os.environ", {"DB_URL": "https://example.com"}):
            with self.assertRaisesRegex(ValueError, "PostgreSQL connection URL"):
                _database_config()
