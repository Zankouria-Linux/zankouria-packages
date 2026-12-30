#!/usr/bin/env python3
"""Contrato estático y de scripts para zankouria-calamares-config (Agente 4)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "packages" / "calamares-config"
FILES = PKG / "files"
DOCS = PKG / "docs"
ETC_CALAMARES = FILES / "etc" / "calamares"
MODULES = ETC_CALAMARES / "modules"
SCRIPTS = FILES / "usr" / "lib" / "zankouria" / "calamares"
MICROCODE_SCRIPT = SCRIPTS / "install-microcode.sh"
PROFILES_SCRIPT = SCRIPTS / "write-profile-selection.sh"
KERNEL_SCRIPT = SCRIPTS / "install-kernel.sh"
FINALIZE_SCRIPT = SCRIPTS / "finalize-target.sh"

OFFICIAL_MODULES = {
    "welcome",
    "locale",
    "keyboard",
    "partition",
    "mount",
    "unpackfs",
    "machineid",
    "fstab",
    "localecfg",
    "users",
    "displaymanager",
    "networkcfg",
    "hwclock",
    "services-systemd",
    "grubcfg",
    "bootloader",
    "packages",
    "initcpiocfg",
    "initcpio",
    "preservefiles",
    "removeuser",
    "umount",
    "finished",
    "summary",
    "shellprocess",
}
CONFIGLESS_MODULES = {"localecfg", "networkcfg", "hwclock", "summary"}


def load_yaml(path: Path):
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise AssertionError(f"{path} no es un mapa YAML")
    return doc


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_srcinfo(text: str) -> dict[str, list[str]]:
    fields: dict[str, list[str]] = {}
    for line in text.splitlines():
        if " = " in line:
            key, value = line.strip().split(" = ", 1)
            fields.setdefault(key, []).append(value)
    return fields


def active_config_text(text: str) -> str:
    lines = []
    for line in text.splitlines():
        if re.match(r"^\s*#", line):
            continue
        line = re.sub(r"[ \t]+#.*$", "", line)
        if line.strip():
            lines.append(line)
    return "\n".join(lines)


def run_bash_function(script: Path, function: str, *args: str):
    command = 'source "$1"; shift; fn="$1"; shift; "$fn" "$@"'
    return subprocess.run(
        ["bash", "-c", command, "bash", str(script), function, *args],
        capture_output=True,
        text=True,
        check=False,
    )


class PackagingTest(unittest.TestCase):
    def test_srcinfo_matches_pkgbuild(self):
        srcinfo = (PKG / ".SRCINFO").read_text(encoding="utf-8")
        proc = subprocess.run(
            ["makepkg", "--printsrcinfo"],
            cwd=PKG,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(srcinfo, proc.stdout)
        fields = parse_srcinfo(srcinfo)
        self.assertEqual(fields["pkgbase"], ["zankouria-calamares-config"])
        self.assertEqual(fields["arch"], ["any"])
        self.assertEqual(fields["license"], ["GPL-3.0-or-later"])
        self.assertIn("zankouria-branding", fields["depends"])
        self.assertIn("zankouria-calamares", fields["depends"])
        self.assertNotIn("zankouria-keyring", fields["depends"])

    def test_checksums_and_deterministic_tarball(self):
        fields = parse_srcinfo((PKG / ".SRCINFO").read_text(encoding="utf-8"))
        sources = fields["source"]
        sums = fields["sha256sums"]
        self.assertEqual(sources, ["zankouria-calamares-config-0.1.0.tar.gz", "NOTICE"])
        self.assertEqual(len(sums), 2)
        for source, expected in zip(sources, sums):
            self.assertRegex(expected, r"^[0-9a-f]{64}$")
            self.assertEqual(sha256(PKG / source), expected)

        with tempfile.TemporaryDirectory(prefix="zankouria-calamares-tar-") as tmp:
            for mask in ("022", "002", "077"):
                with self.subTest(umask=mask):
                    out = Path(tmp) / f"regen-{mask}.tar.gz"
                    proc = subprocess.run(
                        [
                            "bash",
                            "-c",
                            'umask "$1"; exec "$2" "$3"',
                            "bash",
                            mask,
                            str(PKG / "update-tarball.sh"),
                            str(out),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    self.assertEqual(out.read_bytes(), (PKG / sources[0]).read_bytes())
                    self.assertIn(sha256(out), proc.stdout)

    def test_tarball_content_matches_sources_and_modes(self):
        expected: dict[str, int] = {}
        for path in sorted(FILES.rglob("*")):
            if path.is_file():
                rel = path.relative_to(FILES).as_posix()
                mode = 0o755 if rel.startswith("usr/lib/zankouria/calamares/") else 0o644
                expected[rel] = mode
        expected["usr/share/doc/zankouria-calamares-config/README.md"] = 0o644
        expected["usr/share/doc/zankouria-calamares-config/PRUEBAS.md"] = 0o644

        tarball = PKG / "zankouria-calamares-config-0.1.0.tar.gz"
        raw = tarball.read_bytes()
        self.assertEqual(raw[:4], b"\x1f\x8b\x08\x00")
        self.assertEqual(raw[4:8], b"\x00\x00\x00\x00")
        seen: dict[str, int] = {}
        with tarfile.open(tarball, "r:gz") as archive:
            members = archive.getmembers()
            names = [member.name.rstrip("/") for member in members]
            self.assertEqual(names, sorted(names))
            for member in members:
                self.assertFalse(member.issym() or member.islnk() or member.isdev() or member.isfifo())
                self.assertEqual(member.mtime, 1767225600)
                self.assertEqual(member.uid, 0)
                self.assertEqual(member.gid, 0)
                self.assertEqual(member.uname, "")
                self.assertEqual(member.gname, "")
                name = member.name.rstrip("/")
                self.assertFalse(name.startswith("/") or ".." in Path(name).parts)
                self.assertTrue(name.startswith("zankouria-calamares-config-0.1.0"))
                if member.isdir():
                    self.assertEqual(member.mode & 0o777, 0o755, name)
                    continue
                self.assertTrue(member.isfile())
                rel = name.split("/", 1)[1]
                self.assertNotIn(rel, seen)
                seen[rel] = member.mode & 0o777
        self.assertEqual(seen, expected)
        with tarfile.open(tarball, "r:gz") as archive:
            for rel in expected:
                member = archive.getmember(f"zankouria-calamares-config-0.1.0/{rel}")
                data = archive.extractfile(member).read()
                if rel.startswith("usr/share/doc/zankouria-calamares-config/"):
                    source = DOCS / Path(rel).name
                else:
                    source = FILES / rel
                self.assertEqual(data, source.read_bytes(), rel)
        self.assertNotIn("etc/calamares/branding/zankouria/branding.desc", seen)

    def test_package_stages_expected_tree_without_branding(self):
        tarball = PKG / "zankouria-calamares-config-0.1.0.tar.gz"
        with tempfile.TemporaryDirectory(prefix="zankouria-calamares-stage-") as tmp:
            tmp_path = Path(tmp)
            srcdir = tmp_path / "src"
            pkgdir = tmp_path / "pkg"
            srcdir.mkdir()
            pkgdir.mkdir()
            with tarfile.open(tarball, "r:gz") as archive:
                archive.extractall(srcdir)
            shutil.copy2(PKG / "NOTICE", srcdir / "NOTICE")
            proc = subprocess.run(
                ["bash", "-c", 'set -e; source "$1"; package', "bash", str(PKG / "PKGBUILD")],
                env={**os.environ, "srcdir": str(srcdir), "pkgdir": str(pkgdir)},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            installed = sorted(
                p.relative_to(pkgdir).as_posix() for p in pkgdir.rglob("*") if p.is_file()
            )
            self.assertIn("etc/calamares/settings.conf", installed)
            self.assertIn("etc/calamares/modules/partition.conf", installed)
            self.assertIn("usr/lib/zankouria/calamares/install-microcode.sh", installed)
            self.assertIn("usr/lib/zankouria/calamares/write-profile-selection.sh", installed)
            self.assertIn("usr/lib/zankouria/calamares/install-kernel.sh", installed)
            self.assertIn("usr/lib/zankouria/calamares/finalize-target.sh", installed)
            self.assertIn("usr/share/licenses/zankouria-calamares-config/NOTICE", installed)
            self.assertFalse(any("branding/zankouria" in path for path in installed))
            for rel in (
                "usr/lib/zankouria/calamares/install-microcode.sh",
                "usr/lib/zankouria/calamares/write-profile-selection.sh",
                "usr/lib/zankouria/calamares/install-kernel.sh",
                "usr/lib/zankouria/calamares/finalize-target.sh",
            ):
                self.assertEqual(stat.S_IMODE((pkgdir / rel).stat().st_mode), 0o755)


class SettingsAndModulesTest(unittest.TestCase):
    def test_settings_sequence_and_security_keys(self):
        doc = load_yaml(ETC_CALAMARES / "settings.conf")
        self.assertEqual(doc["modules-search"], ["local"])
        self.assertEqual(doc["branding"], "zankouria")
        self.assertIs(doc["prompt-install"], True)
        self.assertIs(doc["dont-chroot"], False)
        self.assertIs(doc["oem-setup"], False)
        self.assertIs(doc["disable-cancel"], False)
        self.assertIs(doc["disable-cancel-during-exec"], True)
        self.assertIs(doc["hide-back-and-next-during-exec"], False)
        self.assertIs(doc["quit-at-end"], False)
        self.assertNotIn("autoProceed", json.dumps(doc))

        instances = {item["id"]: item for item in doc["instances"]}
        self.assertEqual(instances["zankouria-microcode"]["module"], "shellprocess")
        self.assertEqual(instances["zankouria-microcode"]["config"], "shellprocess-microcode.conf")
        self.assertEqual(instances["zankouria-profiles"]["module"], "shellprocess")
        self.assertEqual(instances["zankouria-profiles"]["config"], "shellprocess-profiles.conf")
        self.assertEqual(instances["zankouria-kernel"]["module"], "shellprocess")
        self.assertEqual(instances["zankouria-kernel"]["config"], "shellprocess-kernel.conf")
        self.assertEqual(instances["zankouria-finalize"]["module"], "shellprocess")
        self.assertEqual(instances["zankouria-finalize"]["config"], "shellprocess-finalize.conf")

        sequence = doc["sequence"]
        self.assertEqual(len(sequence), 3)
        show1 = sequence[0]["show"]
        exec1 = sequence[1]["exec"]
        show2 = sequence[2]["show"]
        self.assertEqual(
            show1,
            ["welcome", "locale", "keyboard", "partition", "users", "summary"],
        )
        self.assertEqual(show2, ["finished"])
        self.assertEqual(
            exec1,
            [
                "partition",
                "mount",
                "unpackfs",
                "machineid",
                "locale",
                "keyboard",
                "localecfg",
                "fstab",
                "shellprocess@zankouria-microcode",
                "packages",
                "shellprocess@zankouria-profiles",
                "shellprocess@zankouria-kernel",
                "initcpiocfg",
                "initcpio",
                "users",
                "displaymanager",
                "networkcfg",
                "hwclock",
                "services-systemd",
                "grubcfg",
                "bootloader",
                "preservefiles",
                "shellprocess@zankouria-finalize",
                "removeuser",
                "umount",
            ],
        )
        self.assertNotIn("timezone", show1 + exec1)
        self.assertNotIn("initramfscfg", exec1)
        self.assertNotIn("initramfs", exec1)
        self.assertLess(
            exec1.index("shellprocess@zankouria-kernel"),
            exec1.index("initcpiocfg"),
        )
        self.assertLess(exec1.index("initcpiocfg"), exec1.index("initcpio"))
        for name in show1 + show2 + exec1:
            base = name.split("@", 1)[0]
            self.assertIn(base, OFFICIAL_MODULES)
        for module in OFFICIAL_MODULES - {"shellprocess"}:
            if module not in CONFIGLESS_MODULES:
                self.assertTrue((MODULES / f"{module}.conf").is_file(), module)
        for conf in MODULES.glob("*.conf"):
            self.assertIn(conf.name, {f"{m}.conf" for m in OFFICIAL_MODULES} | {
                "shellprocess-microcode.conf",
                "shellprocess-profiles.conf",
                "shellprocess-kernel.conf",
                "shellprocess-finalize.conf",
            })

    def test_welcome_and_locale_defaults(self):
        welcome = load_yaml(MODULES / "welcome.conf")
        self.assertEqual(
            set(welcome),
            {
                "showSupportUrl",
                "showKnownIssuesUrl",
                "showReleaseNotesUrl",
                "showDonateUrl",
                "requirements",
            },
        )
        for key in (
            "showSupportUrl",
            "showKnownIssuesUrl",
            "showReleaseNotesUrl",
            "showDonateUrl",
        ):
            self.assertIs(welcome[key], False)
        req = welcome["requirements"]
        self.assertGreaterEqual(req["requiredStorage"], 5.5)
        self.assertGreaterEqual(req["requiredRam"], 1.0)
        self.assertIn("storage", req["required"])
        self.assertIn("ram", req["required"])
        self.assertIn("root", req["required"])
        self.assertNotIn("internet", req["check"])
        self.assertRegex(req["internetCheckUrl"], r"^https://archlinux\.org/$")
        self.assertNotIn("geoip", welcome)

        locale = load_yaml(MODULES / "locale.conf")
        self.assertEqual(locale["region"], "Etc")
        self.assertEqual(locale["zone"], "GMT")
        self.assertIs(locale["useSystemTimezone"], False)
        self.assertIs(locale["adjustLiveTimezone"], False)
        self.assertEqual(locale["localeGenPath"], "/etc/locale.gen")
        self.assertNotIn("geoip", locale)

    def test_keyboard_defaults(self):
        doc = load_yaml(MODULES / "keyboard.conf")
        self.assertEqual(doc["xOrgConfFileName"], "/etc/X11/xorg.conf.d/00-keyboard.conf")
        self.assertEqual(doc["convertedKeymapPath"], "")
        self.assertIs(doc["writeEtcDefaultKeyboard"], False)
        self.assertIs(doc["useLocale1"], False)
        self.assertIs(doc["guessLayout"], True)
        self.assertEqual(doc["configure"], {"kwin": False})

    def test_partition_explicit_confirmation_and_layout(self):
        doc = load_yaml(MODULES / "partition.conf")
        self.assertEqual(doc["efi"]["mountPoint"], "/boot")
        self.assertEqual(doc["efi"]["recommendedSize"], "1GiB")
        self.assertEqual(doc["efi"]["minimumSize"], "300MiB")
        self.assertEqual(doc["initialPartitioningChoice"], "none")
        self.assertEqual(doc["initialSwapChoice"], "none")
        self.assertIs(doc["allowManualPartitioning"], True)
        self.assertIs(doc["alwaysShowPartitionLabels"], True)
        self.assertEqual(doc["defaultFileSystemType"], "ext4")
        self.assertIn("ext4", doc["availableFileSystemTypes"])
        self.assertIn("btrfs", doc["availableFileSystemTypes"])
        self.assertEqual(doc["userSwapChoices"], ["none", "small", "suspend", "file"])
        self.assertEqual(doc["luksGeneration"], "luks1")
        self.assertIs(doc["lvm"]["enable"], True)
        self.assertNotIn("requiredPartitionTableType", doc)
        settings = load_yaml(ETC_CALAMARES / "settings.conf")
        self.assertIs(settings["prompt-install"], True)
        self.assertIn("summary", settings["sequence"][0]["show"])

    def test_mount_unpack_fstab_machineid(self):
        mount = load_yaml(MODULES / "mount.conf")
        devices = {entry["device"] for entry in mount["extraMounts"]}
        self.assertEqual(
            devices, {"proc", "sys", "/dev", "tmpfs", "/run/udev", "efivarfs"}
        )
        self.assertEqual(
            {entry["mountPoint"] for entry in mount["extraMounts"]},
            {"/proc", "/sys", "/dev", "/run", "/run/udev", "/sys/firmware/efi/efivars"},
        )
        options = {entry["filesystem"]: entry["options"] for entry in mount["mountOptions"]}
        self.assertEqual(options["efi"], ["defaults", "umask=0077"])
        self.assertIn("compress=zstd:1", options["btrfs"])
        self.assertEqual(mount["btrfsSwapSubvol"], "/@swap")

        unpack = load_yaml(MODULES / "unpackfs.conf")
        self.assertEqual(len(unpack["unpack"]), 1)
        entry = unpack["unpack"][0]
        self.assertEqual(entry["source"], "/run/archiso/bootmnt/zankouria/x86_64/airootfs.sfs")
        self.assertEqual(entry["sourcefs"], "squashfs")
        self.assertEqual(entry["destination"], "")
        self.assertIn("opt/zankouria/repo", entry["exclude"])
        self.assertIn("opt/zankouria/buildrepo", entry["exclude"])

        fstab = load_yaml(MODULES / "fstab.conf")
        self.assertEqual(fstab["crypttabOptions"], "luks")
        self.assertIs(fstab["tmpOptions"]["default"]["tmpfs"], False)
        self.assertIs(fstab["tmpOptions"]["ssd"]["tmpfs"], True)

        machineid = load_yaml(MODULES / "machineid.conf")
        self.assertIs(machineid["systemd"], True)
        self.assertEqual(machineid["systemd-style"], "uuid")
        self.assertIs(machineid["dbus"], True)
        self.assertIs(machineid["dbus-symlink"], True)
        self.assertIs(machineid["entropy-copy"], False)

    def test_users_sudo_passwords_and_removeuser(self):
        doc = load_yaml(MODULES / "users.conf")
        self.assertEqual(doc["sudoersGroup"], "wheel")
        self.assertIs(doc["sudoersConfigureWithGroup"], False)
        self.assertIs(doc["setRootPassword"], True)
        self.assertIs(doc["doReusePassword"], False)
        self.assertIs(doc["displayAutologin"], False)
        self.assertIs(doc["doAutologin"], False)
        self.assertIs(doc["allowWeakPasswords"], False)
        self.assertIs(doc["allowWeakPasswordsDefault"], False)
        req = doc["passwordRequirements"]
        self.assertGreaterEqual(req["minLength"], 8)
        self.assertLessEqual(req["maxLength"], 128)
        self.assertTrue(any(item.startswith("minlen=") and int(item.split("=", 1)[1]) >= 8
                            for item in req["libpwquality"]))
        self.assertNotIn("nopasswd_group", doc["user"])
        self.assertEqual(doc["user"]["shell"], "/bin/bash")
        self.assertEqual(doc["user"]["home_permissions"], "o700")
        self.assertTrue({"root", "zankouria", "live"}.issubset(doc["user"]["forbidden_names"]))
        self.assertEqual(doc["hostname"]["location"], "EtcFile")
        self.assertEqual(doc["hostname"]["template"], "zankouria")
        groups = {g["name"] if isinstance(g, dict) else g for g in doc["defaultGroups"]}
        self.assertTrue({"users", "wheel", "video", "render", "audio", "storage"}.issubset(groups))
        self.assertIs(doc["allowActiveDirectory"], False)
        serialized = json.dumps(doc)
        self.assertNotRegex(serialized, r"\$[0-9a-z]+\$")
        self.assertNotIn('"password":', serialized)
        self.assertEqual(load_yaml(MODULES / "removeuser.conf")["username"], "zankouria")

    def test_displaymanager_and_services(self):
        dm = load_yaml(MODULES / "displaymanager.conf")
        self.assertEqual(dm["displaymanagers"], ["sddm"])
        self.assertEqual(dm["defaultDesktopEnvironment"]["desktopFile"], "plasma")
        self.assertEqual(dm["defaultDesktopEnvironment"]["executable"], "/usr/bin/startplasma-x11")
        self.assertEqual(dm["sddm"]["configuration_file"], "/etc/sddm.conf")
        self.assertIs(dm["basicSetup"], False)

        services = load_yaml(MODULES / "services-systemd.conf")
        units = {entry["name"]: entry for entry in services["units"]}
        expected = {
            "NetworkManager.service",
            "bluetooth.service",
            "sddm.service",
            "systemd-timesyncd.service",
        }
        self.assertEqual(set(units), expected)
        for name, entry in units.items():
            self.assertEqual(entry["action"], "enable", name)
            self.assertIs(entry["mandatory"], True, name)
        raw = (MODULES / "services-systemd.conf").read_text(encoding="utf-8")
        self.assertNotIn("iwd.service", raw)
        self.assertNotIn("networkd", raw)
        self.assertNotIn("wpa_supplicant.service", raw)

    def test_bootloader_initramfs_packages_and_finalize(self):
        boot = load_yaml(MODULES / "bootloader.conf")
        self.assertEqual(boot["efiBootLoader"], "systemd-boot")
        self.assertEqual(boot["grubCfg"], "/boot/grub/grub.cfg")
        self.assertEqual(boot["efiBootloaderId"], "Zankouria")
        self.assertIs(boot["installEFIFallback"], True)
        self.assertIs(boot["installHybridGRUB"], False)
        grub = load_yaml(MODULES / "grubcfg.conf")
        self.assertIs(grub["overwrite"], False)
        self.assertIs(grub["prefer_grub_d"], False)
        self.assertEqual(grub["kernel_params"], ["quiet"])
        self.assertEqual(grub["defaults"]["GRUB_DEFAULT"], "0")

        initcpiocfg = load_yaml(MODULES / "initcpiocfg.conf")
        self.assertIs(initcpiocfg["useSystemdHook"], False)
        self.assertEqual(initcpiocfg["source"], "/etc/mkinitcpio.conf")
        self.assertEqual(initcpiocfg["hooks"], {"prepend": [], "append": [], "remove": []})
        initcpio = load_yaml(MODULES / "initcpio.conf")
        self.assertEqual(initcpio["kernel"], "linux")
        self.assertIs(initcpio["be_unsafe"], False)

        packages = load_yaml(MODULES / "packages.conf")
        self.assertEqual(packages["backend"], "pacman")
        self.assertIs(packages["update_db"], False)
        self.assertIs(packages["update_system"], False)
        self.assertIs(packages["skip_if_no_internet"], False)
        self.assertEqual(packages["operations"], [])
        self.assertIs(packages["pacman"]["needed_only"], True)

        preserve = load_yaml(MODULES / "preservefiles.conf")
        self.assertEqual(preserve["files"], [
            {"from": "log", "dest": "/var/log/Calamares.log", "perm": "root:root:600"}
        ])
        self.assertNotIn("config", json.dumps(preserve))
        self.assertIs(load_yaml(MODULES / "umount.conf")["emergency"], True)
        self.assertEqual(load_yaml(MODULES / "finished.conf")["restartNowMode"], "user-unchecked")

    def test_shellprocess_instances(self):
        micro = load_yaml(MODULES / "shellprocess-microcode.conf")
        self.assertIs(micro["dontChroot"], False)
        self.assertEqual(
            micro["script"], ["/usr/lib/zankouria/calamares/install-microcode.sh"]
        )
        self.assertGreaterEqual(micro["timeout"], 60)
        profiles = load_yaml(MODULES / "shellprocess-profiles.conf")
        self.assertIs(profiles["dontChroot"], True)
        self.assertEqual(
            profiles["script"],
            ['/usr/lib/zankouria/calamares/write-profile-selection.sh "${ROOT}"'],
        )
        self.assertGreaterEqual(profiles["timeout"], 30)
        kernel = load_yaml(MODULES / "shellprocess-kernel.conf")
        self.assertIs(kernel["dontChroot"], True)
        self.assertEqual(
            kernel["script"],
            ['/usr/lib/zankouria/calamares/install-kernel.sh "${ROOT}"'],
        )
        self.assertGreaterEqual(kernel["timeout"], 60)
        final = load_yaml(MODULES / "shellprocess-finalize.conf")
        self.assertIs(final["dontChroot"], True)
        self.assertEqual(
            final["script"],
            ['/usr/lib/zankouria/calamares/finalize-target.sh "${ROOT}"'],
        )
        self.assertGreaterEqual(final["timeout"], 60)


class ScriptsTest(unittest.TestCase):
    def test_scripts_syntax_and_security_constraints(self):
        for script in (MICROCODE_SCRIPT, PROFILES_SCRIPT, KERNEL_SCRIPT, FINALIZE_SCRIPT):
            proc = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(os.access(script, os.X_OK))
            text = script.read_text(encoding="utf-8")
            self.assertIn("SPDX-License-Identifier: GPL-3.0-or-later", text)
            for forbidden in ("--skipinteg", "curl ", "wget ", "eval "):
                self.assertNotIn(forbidden, text)
            self.assertNotRegex(text, r"SigLevel\s*=\s*TrustAll")
            self.assertNotRegex(text, r"rm -rf --? \"?/\s")
        micro = MICROCODE_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("/usr/lib/zankouria/hardware/ucode-select", micro)
        self.assertIn("pacman-key --verify", micro)
        self.assertIn("pacman -U --noconfirm", micro)
        self.assertIn("pacman -R --noconfirm", micro)
        self.assertNotIn("pacman -Rs", micro)
        self.assertNotIn("pacman -S ", micro)
        self.assertNotIn("pacman -Sy", micro)
        profiles_text = PROFILES_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("profile-selection.json", profiles_text)
        self.assertIn('"status": "empty"', profiles_text)
        self.assertIn('"source": "calamares"', profiles_text)
        self.assertIn('"include_optional": false', profiles_text)
        self.assertNotIn("pacman", profiles_text)
        kernel_text = KERNEL_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("/run/archiso/bootmnt", kernel_text)
        self.assertIn("zankouria/boot/x86_64/vmlinuz-linux", kernel_text)
        self.assertIn("vmlinuz-linux", kernel_text)
        self.assertIn("kernel_magic_ok", kernel_text)
        self.assertIn("path_has_no_symlinks", kernel_text)
        self.assertIn("chmod 0644", kernel_text)
        self.assertIn("mv -f --", kernel_text)
        self.assertNotIn("/mnt", kernel_text)
        self.assertNotIn("http://", kernel_text)
        self.assertNotIn("https://", kernel_text)
        self.assertNotIn("ZANKOURIA_", kernel_text.split("main()", 1)[1])
        self.assertIn("etc/mkinitcpio.conf.d", kernel_text)
        self.assertIn("archiso.conf", kernel_text)
        final = FINALIZE_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("kdialog", final)
        self.assertIn("/usr/local/bin/zankouria-sanitize-installed-pacman", final)
        self.assertIn("profile-selection.json", final)
        self.assertIn("LocalFileSigLevel", final)
        self.assertIn("RemoteFileSigLevel", final)
        self.assertIn("pacman-key --populate archlinux", final)
        self.assertIn("systemctl set-default graphical.target", final)
        self.assertIn("boot/vmlinuz-linux", final)
        self.assertIn("boot/initramfs-linux.img", final)
        self.assertNotIn("pacman -Rs", final)
        self.assertIn("etc/sudoers.d/10-zankouria-live", final)
        self.assertIn("etc/mkinitcpio.conf.d/archiso.conf", final)
        self.assertIn("drop-in archiso live", final)
        self.assertIn("serial-getty@ttyS0.service", final)
        self.assertIn("getty@tty1.service", final)
        self.assertIn("unmask_live_units", final)
        self.assertIn("verify_live_units_clean", final)
        self.assertIn("kpmcore", final)
        self.assertIn("yaml-cpp", final)
        self.assertIn("squashfs-tools", final)
        self.assertIn("arch-install-scripts", final)
        self.assertIn("python-pydantic", final)
        self.assertIn("remove_live_user_launchers", final)
        self.assertIn("verify_live_launchers_clean", final)
        self.assertIn("zankouria-install-calamares.desktop", final)
        self.assertIn("zankouria-archinstall.desktop", final)
        self.assertIn("verify_default_browser", final)
        self.assertIn("firefox.desktop", final)
        self.assertIn("firefox", final)
        self.assertIn("x-scheme-handler/https", final)
        self.assertIn("text/html", final)
        self.assertIn("BrowserApplication", final)
        self.assertIn("etc/xdg/kdeglobals", final)

    def _fixture(self, tmp: Path, cpuinfo: str | None = None, dmi: dict[str, str] | None = None) -> Path:
        root = tmp / "root"
        (root / "proc").mkdir(parents=True)
        (root / "sys" / "class" / "dmi" / "id").mkdir(parents=True)
        if cpuinfo is not None:
            (root / "proc" / "cpuinfo").write_text(cpuinfo, encoding="utf-8")
        for name, value in (dmi or {}).items():
            (root / "sys" / "class" / "dmi" / "id" / name).write_text(value + "\n", encoding="utf-8")
        return root

    def test_microcode_selection_logic(self):
        cases = [
            ("bare_intel", "processor\t: 0\nvendor_id\t: GenuineIntel\nflags\t\t: fpu sse\n", {}, "intel-ucode"),
            ("bare_amd", "processor\t: 0\nvendor_id\t: AuthenticAMD\nflags\t\t: fpu sse\n", {}, "amd-ucode"),
            ("vm_flag", "processor\t: 0\nvendor_id\t: GenuineIntel\nflags\t\t: fpu hypervisor\n", {}, "none"),
            ("vm_dmi", "processor\t: 0\nvendor_id\t: GenuineIntel\nflags\t\t: fpu\n", {"sys_vendor": "QEMU"}, "none"),
            ("vm_dmi2", "processor\t: 0\nvendor_id\t: AuthenticAMD\nflags\t\t: fpu\n", {"product_name": "VMware Virtual Platform"}, "none"),
            ("unknown", "processor\t: 0\nvendor_id\t: CyrixInstead\nflags\t\t: fpu\n", {}, "none"),
        ]
        with tempfile.TemporaryDirectory(prefix="zankouria-ucode-") as tmp:
            tmp_path = Path(tmp)
            for name, cpuinfo, dmi, expected in cases:
                with self.subTest(case=name):
                    fixture = self._fixture(tmp_path / name, cpuinfo, dmi)
                    proc = run_bash_function(MICROCODE_SCRIPT, "select_microcode_package", str(fixture))
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    self.assertEqual(proc.stdout.strip(), expected)
            missing = self._fixture(tmp_path / "missing", None, {})
            proc = run_bash_function(MICROCODE_SCRIPT, "select_microcode_package", str(missing))
            self.assertNotEqual(proc.returncode, 0)

    def _kernel_fixture(self, path: Path, magic: str = "mz") -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        if magic == "mz":
            data = bytearray(1024)
            data[0:2] = b"MZ"
            data[0x202:0x206] = b"HdrS"
            path.write_bytes(bytes(data))
        elif magic == "elf":
            path.write_bytes(b"\x7fELF" + b"\0" * 1020)
        elif magic == "empty":
            path.write_bytes(b"")
        else:
            path.write_text("no es un kernel\n", encoding="utf-8")
        return path

    def _kernel_target_root(self, path: Path) -> Path:
        (path / "etc" / "mkinitcpio.d").mkdir(parents=True)
        (path / "usr" / "bin").mkdir(parents=True)
        (path / "etc" / "pacman.conf").write_text("[options]\n", encoding="utf-8")
        (path / "etc" / "mkinitcpio.d" / "linux.preset").write_text(
            'ALL_config="/etc/mkinitcpio.conf"\n', encoding="utf-8"
        )
        return path

    def test_install_kernel_logic_fail_closed_and_initcpio_input(self):
        with tempfile.TemporaryDirectory(prefix="zankouria-kernel-") as tmp:
            tmp_path = Path(tmp)
            bootmnt = tmp_path / "bootmnt"
            primary = bootmnt / "zankouria" / "boot" / "x86_64" / "vmlinuz-linux"
            self._kernel_fixture(primary, "mz")

            root = self._kernel_target_root(tmp_path / "root")
            proc = run_bash_function(KERNEL_SCRIPT, "validate_target_root", str(root))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), str(root.resolve()))
            for bad in ("/", "relative/root"):
                proc = run_bash_function(KERNEL_SCRIPT, "validate_target_root", bad)
                self.assertNotEqual(proc.returncode, 0)
            missing_preset = self._kernel_target_root(tmp_path / "no-preset")
            (missing_preset / "etc" / "mkinitcpio.d" / "linux.preset").unlink()
            proc = run_bash_function(KERNEL_SCRIPT, "validate_target_root", str(missing_preset))
            self.assertNotEqual(proc.returncode, 0)
            proc = subprocess.run(
                ["bash", str(KERNEL_SCRIPT), "/"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)

            proc = run_bash_function(KERNEL_SCRIPT, "find_live_kernel", str(bootmnt))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), str(primary))
            self._kernel_fixture(
                tmp_path / "elf-bootmnt" / "zankouria" / "boot" / "x86_64" / "vmlinuz-linux",
                "elf",
            )
            proc = run_bash_function(
                KERNEL_SCRIPT,
                "find_live_kernel",
                str(tmp_path / "elf-bootmnt"),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)

            fallback_bootmnt = tmp_path / "fallback-bootmnt"
            fallback = self._kernel_fixture(
                fallback_bootmnt / "zankouria-alt" / "boot" / "x86_64" / "vmlinuz-linux",
                "mz",
            )
            proc = run_bash_function(
                KERNEL_SCRIPT, "find_live_kernel", str(fallback_bootmnt)
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), str(fallback))

            bad_primary_bootmnt = tmp_path / "bad-primary"
            self._kernel_fixture(
                bad_primary_bootmnt / "zankouria" / "boot" / "x86_64" / "vmlinuz-linux",
                "text",
            )
            proc = run_bash_function(
                KERNEL_SCRIPT, "find_live_kernel", str(bad_primary_bootmnt)
            )
            self.assertNotEqual(proc.returncode, 0)

            symlink_primary_bootmnt = tmp_path / "symlink-primary"
            symlink_primary = (
                symlink_primary_bootmnt / "zankouria" / "boot" / "x86_64" / "vmlinuz-linux"
            )
            symlink_primary.parent.mkdir(parents=True)
            symlink_primary.symlink_to(primary)
            proc = run_bash_function(
                KERNEL_SCRIPT, "find_live_kernel", str(symlink_primary_bootmnt)
            )
            self.assertNotEqual(proc.returncode, 0)

            symlink_fallback_bootmnt = tmp_path / "symlink-fallback"
            symlink_fallback = (
                symlink_fallback_bootmnt / "other" / "boot" / "x86_64" / "vmlinuz-linux"
            )
            symlink_fallback.parent.mkdir(parents=True)
            symlink_fallback.symlink_to(primary)
            proc = run_bash_function(
                KERNEL_SCRIPT, "find_live_kernel", str(symlink_fallback_bootmnt)
            )
            self.assertNotEqual(proc.returncode, 0)

            ambiguous_bootmnt = tmp_path / "ambiguous"
            self._kernel_fixture(
                ambiguous_bootmnt / "label1" / "boot" / "x86_64" / "vmlinuz-linux",
                "mz",
            )
            self._kernel_fixture(
                ambiguous_bootmnt / "label2" / "boot" / "x86_64" / "vmlinuz-linux",
                "elf",
            )
            proc = run_bash_function(
                KERNEL_SCRIPT, "find_live_kernel", str(ambiguous_bootmnt)
            )
            self.assertNotEqual(proc.returncode, 0)

            bootmnt_link = tmp_path / "bootmnt-link"
            bootmnt_link.symlink_to(bootmnt)
            proc = run_bash_function(
                KERNEL_SCRIPT, "find_live_kernel", str(bootmnt_link)
            )
            self.assertNotEqual(proc.returncode, 0)
            proc = run_bash_function(
                KERNEL_SCRIPT, "find_live_kernel", str(tmp_path / "missing-bootmnt")
            )
            self.assertNotEqual(proc.returncode, 0)

            dropin_dir = root / "etc" / "mkinitcpio.conf.d"
            dropin_dir.mkdir(parents=True)
            dropin = dropin_dir / "archiso.conf"
            dropin.write_text("HOOKS=(base udev memdisk archiso)\n", encoding="utf-8")
            proc = run_bash_function(
                KERNEL_SCRIPT, "install_kernel", str(root), str(bootmnt)
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(dropin.exists())
            self.assertFalse(dropin_dir.exists())
            proc = run_bash_function(
                KERNEL_SCRIPT, "install_kernel", str(root), str(bootmnt)
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            dest = root / "boot" / "vmlinuz-linux"
            self.assertTrue(dest.is_file())
            self.assertFalse(dest.is_symlink())
            self.assertEqual(stat.S_IMODE(dest.stat().st_mode), 0o644)
            self.assertEqual(stat.S_IMODE((root / "boot").stat().st_mode), 0o755)
            self.assertEqual(dest.read_bytes(), primary.read_bytes())
            self.assertTrue(os.access(dest, os.R_OK))
            self.assertEqual(
                sorted(p.name for p in (root / "boot").iterdir()), ["vmlinuz-linux"]
            )
            # mkinitcpio -p linux (initcpio) lee /boot/vmlinuz-linux del target.
            proc = subprocess.run(
                ["bash", "-c", 'test -r "$1/boot/vmlinuz-linux" && test -s "$1/boot/vmlinuz-linux"', "bash", str(root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0)

            # Sobrescritura atomica de un kernel previo valido/no valido.
            (root / "boot" / "vmlinuz-linux").write_bytes(b"old")
            proc = run_bash_function(
                KERNEL_SCRIPT, "install_kernel", str(root), str(bootmnt)
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(dest.read_bytes(), primary.read_bytes())

            symlink_boot_root = self._kernel_target_root(tmp_path / "symlink-boot")
            (symlink_boot_root / "elsewhere").mkdir()
            (symlink_boot_root / "boot").symlink_to(symlink_boot_root / "elsewhere")
            proc = run_bash_function(
                KERNEL_SCRIPT, "install_kernel", str(symlink_boot_root), str(bootmnt)
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((symlink_boot_root / "elsewhere" / "vmlinuz-linux").exists())

            symlink_dest_root = self._kernel_target_root(tmp_path / "symlink-dest")
            (symlink_dest_root / "boot").mkdir()
            outside = tmp_path / "outside-kernel"
            outside.write_bytes(b"outside")
            (symlink_dest_root / "boot" / "vmlinuz-linux").symlink_to(outside)
            proc = run_bash_function(
                KERNEL_SCRIPT, "install_kernel", str(symlink_dest_root), str(bootmnt)
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(outside.read_bytes(), b"outside")

            bad_source_root = self._kernel_target_root(tmp_path / "bad-source")
            bad_source_bootmnt = tmp_path / "bad-source-bootmnt"
            self._kernel_fixture(
                bad_source_bootmnt / "zankouria" / "boot" / "x86_64" / "vmlinuz-linux",
                "text",
            )
            proc = run_bash_function(
                KERNEL_SCRIPT,
                "install_kernel",
                str(bad_source_root),
                str(bad_source_bootmnt),
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((bad_source_root / "boot" / "vmlinuz-linux").exists())

            symlink_dropin_root = self._kernel_target_root(tmp_path / "symlink-dropin")
            symlink_dropin_dir = symlink_dropin_root / "etc" / "mkinitcpio.conf.d"
            symlink_dropin_dir.mkdir()
            outside_dropin = tmp_path / "outside-dropin.conf"
            outside_dropin.write_text("HOOKS=(archiso)\n", encoding="utf-8")
            (symlink_dropin_dir / "archiso.conf").symlink_to(outside_dropin)
            proc = run_bash_function(
                KERNEL_SCRIPT,
                "remove_live_mkinitcpio_dropin",
                str(symlink_dropin_root),
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(outside_dropin.exists())

    def _browser_fixture(self, root: Path) -> None:
        (root / "usr" / "share" / "applications").mkdir(parents=True)
        (root / "etc" / "xdg").mkdir(parents=True)
        (root / "etc" / "skel" / ".config").mkdir(parents=True)
        (root / "usr" / "share" / "applications" / "firefox.desktop").write_text(
            "[Desktop Entry]\nName=Firefox\nExec=firefox %u\n", encoding="utf-8"
        )
        mimeapps = (
            "[Default Applications]\n"
            "text/html=firefox.desktop\n"
            "application/xhtml+xml=firefox.desktop\n"
            "x-scheme-handler/http=firefox.desktop\n"
            "x-scheme-handler/https=firefox.desktop\n"
        )
        (root / "etc" / "xdg" / "mimeapps.list").write_text(mimeapps, encoding="utf-8")
        (root / "etc" / "skel" / ".config" / "mimeapps.list").write_text(mimeapps, encoding="utf-8")
        (root / "etc" / "xdg" / "kdeglobals").write_text(
            "[General]\nBrowserApplication=firefox.desktop\n", encoding="utf-8"
        )

    def test_default_browser_verification_fails_closed(self):
        with tempfile.TemporaryDirectory(prefix="zankouria-browser-verify-") as tmp:
            root = Path(tmp) / "root"
            self._browser_fixture(root)
            proc = run_bash_function(FINALIZE_SCRIPT, "verify_default_browser", str(root))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            cases = (
                ("sin-firefox-desktop", lambda r: (r / "usr/share/applications/firefox.desktop").unlink()),
                ("sin-mimeapps-xdg", lambda r: (r / "etc/xdg/mimeapps.list").unlink()),
                ("sin-mimeapps-skel", lambda r: (r / "etc/skel/.config/mimeapps.list").unlink()),
                ("sin-kdeglobals", lambda r: (r / "etc/xdg/kdeglobals").unlink()),
                (
                    "sin-https",
                    lambda r: (r / "etc/xdg/mimeapps.list").write_text(
                        "[Default Applications]\ntext/html=firefox.desktop\n", encoding="utf-8"
                    ),
                ),
                (
                    "kdeglobals-otro",
                    lambda r: (r / "etc/xdg/kdeglobals").write_text(
                        "[General]\nBrowserApplication=chromium.desktop\n", encoding="utf-8"
                    ),
                ),
            )
            for name, mutate in cases:
                with self.subTest(case=name):
                    case_root = Path(tmp) / name
                    self._browser_fixture(case_root)
                    mutate(case_root)
                    proc = run_bash_function(FINALIZE_SCRIPT, "verify_default_browser", str(case_root))
                    self.assertNotEqual(proc.returncode, 0, name)
                    self.assertIn("ERROR", proc.stderr)

    def test_finalize_root_validation(self):
        proc = run_bash_function(FINALIZE_SCRIPT, "validate_target_root", "/")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("se rechaza", proc.stderr)
        proc = run_bash_function(FINALIZE_SCRIPT, "validate_target_root", "relative/root")
        self.assertNotEqual(proc.returncode, 0)
        with tempfile.TemporaryDirectory(prefix="zankouria-finalize-root-") as tmp:
            root = Path(tmp) / "root"
            (root / "etc").mkdir(parents=True)
            (root / "usr" / "bin").mkdir(parents=True)
            (root / "etc" / "pacman.conf").write_text("[options]\n", encoding="utf-8")
            proc = run_bash_function(FINALIZE_SCRIPT, "validate_target_root", str(root))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout.strip(), str(root.resolve()))

    def _write_pacman_fixture(self, tmp: Path, *, conf: str | None = None, mirror: str | None = None, status: str | None = "repo-status ok\n"):
        base = tmp / "root"
        (base / "etc" / "pacman.d").mkdir(parents=True, exist_ok=True)
        (base / "etc" / "zankouria").mkdir(parents=True, exist_ok=True)
        default_conf = """[options]
