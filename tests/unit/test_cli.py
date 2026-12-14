import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "packages/tools/aion-cli"))

from aionlib.doctor import Check, worst_status  # noqa: E402
from aionlib.repo import parse_pacman_conf  # noqa: E402
from aionlib.util import human_bytes, read_os_release  # noqa: E402


class TestOSRelease(unittest.TestCase):
    def test_parse_quotes_and_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "os-release"
            path.write_text('NAME="AION Linux"\nID=aion\nID_LIKE=arch\n', encoding="utf-8")
            data = read_os_release(str(path))
        self.assertEqual(data["NAME"], "AION Linux")
        self.assertEqual(data["ID"], "aion")
        self.assertEqual(data["ID_LIKE"], "arch")

    def test_missing_file_returns_empty(self):
        self.assertEqual(read_os_release("/nonexistent/os-release"), {})


class TestPacmanConf(unittest.TestCase):
    def test_sections_and_servers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pacman.conf"
            path.write_text(
                "[options]\nColor\n[core]\nServer = https://example/core\n"
                "[aion]\nServer = file:///opt/aion/repo/$arch\n"
                "SigLevel = Required DatabaseOptional\n",
                encoding="utf-8",
            )
            repos = parse_pacman_conf(str(path))
        names = [repo.name for repo in repos]
        self.assertEqual(names, ["options", "core", "aion"])
        aion = repos[-1]
        self.assertEqual(aion.siglevel, "Required DatabaseOptional")
        self.assertEqual(aion.servers, ["file:///opt/aion/repo/$arch"])


class TestHelpers(unittest.TestCase):
    def test_human_bytes(self):
        self.assertEqual(human_bytes(512), "512.0 B")
        self.assertEqual(human_bytes(2048), "2.0 KiB")

    def test_worst_status(self):
        self.assertEqual(worst_status([Check("a", "OK", "")]), 0)
        self.assertEqual(worst_status([Check("a", "OK", ""), Check("b", "WARN", "")]), 1)
        self.assertEqual(worst_status([Check("a", "ERROR", ""), Check("b", "WARN", "")]), 2)


if __name__ == "__main__":
    unittest.main()
