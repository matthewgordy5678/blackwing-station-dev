import io
import json
import socket
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parents[1]
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import map_maker_core as M
import map_project_sync as S
import own_map_share as LAN


def project():
    return M.new_standalone_project("LAN Round Trip Test", key="lan_round_trip_test")


class PortablePackage(unittest.TestCase):
    def test_standalone_project_round_trips_and_keeps_geometry(self):
        source = project()
        package, manifest = S.build_package(source)
        result = S.inspect_package(package)
        self.assertEqual(result["project"], source)
        self.assertEqual(result["manifest"], manifest)
        self.assertFalse(manifest["external_assets_included"])
        self.assertEqual(len(result["project"]["rooms"]), 1)
        self.assertEqual(len(result["project"]["walls"]), 4)
        self.assertEqual(result["project"]["bo7map"], "")

    def test_local_path_fields_are_removed_and_reported_without_mutating_source(self):
        source = project()
        source["base_plan"] = r"E:\private\source.map"
        result = S.inspect_package(S.build_package(source)[0])
        self.assertIsNone(result["project"]["base_plan"])
        self.assertIn("$.base_plan", result["manifest"]["stripped_local_path_fields"])
        self.assertEqual(source["base_plan"], r"E:\private\source.map")

    def test_credentials_and_unclassified_paths_are_rejected(self):
        with self.assertRaisesRegex(S.ProjectPackageError, "credential-like"):
            S.build_package(dict(project(), access_token="secret"))
        with self.assertRaisesRegex(S.ProjectPackageError, "local file path"):
            S.build_package(dict(project(), title=r"E:\Users\person\My Map"))

    def test_tamper_and_unexpected_archive_entries_are_rejected(self):
        raw, _manifest = S.build_package(project())
        result = S.inspect_package(raw)
        clean = json.dumps(result["project"], ensure_ascii=False).encode("utf-8") + b" "
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(raw), "r") as source, zipfile.ZipFile(out, "w") as target:
            target.writestr("manifest.json", source.read("manifest.json"))
            target.writestr("project.json", clean)
        with self.assertRaisesRegex(S.ProjectPackageError, "checksum"):
            S.inspect_package(out.getvalue())
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as target:
            target.writestr("manifest.json", b"{}")
            target.writestr("project.json", b"{}")
            target.writestr("../escape.txt", b"no")
        with self.assertRaisesRegex(S.ProjectPackageError, "exactly two"):
            S.inspect_package(out.getvalue())

    def test_export_and_import_use_new_file_and_never_overwrite_by_default(self):
        with tempfile.TemporaryDirectory() as td:
            package = Path(td) / "map.bwproject"
            exported = S.export_package(project(), package)
            self.assertEqual(exported["sha256"], S.inspect_package(package)["sha256"])
            target = Path(td) / "maps" / "lan_round_trip_test.json"
            result = S.save_received(S.inspect_package(package)["project"], target)
            self.assertTrue(Path(result["path"]).is_file())
            with self.assertRaisesRegex(S.ProjectPackageError, "already exists"):
                S.save_received(S.inspect_package(package)["project"], target)
            self.assertFalse(list(target.parent.glob("*.before_import_*.json")))

    def test_offline_package_operations_do_not_touch_network(self):
        with tempfile.TemporaryDirectory() as td, mock.patch("socket.socket", side_effect=AssertionError("network")), \
                mock.patch("socket.getaddrinfo", side_effect=AssertionError("network")):
            path = Path(td) / "offline.bwproject"
            S.export_package(project(), path)
            self.assertEqual(S.inspect_package(path)["project"]["map"], "lan_round_trip_test")


class PrivateLan(unittest.TestCase):
    def test_host_and_receive_use_existing_temporary_lan_controls(self):
        session = S.host_project(project(), address="127.0.0.1", seconds=10)
        self.addCleanup(session.stop)
        info = session.start()
        self.assertTrue(info["encrypted"])
        self.assertIn("TLS encryption", info["disclosure"])
        received = S.join_project(info["address"], info["access_code"])
        self.assertEqual(received["project"]["map"], "lan_round_trip_test")
        self.assertEqual(received["sha256"], S.inspect_package(session._files["/project.bwproject"][0])["sha256"])

    def test_bad_code_and_non_lan_host_do_not_share(self):
        with self.assertRaises(LAN.ShareError):
            S.host_project(project(), address="8.8.8.8")
        session = S.host_project(project(), address="127.0.0.1", seconds=10)
        self.addCleanup(session.stop)
        session.start()
        with self.assertRaisesRegex(LAN.ShareError, "wrong or old"):
            S.join_project(session.info()["address"], "22222-22222")
        with mock.patch.object(LAN.http.client, "HTTPConnection", side_effect=AssertionError("network")):
            with self.assertRaises(LAN.ShareError):
                LAN.fetch_shared_file("8.8.8.8:80", "22222-22222", "/project.bwproject")


if __name__ == "__main__":
    unittest.main()