SigLevel = Required DatabaseOptional
LocalFileSigLevel = Required
RemoteFileSigLevel = Required

[core]
Include = /etc/pacman.d/mirrorlist

[extra]
Include = /etc/pacman.d/mirrorlist
"""
        (base / "etc" / "pacman.conf").write_text(conf if conf is not None else default_conf, encoding="utf-8")
        (base / "etc" / "pacman.d" / "mirrorlist").write_text(
            mirror if mirror is not None else "Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch\n",
            encoding="utf-8",
        )
        if status is not None:
            (base / "etc" / "zankouria" / "repo-status.txt").write_text(status, encoding="utf-8")
        return base

    def test_verify_pacman_conf_accepts_and_rejects(self):
        with tempfile.TemporaryDirectory(prefix="zankouria-pacman-verify-") as tmp:
            root = self._write_pacman_fixture(Path(tmp))
            proc = run_bash_function(
                FINALIZE_SCRIPT,
                "verify_pacman_conf",
                str(root / "etc" / "pacman.conf"),
                str(root / "etc" / "pacman.d" / "mirrorlist"),
                str(root / "etc" / "zankouria" / "repo-status.txt"),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)

            # Comentarios como los del pacman.conf live endurecido (Agente 10):
            # mencionan [zankouria], file:///opt/zankouria y opciones sin estar activos.
            comments = """# pacman.conf del sistema LIVE de Zankouria (solo live, no del instalado).
