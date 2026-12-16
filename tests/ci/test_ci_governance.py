#!/usr/bin/env python3
"""Static contract for the single always-on hosted CI gate in zankouria-packages."""

import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS_DIR = ROOT / ".github" / "workflows"
WORKFLOW_CI = WORKFLOWS_DIR / "ci.yml"
WORKFLOW_CLEAN = WORKFLOWS_DIR / "clean-chroot-build.yml"
MAKEFILE = ROOT / "Makefile"
REQUIRED_CHECK = (
    "validacion-hosted-no-release (ubuntu-latest + contenedor sin privilegios; "
    "NO clean chroot/build)"
)


def load_workflow(path):
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or "jobs" not in doc:
        raise AssertionError(f"{path} no es un workflow YAML con jobs")
    return doc


def trigger(doc):
    for key in ("on", True):
        if key in doc:
            return doc[key]
    raise AssertionError("trigger ausente")


def walk_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(key, str):
                yield key
            yield from walk_strings(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from walk_strings(value)


class CiGovernanceTest(unittest.TestCase):
    def setUp(self):
        self.doc = load_workflow(WORKFLOW_CI)
        self.job = self.doc["jobs"]["validate-hosted-nonrelease"]
        self.steps = self.job["steps"]

    def test_only_reviewed_workflows_exist(self):
        files = sorted(
            path.name for path in WORKFLOWS_DIR.iterdir() if path.is_file()
        )
        self.assertEqual(files, ["ci.yml", "clean-chroot-build.yml"])

    def test_hosted_gate_is_always_on_single_job_check(self):
        trig = trigger(self.doc)
        self.assertEqual(set(trig.keys()), {"push", "pull_request"})
        for value in trig.values():
            self.assertIsNone(value)
        self.assertEqual(self.doc.get("permissions"), {})
        self.assertEqual(
            self.doc.get("concurrency"),
            {"group": "packages-ci-${{ github.ref }}", "cancel-in-progress": True},
        )
        self.assertEqual(list(self.doc["jobs"].keys()), ["validate-hosted-nonrelease"])
        self.assertEqual(self.job.get("name"), REQUIRED_CHECK)
        self.assertEqual(self.job.get("runs-on"), "ubuntu-latest")
        self.assertEqual(self.job.get("permissions"), {"contents": "read"})
        self.assertEqual(self.job.get("timeout-minutes"), 15)
        self.assertNotIn("if", self.job)
        self.assertNotIn("environment", self.job)
        self.assertNotIn("continue-on-error", self.job)
        image = self.job["container"]["image"]
        self.assertRegex(image, r"^archlinux@sha256:[0-9a-f]{64}$")
        self.assertNotIn("options", self.job["container"])
        for step in self.steps:
            self.assertNotIn("continue-on-error", step)
            self.assertNotIn("if", step)

    def test_hosted_steps_run_all_required_suites_as_non_root(self):
        checkout = self.steps[0]
        self.assertRegex(checkout["uses"], r"^actions/checkout@[0-9a-f]{40}$")
        self.assertEqual(checkout.get("with"), {"persist-credentials": False, "fetch-depth": 1})
        for step in self.steps:
            if "uses" in step:
                self.assertRegex(step["uses"], r"^actions/checkout@[0-9a-f]{40}$")
            if "run" in step:
                self.assertNotIn("${{", step["run"])
        runs = "\n".join(step.get("run", "") for step in self.steps)
        for token in (
            "make test test-coverage",
            "make validate",
            "python3 -m unittest discover -s tests/ci -v",
            "su builder -s /bin/bash",
        ):
            self.assertIn(token, runs)
        joined = "\n".join(walk_strings(self.doc)).lower()
        for token in (
            "pull_request_target",
            "secrets.",
            "self-hosted",
            "--privileged",
            "--network host",
            "docker run",
            "upload-artifact",
            "download-artifact",
            "gh release",
            "git push",
        ):
            self.assertNotIn(token, joined)

    def test_makefile_required_suites_cover_unit_pkgbuilds_and_pacman_policy(self):
        makefile = MAKEFILE.read_text(encoding="utf-8")
        for token in (
            "test:\n\tpython3 -m unittest discover -s tests/unit -v",
            "validate: validate-pacman",
            "validate-pacman-conf",
            "tests/ci/fixtures/pacman/upstream.conf",
            "tests/ci/fixtures/pacman/zankouria.conf",
            "coverage run --source=packages/tools/zankouria-cli/zankourialib",
        ):
            self.assertIn(token, makefile)

    def test_clean_chroot_workflow_is_main_only_manual_fail_closed(self):
        doc = load_workflow(WORKFLOW_CLEAN)
        trig = trigger(doc)
        self.assertEqual(list(trig.keys()), ["workflow_dispatch"])
        self.assertEqual(list(doc["jobs"].keys()), ["contract-gate"])
        job = doc["jobs"]["contract-gate"]
        self.assertEqual(job.get("if"), "${{ github.ref == 'refs/heads/main' }}")
        self.assertEqual(job.get("runs-on"), "ubuntu-latest")
        self.assertEqual(job.get("env", {}).get("ZANKOURIA_CLEAN_CHROOT_BUILD_ENABLED"), "false")
        joined = "\n".join(walk_strings(doc)).lower()
        for token in ("pull_request", "pull_request_target", "secrets.", "self-hosted", "upload-artifact"):
            self.assertNotIn(token, joined)
        gate = next(
            step["run"]
            for step in job["steps"]
            if "clean_chroot_contract.py gate" in step.get("run", "")
        )
        self.assertIn("--build-enabled", gate)


if __name__ == "__main__":
    unittest.main()
