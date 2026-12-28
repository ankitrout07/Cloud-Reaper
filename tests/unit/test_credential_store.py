import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "src"))

from reaper.security import credential_store as cs

AWS_CREDS = {
    "access_key_id": "AKIAEXAMPLE",
    "secret_access_key": "super-secret-value",
    "region": "us-east-1",
}


class CredentialStoreTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.key_file = Path(self.tmp.name) / "master.key"
        self._old_env = {
            k: os.environ.get(k)
            for k in (
                "REAPER_DATA_ENCRYPTION_KEY",
                "REAPER_MASTER_KEY_FILE",
                "REAPER_DATA_DIR",
            )
        }
        os.environ.pop("REAPER_DATA_ENCRYPTION_KEY", None)
        os.environ["REAPER_MASTER_KEY_FILE"] = str(self.key_file)
        cs.reset_fernet_cache()

    def tearDown(self):
        for k, v in self._old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        cs.reset_fernet_cache()
        self.tmp.cleanup()

    def test_encrypt_decrypt_roundtrip(self):
        blob = cs.encrypt_credentials(AWS_CREDS)
        self.assertTrue(cs.is_encrypted(blob))
        self.assertNotIn("super-secret-value", blob)
        self.assertEqual(cs.decrypt_credentials(blob), AWS_CREDS)

    def test_legacy_plaintext_dict_passthrough(self):
        # Rows written before encryption existed must keep working.
        self.assertEqual(cs.decrypt_credentials(dict(AWS_CREDS)), AWS_CREDS)
        self.assertEqual(cs.decrypt_credentials(None), {})

    def test_master_key_file_is_owner_only(self):
        cs.encrypt_credentials(AWS_CREDS)
        self.assertTrue(self.key_file.is_file())
        mode = stat.S_IMODE(self.key_file.stat().st_mode)
        self.assertEqual(mode, 0o600)

    def test_wrong_key_fails_closed(self):
        blob = cs.encrypt_credentials(AWS_CREDS)
        # Rotate to a different key.
        other = Path(self.tmp.name) / "other.key"
        other.write_bytes(cs.Fernet.generate_key())
        os.environ["REAPER_MASTER_KEY_FILE"] = str(other)
        cs.reset_fernet_cache()
        with self.assertRaises(ValueError):
            cs.decrypt_credentials(blob)

    def test_env_key_accepted(self):
        os.environ["REAPER_DATA_ENCRYPTION_KEY"] = cs.Fernet.generate_key().decode()
        cs.reset_fernet_cache()
        blob = cs.encrypt_credentials(AWS_CREDS)
        self.assertEqual(cs.decrypt_credentials(blob), AWS_CREDS)
        # Key file should not be needed when env key is set.
        self.assertFalse(self.key_file.exists())

    def test_mask_credentials(self):
        masked = cs.mask_credentials(
            {
                "access_key_id": "AKIAEXAMPLE",
                "secret_access_key": "super-secret-value",
                "region": "us-east-1",
            }
        )
        self.assertEqual(masked["access_key_id"], "AKIAEXAMPLE")
        self.assertEqual(masked["region"], "us-east-1")
        self.assertNotIn("super-secret-value", masked["secret_access_key"])
        self.assertTrue(masked["secret_access_key"].endswith("alue"))

    def test_write_private_file_permissions(self):
        target = Path(self.tmp.name) / "nested" / "sa.json"
        cs.write_private_file(target, '{"private_key": "x"}')
        self.assertEqual(target.read_text(), '{"private_key": "x"}')
        mode = stat.S_IMODE(target.stat().st_mode)
        self.assertEqual(mode, 0o600)

    def test_garbage_string_rejected(self):
        with self.assertRaises(ValueError):
            cs.decrypt_credentials("enc:v1:not-a-valid-token")
        with self.assertRaises(ValueError):
            cs.decrypt_credentials("plain-string-not-json")


if __name__ == "__main__":
    unittest.main()