# El repositorio [zankouria] vive en /opt/zankouria/repo de esta ISO y exige
# firma de base de datos y de paquetes con la clave pública dev confiada en el
# keyring horneado en build (sin claves privadas en la ISO).
# El sistema instalado NO debe copiar este archivo: no debe heredar
# file:///opt/zankouria ni la confianza en la clave dev (lo sanean los
# instaladores y el repo de producción queda pendiente ZK-030/ZK-031).
# [zankouria]
# Server = file:///opt/zankouria/repo/$arch
# SigLevel = TrustAll
# Include = /etc/pacman.d/mirrorlist
"""
            safe_conf = comments + (root / "etc" / "pacman.conf").read_text(encoding="utf-8")
            safe_conf = safe_conf.replace(
                "Include = /etc/pacman.d/mirrorlist\n",
                "Include = /etc/pacman.d/mirrorlist # file:///opt/zankouria comentario\n",
                1,
            )
            safe_path = Path(tmp) / "comments-safe.conf"
            safe_path.write_text(safe_conf, encoding="utf-8")
            proc = run_bash_function(
                FINALIZE_SCRIPT,
                "verify_pacman_conf",
                str(safe_path),
                str(root / "etc" / "pacman.d" / "mirrorlist"),
                str(root / "etc" / "zankouria" / "repo-status.txt"),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)

            bad_conf = (root / "etc" / "pacman.conf").read_text(encoding="utf-8")
            cases = {
                "zankouria_section": bad_conf + "\n[zankouria]\nServer = file:///opt/zankouria/repo/$arch\n",
                "file_url": bad_conf.replace(
                    "Include = /etc/pacman.d/mirrorlist",
                    "Server = file:///opt/zankouria/repo/$arch",
                    1,
                ),
                "trustall": bad_conf.replace(
                    "SigLevel = Required DatabaseOptional",
                    "SigLevel = TrustAll",
                    1,
                ),
                "optional_sig": bad_conf.replace(
                    "SigLevel = Required DatabaseOptional",
                    "SigLevel = Required DatabaseOptional\nSigLevel = Optional",
                    1,
                ),
                "local_optional": bad_conf.replace(
                    "LocalFileSigLevel = Required",
                    "LocalFileSigLevel = Optional",
                    1,
                ),
                "missing_include": bad_conf.replace("Include = /etc/pacman.d/mirrorlist\n", ""),
                "active_zankouria_comment_prefix": bad_conf + "\n  [zankouria]\n",
                "active_file_url_line": bad_conf + "\nXferCommand = file:///opt/zankouria/repo/$arch\n",
            }
            for name, conf in cases.items():
                with self.subTest(case=name):
                    path = Path(tmp) / f"{name}.conf"
                    path.write_text(conf, encoding="utf-8")
                    proc = run_bash_function(
                        FINALIZE_SCRIPT,
                        "verify_pacman_conf",
                        str(path),
                        str(root / "etc" / "pacman.d" / "mirrorlist"),
                        str(root / "etc" / "zankouria" / "repo-status.txt"),
                    )
                    self.assertNotEqual(proc.returncode, 0, name)
            with tempfile.TemporaryDirectory(prefix="zankouria-pacman-mirror-") as tmp2:
                root2 = self._write_pacman_fixture(Path(tmp2), mirror="# sin servidores\n")
                proc = run_bash_function(
                    FINALIZE_SCRIPT,
                    "verify_pacman_conf",
                    str(root2 / "etc" / "pacman.conf"),
                    str(root2 / "etc" / "pacman.d" / "mirrorlist"),
                    str(root2 / "etc" / "zankouria" / "repo-status.txt"),
                )
                self.assertNotEqual(proc.returncode, 0)
            with tempfile.TemporaryDirectory(prefix="zankouria-pacman-status-") as tmp3:
                root3 = self._write_pacman_fixture(Path(tmp3), status="")
                proc = run_bash_function(
                    FINALIZE_SCRIPT,
                    "verify_pacman_conf",
                    str(root3 / "etc" / "pacman.conf"),
                    str(root3 / "etc" / "pacman.d" / "mirrorlist"),
                    str(root3 / "etc" / "zankouria" / "repo-status.txt"),
                )
                self.assertNotEqual(proc.returncode, 0)
            mirror_cases = [
                ("comment_server_only", "# Server = https://comment.example/$repo/os/$arch\n", 1),
                ("comment_file_ok", "# file:///opt/zankouria/repo/$arch\nServer = https://geo.mirror.pkgbuild.com/$repo/os/$arch\n", 0),
                ("active_file_url", "Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch\nServer = file:///opt/zankouria/repo/$arch\n", 1),
                ("active_https_with_comment", "Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch # comentario\n", 0),
            ]
            for name, mirror_text, expected_rc in mirror_cases:
                with self.subTest(mirror_case=name):
                    with tempfile.TemporaryDirectory(prefix="zankouria-pacman-mirror-case-") as tmp4:
                        root4 = self._write_pacman_fixture(Path(tmp4), mirror=mirror_text)
                        proc = run_bash_function(
                            FINALIZE_SCRIPT,
                            "verify_pacman_conf",
                            str(root4 / "etc" / "pacman.conf"),
                            str(root4 / "etc" / "pacman.d" / "mirrorlist"),
                            str(root4 / "etc" / "zankouria" / "repo-status.txt"),
                        )
                        if expected_rc == 0:
                            self.assertEqual(proc.returncode, 0, proc.stderr)
                        else:
                            self.assertNotEqual(proc.returncode, 0, name)

    def test_write_profile_selection_contract(self):
        proc = run_bash_function(PROFILES_SCRIPT, "validate_target_root", "/")
        self.assertNotEqual(proc.returncode, 0)
        with tempfile.TemporaryDirectory(prefix="zankouria-selection-") as tmp:
            root = Path(tmp) / "root"
            root.mkdir()
            proc = run_bash_function(PROFILES_SCRIPT, "write_profile_selection", str(root))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            selection = root / "etc" / "zankouria" / "profile-selection.json"
            self.assertTrue(selection.is_file())
            self.assertEqual(stat.S_IMODE(selection.stat().st_mode), 0o644)
            data = json.loads(selection.read_text(encoding="utf-8"))
            self.assertEqual(
                set(data),
                {
                    "schema_version",
                    "kind",
                    "status",
                    "source",
                    "created_at",
                    "profiles",
                    "options",
                    "notes",
                },
            )
            self.assertEqual(data["schema_version"], "1.0")
            self.assertEqual(data["kind"], "zankouria.profile-selection")
            self.assertEqual(data["status"], "empty")
            self.assertEqual(data["source"], "calamares")
            self.assertRegex(data["created_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
            self.assertEqual(data["profiles"], [])
            self.assertEqual(data["options"], {"include_optional": False})
            self.assertIsInstance(data["notes"], str)
            self.assertFalse((root / "var" / "lib" / "zankouria" / "profiles").exists())
            legacy = root / "etc" / "zankouria" / "perfiles-pendientes.txt"
            self.assertTrue(legacy.is_file())
            self.assertIn("NO se instalan automaticamente", legacy.read_text(encoding="utf-8"))

    def test_strip_sddm_autologin_user(self):
        with tempfile.TemporaryDirectory(prefix="zankouria-sddm-") as tmp:
            path = Path(tmp) / "10-zankouria.conf"
            path.write_text(
                "[Autologin]\nUser=zankouria\nSession=plasma\nRelogin=false\n\n"
                "[General]\nNumlock=on\nUser=keep-me\n\n[Theme]\nCurrent=zankouria\n",
                encoding="utf-8",
            )
            proc = run_bash_function(FINALIZE_SCRIPT, "strip_autologin_user", str(path))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("User=zankouria", text)
            self.assertIn("Session=plasma", text)
            self.assertIn("Relogin=false", text)
            self.assertIn("[General]\nNumlock=on\nUser=keep-me", text)
            self.assertIn("[Theme]\nCurrent=zankouria", text)
            self.assertIn("[Autologin]", text)

    def test_unmask_live_units_only_removes_exact_dev_null_symlink(self):
        with tempfile.TemporaryDirectory(prefix="zankouria-masks-") as tmp:
            tmp_path = Path(tmp)
            root = tmp_path / "root"
            units = root / "etc" / "systemd" / "system"
            units.mkdir(parents=True)
            live_units = (
                "sshd.service",
                "sshd.socket",
                "getty@tty1.service",
                "serial-getty@ttyS0.service",
            )
            for unit in live_units:
                (units / unit).symlink_to("/dev/null")
            proc = run_bash_function(FINALIZE_SCRIPT, "unmask_live_units", str(root))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            for unit in live_units:
                self.assertFalse(os.path.lexists(units / unit), unit)
            self.assertIn("serial-getty@ttyS0.service", proc.stdout)
            proc = run_bash_function(FINALIZE_SCRIPT, "verify_live_units_clean", str(root))
            self.assertEqual(proc.returncode, 0, proc.stderr)

            # Una máscara residual debe hacer fallar la verificación.
            (units / "serial-getty@ttyS0.service").symlink_to("/dev/null")
            proc = run_bash_function(FINALIZE_SCRIPT, "verify_live_units_clean", str(root))
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("mascara live", proc.stderr)
            (units / "serial-getty@ttyS0.service").unlink()

            # Configuraciones legítimas: archivo regular, symlink a otra unidad
            # y directorio de drop-in no se tocan.
            legit_file = units / "sshd.service"
            legit_file.write_text("[Unit]\n", encoding="utf-8")
            real_unit = tmp_path / "legit.service"
            real_unit.write_text("[Unit]\n", encoding="utf-8")
            (units / "getty@tty1.service").symlink_to(real_unit)
            (units / "custom.service.d").mkdir()
            (units / "custom.service.d" / "override.conf").write_text("[Unit]\n", encoding="utf-8")
            proc = run_bash_function(FINALIZE_SCRIPT, "unmask_live_units", str(root))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(legit_file.is_file() and not legit_file.is_symlink())
            self.assertEqual(legit_file.read_text(encoding="utf-8"), "[Unit]\n")
            self.assertTrue((units / "getty@tty1.service").is_symlink())
            self.assertEqual((units / "getty@tty1.service").resolve(), real_unit.resolve())
            self.assertTrue(real_unit.is_file())
            self.assertTrue((units / "custom.service.d" / "override.conf").is_file())
            proc = run_bash_function(FINALIZE_SCRIPT, "verify_live_units_clean", str(root))
            self.assertEqual(proc.returncode, 0, proc.stderr)

            # Drop-in autologin live residual -> fallo cerrado.
            dropin_dir = units / "getty@tty1.service.d"
            dropin_dir.mkdir()
            dropin = dropin_dir / "autologin.conf"
            dropin.write_text("[Service]\n", encoding="utf-8")
            proc = run_bash_function(FINALIZE_SCRIPT, "verify_live_units_clean", str(root))
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("autologin", proc.stderr)
            dropin.unlink()

            # etc/systemd/system symlink -> fallo cerrado sin tocar fuera.
            bad_root = tmp_path / "bad-root"
            (bad_root / "etc").mkdir(parents=True)
            outside = tmp_path / "outside-systemd"
            outside.mkdir()
            (bad_root / "etc" / "systemd").mkdir()
            (bad_root / "etc" / "systemd" / "system").symlink_to(outside)
            proc = run_bash_function(FINALIZE_SCRIPT, "unmask_live_units", str(bad_root))
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(list(outside.iterdir()), [])

    def test_remove_live_user_launchers_and_verify(self):
        with tempfile.TemporaryDirectory(prefix="zankouria-home-launchers-") as tmp:
            root = Path(tmp) / "root"
            desktop = root / "home" / "tester" / "Desktop"
            desktop.mkdir(parents=True)
            skel = root / "etc" / "skel" / "Desktop"
            skel.mkdir(parents=True)
            for name in ("zankouria-install-calamares.desktop", "zankouria-archinstall.desktop"):
                (desktop / name).write_text("[Desktop Entry]\n", encoding="utf-8")
                (skel / name).write_text("[Desktop Entry]\n", encoding="utf-8")
            legit = desktop / "mi-documento.desktop"
            legit.write_text("[Desktop Entry]\nName=Personal\n", encoding="utf-8")
            # skel lo limpia remove_live_files; el home lo limpia remove_live_user_launchers.
            proc = run_bash_function(FINALIZE_SCRIPT, "remove_live_files", str(root))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            for name in ("zankouria-install-calamares.desktop", "zankouria-archinstall.desktop"):
                self.assertFalse(os.path.lexists(skel / name), name)
            proc = run_bash_function(FINALIZE_SCRIPT, "remove_live_user_launchers", str(root))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            for name in ("zankouria-install-calamares.desktop", "zankouria-archinstall.desktop"):
                self.assertFalse(os.path.lexists(desktop / name), name)
            self.assertTrue(legit.is_file())
            self.assertEqual(legit.read_text(encoding="utf-8"), "[Desktop Entry]\nName=Personal\n")
            proc = run_bash_function(FINALIZE_SCRIPT, "verify_live_launchers_clean", str(root))
            self.assertEqual(proc.returncode, 0, proc.stderr)

            # Lanzador live residual -> fallo cerrado.
            (desktop / "zankouria-archinstall.desktop").write_text("[Desktop Entry]\n", encoding="utf-8")
            proc = run_bash_function(FINALIZE_SCRIPT, "verify_live_launchers_clean", str(root))
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("lanzador live", proc.stderr)
            (desktop / "zankouria-archinstall.desktop").unlink()
            # Symlink inesperado con nombre live -> fallo cerrado sin tocar destino.
            outside = Path(tmp) / "outside.desktop"
            outside.write_text("legitimo\n", encoding="utf-8")
            (desktop / "zankouria-install-calamares.desktop").symlink_to(outside)
            proc = run_bash_function(FINALIZE_SCRIPT, "remove_live_user_launchers", str(root))
            self.assertNotEqual(proc.returncode, 0)
            self.assertTrue(outside.is_file())
            self.assertTrue((desktop / "zankouria-install-calamares.desktop").is_symlink())

    def test_finalize_target_end_to_end_with_fake_chroot(self):
        with tempfile.TemporaryDirectory(prefix="zankouria-finalize-e2e-") as tmp:
            tmp_path = Path(tmp)
            root = tmp_path / "root"
            (root / "etc" / "pacman.d").mkdir(parents=True)
            (root / "etc" / "zankouria").mkdir(parents=True)
            (root / "etc" / "sddm.conf.d").mkdir(parents=True)
            (root / "etc" / "systemd" / "system" / "serial-getty@ttyS0.service.d").mkdir(parents=True)
            (root / "etc" / "sudoers.d").mkdir(parents=True)
            (root / "etc" / "calamares").mkdir(parents=True)
            (root / "usr" / "bin").mkdir(parents=True)
            (root / "usr" / "local" / "bin").mkdir(parents=True)
            (root / "usr" / "share" / "zankouria" / "keys").mkdir(parents=True)
            self._browser_fixture(root)
            (root / "opt" / "zankouria" / "repo" / "x86_64").mkdir(parents=True)
            user_desktop = root / "home" / "tester" / "Desktop"
            user_desktop.mkdir(parents=True)
            (user_desktop / "zankouria-install-calamares.desktop").write_text("[Desktop Entry]\n", encoding="utf-8")
            (user_desktop / "zankouria-archinstall.desktop").write_text("[Desktop Entry]\n", encoding="utf-8")
            (user_desktop / "mi-archivo.desktop").write_text("[Desktop Entry]\nName=Personal\n", encoding="utf-8")
            (root / "etc" / "pacman.conf").write_text(
                """# pacman.conf del sistema LIVE de Zankouria (solo live, no del instalado).
# El repositorio [zankouria] vive en /opt/zankouria/repo de esta ISO y exige
# firma de base de datos y de paquetes con la clave pública dev confiada en el
# keyring horneado en build (sin claves privadas en la ISO).
# El sistema instalado NO debe copiar este archivo: no debe heredar
# file:///opt/zankouria ni la confianza en la clave dev (lo sanean los
# instaladores y el repo de producción queda pendiente ZK-030/ZK-031).
[options]
SigLevel = Required DatabaseOptional
LocalFileSigLevel = Required
RemoteFileSigLevel = Required

[core]
Include = /etc/pacman.d/mirrorlist

[extra]
Include = /etc/pacman.d/mirrorlist

[zankouria]
SigLevel = Required DatabaseRequired
Server = file:///opt/zankouria/repo/$arch
""",
                encoding="utf-8",
            )
            (root / "etc" / "pacman.d" / "mirrorlist").write_text(
                "Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch\n", encoding="utf-8"
            )
            (root / "etc" / "pacman.d" / "gnupg").mkdir()
            (root / "etc" / "pacman.d" / "gnupg" / "pubring.gpg").write_text("dev", encoding="utf-8")
            (root / "etc" / "sddm.conf.d" / "10-zankouria.conf").write_text(
                "[Autologin]\nUser=zankouria\nSession=plasma\nRelogin=false\n\n[General]\nNumlock=on\n",
                encoding="utf-8",
            )
            (root / "etc" / "sddm.conf.d" / "10-zankouria-theme.conf").write_text(
                "[Theme]\nCurrent=zankouria\n", encoding="utf-8"
            )
            (root / "etc" / "systemd" / "system" / "serial-getty@ttyS0.service.d" / "autologin.conf").write_text(
                "[Service]\n", encoding="utf-8"
            )
            for mask in (
                "sshd.service",
                "sshd.socket",
                "getty@tty1.service",
                "serial-getty@ttyS0.service",
            ):
                (root / "etc" / "systemd" / "system" / mask).symlink_to("/dev/null")
            (root / "etc" / "sudoers.d" / "10-zankouria-live").write_text("zankouria ALL=...\n", encoding="utf-8")
            (root / "etc" / "fstab").write_text("# fstab\n", encoding="utf-8")
            (root / "etc" / "machine-id").write_text("0123456789abcdef0123456789abcdef\n", encoding="utf-8")
            (root / "etc" / "mkinitcpio.d").mkdir(parents=True)
            (root / "etc" / "mkinitcpio.d" / "linux.preset").write_text(
                'ALL_config="/etc/mkinitcpio.conf"\n', encoding="utf-8"
            )
            (root / "boot").mkdir()
            kernel_data = bytearray(1024)
            kernel_data[0:2] = b"MZ"
            kernel_data[0x202:0x206] = b"HdrS"
            (root / "boot" / "vmlinuz-linux").write_bytes(bytes(kernel_data))
            (root / "boot" / "initramfs-linux.img").write_bytes(b"initramfs-fixture\n")
            (root / "etc" / "mkinitcpio.conf").write_text(
                "HOOKS=(base udev autodetect microcode modconf kms keyboard block filesystems fsck)\n",
                encoding="utf-8",
            )
            (root / "etc" / "calamares" / "settings.conf").write_text("branding: zankouria\n", encoding="utf-8")
            (root / "usr" / "bin" / "calamares").write_text("#!/bin/sh\n", encoding="utf-8")
            (root / "usr" / "share" / "zankouria" / "keys" / "zankouria-dev.gpg").write_text("dev", encoding="utf-8")
            (root / "opt" / "zankouria" / "repo" / "x86_64" / "pkg").write_text("x", encoding="utf-8")

            helper = root / "usr" / "local" / "bin" / "zankouria-sanitize-installed-pacman"
            helper.write_text(
                """#!/usr/bin/env python3
import re, sys
from pathlib import Path
root = Path(sys.argv[1])
conf = root / "etc" / "pacman.conf"
lines = conf.read_text(encoding="utf-8").splitlines(keepends=True)
out, skip = [], False
for line in lines:
    if re.match(r"^\\s*\\[zankouria\\]\\s*$", line):
        skip = True
        continue
    if skip and re.match(r"^\\s*\\[", line):
        skip = False
    if skip:
        continue
    out.append(line)
conf.write_text("".join(out), encoding="utf-8")
status = root / "etc" / "zankouria" / "repo-status.txt"
status.parent.mkdir(parents=True, exist_ok=True)
status.write_text("Sin repo Zankouria de produccion configurado (ZK-030).\\n", encoding="utf-8")
""",
                encoding="utf-8",
            )
            helper.chmod(0o755)

            proc = subprocess.run(
                ["bash", str(PROFILES_SCRIPT), str(root)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

            state = tmp_path / "chroot-state.json"
            required = [
                "zankouria-base", "zankouria-cli", "zankouria-profiles",
                "zankouria-branding", "zankouria-wallpapers", "zankouria-kde-theme",
                "networkmanager", "wpa_supplicant", "plasma-nm", "bluez",
                "bluez-utils", "bluedevil", "firefox", "sddm", "sudo", "linux",
                "mkinitcpio", "linux-firmware", "kdialog", "plasma-desktop", "intel-ucode",
            ]
            live_only = [
                "archiso", "mkinitcpio-archiso", "mkinitcpio-nfs-utils", "nbd",
                "archinstall", "zankouria-calamares-config", "zankouria-calamares",
                "syslinux", "zankouria-keyring", "kpmcore", "yaml-cpp",
                "squashfs-tools", "rsync", "arch-install-scripts", "git",
                "python-pip", "python-pydantic", "python-textual",
                "python-cryptography", "python-wheel", "python-typing_extensions",
                "python-pyparted", "uv", "grim", "libpwquality", "cracklib",
            ]
            state.write_text(json.dumps(required + live_only), encoding="utf-8")
            log = tmp_path / "chroot.log"
            fake_chroot = tmp_path / "bin" / "chroot"
            fake_chroot.parent.mkdir()
            fake_chroot.write_text(
                """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
root = Path(sys.argv[1])
args = sys.argv[2:]
with open(os.environ["FAKE_CHROOT_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps(args) + "\\n")
state_path = Path(os.environ["FAKE_CHROOT_STATE"])
installed = set(json.loads(state_path.read_text(encoding="utf-8")))
if args[:2] == ["/usr/bin/pacman", "-Qq"]:
    sys.exit(0 if args[2] in installed else 1)
if args[:2] == ["/usr/bin/pacman", "-R"]:
    pkg = args[-1]
    installed.discard(pkg)
    state_path.write_text(json.dumps(sorted(installed)), encoding="utf-8")
    if pkg == "zankouria-calamares-config":
        (root / "etc" / "calamares" / "settings.conf").unlink(missing_ok=True)
    if pkg == "zankouria-calamares":
        (root / "usr" / "bin" / "calamares").unlink(missing_ok=True)
    sys.exit(0)
if args[:1] == ["/usr/bin/pacman-key"]:
    sys.exit(0)
if args[:1] == ["/usr/bin/systemctl"]:
    sys.exit(0)
if args[:1] == ["/usr/lib/zankouria/hardware/mkinitcpio-check"]:
    sys.exit(0)
sys.stderr.write("comando inesperado: " + repr(args) + "\\n")
sys.exit(1)
""",
                encoding="utf-8",
            )
            fake_chroot.chmod(0o755)
            env = {
                **os.environ,
                "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
                "FAKE_CHROOT_STATE": str(state),
                "FAKE_CHROOT_LOG": str(log),
            }
            proc = subprocess.run(
                ["bash", str(FINALIZE_SCRIPT), str(root)],
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            conf = (root / "etc" / "pacman.conf").read_text(encoding="utf-8")
            active_conf = active_config_text(conf)
            self.assertNotIn("[zankouria]", active_conf)
            self.assertNotIn("file:///opt/zankouria", active_conf)
            self.assertIn("# El repositorio [zankouria]", conf)
            self.assertIn("# file:///opt/zankouria", conf)
            selection = json.loads(
                (root / "etc" / "zankouria" / "profile-selection.json").read_text(encoding="utf-8")
            )
            self.assertEqual(selection["status"], "empty")
            self.assertEqual(selection["source"], "calamares")
            self.assertFalse((root / "etc" / "sddm.conf.d" / "10-zankouria.conf").read_text(
                encoding="utf-8"
            ).count("User=zankouria"))
            self.assertIn("[Theme]", (root / "etc" / "sddm.conf.d" / "10-zankouria-theme.conf").read_text(encoding="utf-8"))
            self.assertFalse((root / "etc" / "sudoers.d" / "10-zankouria-live").exists())
            self.assertFalse((root / "usr" / "share" / "zankouria" / "keys" / "zankouria-dev.gpg").exists())
            self.assertFalse((root / "usr" / "local" / "bin" / "zankouria-sanitize-installed-pacman").exists())
            self.assertFalse((root / "opt" / "zankouria" / "repo").exists())
            self.assertFalse((root / "etc" / "pacman.d" / "gnupg").exists())
            self.assertFalse((root / "etc" / "calamares" / "settings.conf").exists())
            self.assertFalse((root / "usr" / "bin" / "calamares").exists())
            for mask in (
                "sshd.service",
                "sshd.socket",
                "getty@tty1.service",
                "serial-getty@ttyS0.service",
            ):
                self.assertFalse(
                    os.path.lexists(root / "etc" / "systemd" / "system" / mask), mask
                )
            self.assertFalse(
                (root / "etc" / "systemd" / "system" / "serial-getty@ttyS0.service.d" / "autologin.conf").exists()
            )
            self.assertFalse(os.path.lexists(user_desktop / "zankouria-install-calamares.desktop"))
            self.assertFalse(os.path.lexists(user_desktop / "zankouria-archinstall.desktop"))
            self.assertTrue((user_desktop / "mi-archivo.desktop").is_file())
            self.assertTrue((root / "usr" / "share" / "applications" / "firefox.desktop").is_file())
            self.assertIn("firefox.desktop", (root / "etc" / "xdg" / "mimeapps.list").read_text(encoding="utf-8"))
            self.assertIn("firefox.desktop", (root / "etc" / "skel" / ".config" / "mimeapps.list").read_text(encoding="utf-8"))
            self.assertIn("BrowserApplication=firefox.desktop", (root / "etc" / "xdg" / "kdeglobals").read_text(encoding="utf-8"))
            remaining = set(json.loads(state.read_text(encoding="utf-8")))
            self.assertTrue(set(required).issubset(remaining))
            self.assertFalse(set(live_only) & remaining)
            calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            self.assertIn(["/usr/bin/pacman-key", "--init"], calls)
            self.assertIn(["/usr/bin/pacman-key", "--populate", "archlinux"], calls)
            self.assertIn(["/usr/bin/systemctl", "set-default", "graphical.target"], calls)


if __name__ == "__main__":
    unittest.main()
