#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 The OSverflow Project
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ElementTree
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LYRIQ_PLATFORM_SUPPORT = ROOT / "features/lyriq-platform-support/manifest.json"
LYRIQ_LOCAL_MANIFEST = ROOT / "devices/motorola/lyriq/local_manifests/osverflow-lyriq.xml"

REQUIRED = (
    "README.md",
    "LICENSE",
    "NOTICE",
    "docs/SOURCE_RELEASE_RC1.md",
    "docs/LICENSE_AUDIT.md",
    "SECURITY.md",
    "RELEASE_CHECKLIST.md",
    "devices/motorola/lyriq/support.json",
    "devices/motorola/lyriq/local_manifests/osverflow-lyriq.xml",
    "features/lyriq-platform-support/manifest.json",
    "features/lyriq-platform-support/NOTICE",
    "features/lyriq-platform-support/LICENSE.libsepol",
    "features/lyriq-platform-support/LICENSE.dng_sdk",
    "features/lyriq-platform-support/LICENSE.libjxl",
    "features/tailscadble/verify_export.py",
    "features/gmscompat/manifest.json",
    "features/gmscompat/NOTICE",
    "features/gmscompat/LICENSE.grapheneos-gmscompat",
    "features/craftedg/src/org/osverflow/craftedg/scopedkeystore/ScopedKeyStore.java",
    "features/craftedg/test/org/osverflow/craftedg/scopedkeystore/ScopedKeyStoreTest.java",
    "features/privacy-lock/patches/0001-frameworks-base-privacy-lock.patch",
    "features/cellular-service-controls/patches/0001-telephony-sms-access-gate.patch",
    "features/cellular-service-controls/patches/0002-teleservice-call-access-gate.patch",
    "features/cellular-service-controls/patches/0003-settings-cellular-service-controls.patch",
    "features/security-suite-05678/patches/0002-frameworks-base-inactivity-reboot.patch",
    "features/security-suite-05678/patches/0003-frameworks-base-compatibility-profiles.patch",
    "features/security-suite-05678/patches/0004-settings-compatibility-profiles.patch",
)

SPDX_REQUIRED = (
    "verify_release.py",
    "tools/verify_android_patches.sh",
    "features/tailscadble/verify_export.py",
    "features/craftedg/src/org/osverflow/craftedg/scopedkeystore/ScopedKeyStore.java",
    "features/craftedg/test/org/osverflow/craftedg/scopedkeystore/ScopedKeyStoreTest.java",
)

PATCH_SPDX_REQUIRED = (
    "features/cellular-service-controls/patches/0003-settings-cellular-service-controls.patch",
    "features/security-suite-05678/patches/0002-frameworks-base-inactivity-reboot.patch",
    "features/security-suite-05678/patches/0003-frameworks-base-compatibility-profiles.patch",
    "features/security-suite-05678/patches/0004-settings-compatibility-profiles.patch",
)

FORBIDDEN_SUFFIXES = {
    ".img", ".bin", ".zip", ".apk", ".apex", ".pk8", ".pem", ".key",
    ".p12", ".pfx", ".jks", ".keystore", ".der", ".class",
}

TEXT_PATTERNS = (
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "private key"),
    (re.compile(r"LPA:1\$", re.IGNORECASE), "eSIM activation code"),
    (re.compile(r"[A-Za-z]:\\Users\\[^\\\s]+", re.IGNORECASE), "local Windows path"),
    (re.compile(r"/mnt/(?:buildrouter|[a-z])/(?:Users/)?[^\s]+", re.IGNORECASE), "local build path"),
    (re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{160,}={0,2}(?![A-Za-z0-9+/])"), "long base64 payload"),
    (re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{96,}(?![0-9A-Fa-f])"), "long hex payload"),
)

GMSCOMPAT_FORBIDDEN = (
    "GmsCompatIntegrity",
    "PifKeyStore",
    "PlayIntegritySpoof",
    "TrickyStore",
    "KeyBox",
    "CertificateHacker",
    "spoofBuild",
    "spoofSignature",
    "ro.build.version.security_patch",
)


def run(*args: str, cwd: Path | None = None) -> str:
    result = subprocess.run(
        args,
        cwd=cwd,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    if result.returncode:
        raise SystemExit(f"command failed ({result.returncode}): {' '.join(args)}\n{result.stdout}")
    return result.stdout


def verify_tree() -> None:
    for relative in REQUIRED:
        if not (ROOT / relative).is_file():
            raise SystemExit(f"missing required file: {relative}")

    for path in ROOT.rglob("*"):
        if ".git" in path.parts or not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if path.is_symlink():
            raise SystemExit(f"symlink not allowed: {relative}")
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            raise SystemExit(f"binary/key artifact not allowed: {relative}")
        data = path.read_bytes()
        if b"\x00" in data:
            raise SystemExit(f"binary content not allowed: {relative}")
        text = data.decode("utf-8")
        for pattern, label in TEXT_PATTERNS:
            if pattern.search(text):
                raise SystemExit(f"{label} detected in {relative}")

    for patch in ROOT.rglob("*.patch"):
        if "diff --git " not in patch.read_text(encoding="utf-8"):
            raise SystemExit(f"invalid or empty patch: {patch.relative_to(ROOT)}")


def verify_device_metadata() -> None:
    support = json.loads(
        (ROOT / "devices/motorola/lyriq/support.json").read_text(encoding="utf-8")
    )
    assert support["device"]["codename"] == "lyriq"
    assert support["device"]["models"] == ["XT2303-2"]
    assert support["support_status"] == "release-candidate"
    assert support["required_stock_baseline"] == "V1TLS35.73-60-3-14"
    assert support["hardware_prebuilt_source_build"] == "V1TLS35.73-60-3-10/40dcc-72d036"
    assert support["stock_input_contracts"] == [
        "V1TLS35.73-60-3-10/40dcc-72d036",
        "V1TLS35.73-60-3-14/89e5f-45c91",
    ]
    device_source_repository = "https://github.com/GPLaider/android_device_motorola_lyriq"
    device_source_commit = "5eab908054b184268bee7b11d6e93841c0b27f68"
    assert support["device_source_repository"] == device_source_repository
    assert support["device_source_commit"] == device_source_commit
    assert support["stock_input_extractor"] == (
        f"{device_source_repository}/blob/{device_source_commit}/tools/extract_stock.py"
    )
    assert support["kernel_source_reference"] == (
        f"{device_source_repository}/blob/{device_source_commit}/kernel-source-reference.json"
    )
    assert support["source_manifest"] == {
        "lineage_repository": "https://github.com/LineageOS/android",
        "lineage_commit": "5c3bbcbf9364c096cbe9a361af998e0bc398bdc6",
        "local_manifest": "local_manifests/osverflow-lyriq.xml",
        "platform_support_manifest": "../../../features/lyriq-platform-support/manifest.json",
    }
    assert support["bootloader"]["unlock_required"] is True
    assert support["bootloader"]["relocking_supported"] is False
    assert support["build"] == {
        "type": "user",
        "framework_security_patch": "2026-08-01",
        "vendor_security_patch": "2026-08-01",
    }
    assert support["private_production_candidate"] == {
        "status": "static-validated-not-device-accepted",
        "fingerprint": "motorola/osverflow_lyriq/lyriq:16/BP4A.251205.006/OSVLYRIQRC1:user/release-keys",
        "unsigned_target_files_sha256": "a5914c1e389bfe970c26aaf3c63bea1644cd79d1b3ce5a299894f01105ac87c6",
        "signed_target_files_sha256": "084e2c3ea6e3da956d7f6245df3925e83b932300604860eb714b2b999d37aebf",
        "signed_target_files_size": 3455169484,
        "ota_sha256": "740d3a5896845116a02d3b70a323d87413dc4118f159a5849eef5c484d5eb502",
        "ota_size": 1495352281,
        "runtime_accepted": False,
    }
    assert support["public_install_artifact"] is None


def verify_lyriq_platform_support() -> None:
    manifest = json.loads(LYRIQ_PLATFORM_SUPPORT.read_text(encoding="utf-8"))
    expected = {
        "build/make": (
            "5a841be38fec92de9a8a408cf5812ca748ccc02e",
            "patches/0001-build-make-preserve-hybrid-payloads.patch",
            "f4f067477f5efbc44dc953e4ee77436d96adb9ef15e35f63f9e70b109b2c0c8b",
            "Apache-2.0",
        ),
        "device/lineage/sepolicy": (
            "c6e972cf4ff9bd472052b29cf8eae7bc3e70d378",
            "patches/0002-lineage-sepolicy-avoid-stock-camera-property-duplicate.patch",
            "2c54ed183416acddd9a44297cb1b9eba48a421202bb7dc269748b144ab725919",
            "Apache-2.0",
        ),
        "external/selinux": (
            "085c131ad1b984bfa8ffdafee7a976e9d89f403c",
            "patches/0003-libsepol-merge-cil-xperm-rules.patch",
            "a58760d89da554cb445b57fa2e1542a7e505ce63a6f3e9242b15e133c37fbe55",
            "LGPL-2.1-only",
        ),
        "packages/modules/Telephony": (
            "6175c04a2cb3254455c58c9c653dc36a8a7e6dac",
            "patches/0004-telephony-metrics-vendor-compat-shim.patch",
            "a9009d6eb8e143999310c632c71c67c331b78b78e729e10e0079712fce9588ef",
            "Apache-2.0",
        ),
        "external/dng_sdk": (
            "60de57ba9f18dd6366914ad74580063fe102c87c",
            "patches/0005-dng-sdk-avoid-vendor-variant.patch",
            "7173f9b12a051b5db2e3d440358cff2777544c346e2f292d3c12b1367e554a19",
            "LicenseRef-Adobe-DNG-SDK",
        ),
        "external/libjxl": (
            "4365ed52860edc6898277200c9bb41971f005e11",
            "patches/0006-libjxl-avoid-vendor-variant.patch",
            "1a8ee7060161167738760ce789612cf3d2a33753115d3b6a27059c8db9e58117",
            "BSD-3-Clause",
        ),
    }
    if (
        manifest.get("schema") != 1
        or manifest.get("status") != "source-closure-rc"
        or manifest.get("lineage_manifest_commit")
        != "5c3bbcbf9364c096cbe9a361af998e0bc398bdc6"
    ):
        raise SystemExit("invalid Lyriq platform-support manifest identity")
    entries = manifest.get("patches")
    if not isinstance(entries, list) or len(entries) != len(expected):
        raise SystemExit("unexpected Lyriq platform-support patch count")
    seen: set[str] = set()
    for entry in entries:
        project = entry.get("project")
        if not isinstance(project, str) or project in seen or project not in expected:
            raise SystemExit(f"invalid Lyriq platform-support project: {project}")
        base, relative, digest, license_id = expected[project]
        if entry != {
            "project": project,
            "base": base,
            "patch": relative,
            "sha256": digest,
            "license": license_id,
        }:
            raise SystemExit(f"unexpected Lyriq platform-support contract: {project}")
        path = LYRIQ_PLATFORM_SUPPORT.parent / relative
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Lyriq platform-support patch mismatch: {relative}")
        seen.add(project)

    root = ElementTree.parse(LYRIQ_LOCAL_MANIFEST).getroot()
    remotes = {item.get("name"): item.get("fetch") for item in root.findall("remote")}
    if remotes != {
        "osverflow": "https://github.com/GPLaider/",
        "osverflow-github": "https://github.com/",
    }:
        raise SystemExit("unexpected Lyriq local-manifest remotes")
    projects = {
        item.get("path"): (
            item.get("name"), item.get("remote"), item.get("revision")
        )
        for item in root.findall("project")
    }
    expected_projects = {
        "frameworks/base": ("android_frameworks_base", "osverflow", "bea569fa0a649761c60dff25721ff6a394d628f4"),
        "packages/apps/Settings": ("android_packages_apps_Settings", "osverflow", "ceb03d32cc09715478882fa20b95048080391b89"),
        "packages/apps/LineageParts": ("android_packages_apps_LineageParts", "osverflow", "a0953214c66bc7b3b13a0e0ee7265e18ab05b0da"),
        "frameworks/opt/telephony": ("android_frameworks_opt_telephony", "osverflow", "c103c81b1fe48e631c4db45d01bebfa591baa4e0"),
        "packages/services/Telephony": ("android_packages_services_Telephony", "osverflow", "62672d24a7b68087a936491e0252606149ec92f5"),
        "art": ("platform_art", "osverflow", "da85b33a7966101f6343682c9ecd2746fc2e5b94"),
        "bionic": ("android_bionic", "osverflow", "02f23c97ad27ecc6765e6a0735fb815036eb6518"),
        "frameworks/native": ("android_frameworks_native", "osverflow", "ffc80d6dfc78d1e30ff8e44382f97b8a90bb6844"),
        "libcore": ("platform_libcore", "osverflow", "8ca27e355130e791f0ea5a080b280dcbe6d3b59d"),
        "packages/modules/AppSearch": ("platform_packages_modules_AppSearch", "osverflow", "253df67d7818ec9acd8854dd467c5e859ae0dcb4"),
        "packages/modules/Bluetooth": ("android_packages_modules_Bluetooth", "osverflow", "aebc9f6a69d4b02cbf5a3a608a6b68ec39ed5943"),
        "packages/modules/ConfigInfrastructure": ("platform_packages_modules_ConfigInfrastructure", "osverflow", "a811ab9fff01575bd32763a4b509240cdd4612b4"),
        "packages/modules/Connectivity": ("android_packages_modules_Connectivity", "osverflow", "02623a818d6219c21141f9e135c2cc6a281d8b42"),
        "packages/modules/Nfc": ("android_packages_modules_Nfc", "osverflow", "f9fc833be9104361a71154f77a9a2b388352c405"),
        "packages/modules/Permission": ("android_packages_modules_Permission", "osverflow", "7b80dfd894882e5fa2db4042945b5e2c64411621"),
        "packages/modules/StatsD": ("platform_packages_modules_StatsD", "osverflow", "b501614f6cc378daaf9af632962d28b64dabe25b"),
        "packages/providers/DownloadProvider": ("android_packages_providers_DownloadProvider", "osverflow", "609d668b2322f5b4ac9e6bac3c5fcb34b8034b21"),
        "system/tools/aidl": ("platform_system_tools_aidl", "osverflow", "86e7e9feab1397746e8cbadedd533d56aa40ec9f"),
        "packages/modules/adb": ("android_packages_modules_adb", "osverflow", "5ce3394357cfbe653f9ad8d26e3cf7e084ff0186"),
        "system/sepolicy": ("android_system_sepolicy", "osverflow", "32cc000f9c8b2ae02a40ea8776f9605433ef672d"),
        "build/make": ("android_build", "osverflow", "f9979c84a31055c81c97431db2bed8efd70d58e5"),
        "device/lineage/sepolicy": ("android_device_lineage_sepolicy", "osverflow", "c10227c7c2eca995a8cc9a0db66a9c1b4c424e11"),
        "external/selinux": ("platform_external_selinux", "osverflow", "7af9d71b66d931529aae2ebf6215c822f86a61ff"),
        "packages/modules/Telephony": ("platform_packages_modules_Telephony", "osverflow", "c60e8f732aac19e49e8cc34603beac925131c607"),
        "external/dng_sdk": ("android_external_dng_sdk", "osverflow", "46c1e1d5107336aa923103f0da0cf2b4ed960022"),
        "external/libjxl": ("android_external_libjxl", "osverflow", "537d13c09a4a7866f9fd35e2b3a058af21d8859d"),
        "device/motorola/lyriq": ("android_device_motorola_lyriq", "osverflow", "refs/heads/lyriq-bp4a"),
        "packages/apps/GmsCompat": ("VoltageOS/packages_apps_GmsCompat", "osverflow-github", "ec541b9f7ff42faad5aa553e4bb255014aec2527"),
        "external/GmsCompatConfig": ("GrapheneOS/platform_external_GmsCompatConfig", "osverflow-github", "87b8bc336cc6aca7fe480cfcc98aaaeecfd7eb6a"),
        "external/AppCompatConfig": ("GrapheneOS/platform_external_AppCompatConfig", "osverflow-github", "6e90a551fdd9b92739076b3916c1cdee944faaa4"),
        "packages/apps/AppCompatConfig": ("GrapheneOS/platform_packages_apps_AppCompatConfig", "osverflow-github", "4bcc537aea249d2caf16c5f0425437dde175f979"),
    }
    if projects != expected_projects:
        raise SystemExit("unexpected Lyriq local-manifest project pins")

    removed = {item.get("name") for item in root.findall("remove-project")}
    expected_removed = {
        "LineageOS/android_frameworks_base",
        "LineageOS/android_packages_apps_Settings",
        "LineageOS/android_packages_apps_LineageParts",
        "LineageOS/android_frameworks_opt_telephony",
        "LineageOS/android_packages_services_Telephony",
        "platform/art",
        "LineageOS/android_bionic",
        "LineageOS/android_frameworks_native",
        "platform/libcore",
        "platform/packages/modules/AppSearch",
        "LineageOS/android_packages_modules_Bluetooth",
        "platform/packages/modules/ConfigInfrastructure",
        "LineageOS/android_packages_modules_Connectivity",
        "LineageOS/android_packages_modules_Nfc",
        "LineageOS/android_packages_modules_Permission",
        "platform/packages/modules/StatsD",
        "LineageOS/android_packages_providers_DownloadProvider",
        "platform/system/tools/aidl",
        "LineageOS/android_packages_modules_adb",
        "LineageOS/android_system_sepolicy",
        "LineageOS/android_build",
        "LineageOS/android_device_lineage_sepolicy",
        "platform/external/selinux",
        "platform/packages/modules/Telephony",
        "LineageOS/android_external_dng_sdk",
        "LineageOS/android_external_libjxl",
    }
    if removed != expected_removed:
        raise SystemExit("unexpected Lyriq local-manifest remove-project entries")


def verify_spdx() -> None:
    for relative in SPDX_REQUIRED:
        text = (ROOT / relative).read_text(encoding="utf-8")
        if "SPDX-License-Identifier: Apache-2.0" not in text:
            raise SystemExit(f"missing Apache-2.0 SPDX identifier: {relative}")
    for relative in PATCH_SPDX_REQUIRED:
        text = (ROOT / relative).read_text(encoding="utf-8")
        if "+ * SPDX-License-Identifier: Apache-2.0" not in text:
            raise SystemExit(f"missing Apache-2.0 SPDX marker in added patch source: {relative}")


def verify_tailscadble() -> None:
    output = run(sys.executable, "verify_export.py", cwd=ROOT / "features/tailscadble")
    if "TAILSCADBLE_EXPORT_OK" not in output:
        raise SystemExit("Tailscadble verifier did not report success")


def verify_gmscompat() -> None:
    root = ROOT / "features/gmscompat"
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if (
        manifest.get("schema") != 1
        or manifest.get("status") != "upstream-derived-source-rc"
        or manifest.get("lineage_manifest_commit")
        != "5c3bbcbf9364c096cbe9a361af998e0bc398bdc6"
    ):
        raise SystemExit("invalid GmsCompat source manifest identity")

    patches = manifest.get("patches")
    if not isinstance(patches, list) or len(patches) != 16:
        raise SystemExit("unexpected GmsCompat patch count")
    projects: set[str] = set()
    for entry in patches:
        project = entry.get("project")
        relative = entry.get("patch")
        digest = entry.get("sha256")
        if not isinstance(project, str) or project in projects:
            raise SystemExit(f"invalid or duplicate GmsCompat project: {project}")
        if not isinstance(relative, str) or not relative.startswith("patches/"):
            raise SystemExit(f"invalid GmsCompat patch path: {relative}")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise SystemExit(f"invalid GmsCompat patch digest: {relative}")
        path = root / relative
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"GmsCompat patch digest mismatch: {relative}")
        text = path.read_text(encoding="utf-8")
        for marker in GMSCOMPAT_FORBIDDEN:
            if marker.lower() in text.lower():
                raise SystemExit(f"excluded GmsCompat material in {relative}: {marker}")
        projects.add(project)

    if manifest.get("companions") != [
        {
            "project": "external/GmsCompatConfig",
            "repository": "https://github.com/GrapheneOS/platform_external_GmsCompatConfig",
            "commit": "87b8bc336cc6aca7fe480cfcc98aaaeecfd7eb6a",
            "version": 170,
            "apk_sha256": "1cab0f533caefcbf49c7c9de1b4399b3b518a5e4c91ca98c4c7cf4fd363d986d",
            "certificate_sha256": "6ebb65c5daa95641f7a774ea35d26ff251575cb32e34a8a5d655b2742b57321f",
        },
        {
            "project": "packages/apps/AppCompatConfig",
            "repository": "https://github.com/GrapheneOS/platform_packages_apps_AppCompatConfig",
            "commit": "4bcc537aea249d2caf16c5f0425437dde175f979",
        },
        {
            "project": "external/AppCompatConfig",
            "repository": "https://github.com/GrapheneOS/platform_external_AppCompatConfig",
            "commit": "6e90a551fdd9b92739076b3916c1cdee944faaa4",
        },
    ]:
        raise SystemExit("unexpected GmsCompat companion source contract")


def verify_craftedg() -> None:
    javac = shutil.which("javac")
    java = shutil.which("java")
    if not javac or not java:
        raise SystemExit("JDK 17+ javac/java are required")
    source = ROOT / "features/craftedg/src/org/osverflow/craftedg/scopedkeystore/ScopedKeyStore.java"
    test = ROOT / "features/craftedg/test/org/osverflow/craftedg/scopedkeystore/ScopedKeyStoreTest.java"
    with tempfile.TemporaryDirectory(prefix="osverflow-craftedg-") as output_dir:
        run(javac, "-Xlint:all", "-d", output_dir, str(source), str(test))
        result = run(
            java,
            "-ea",
            "-cp",
            output_dir,
            "org.osverflow.craftedg.scopedkeystore.ScopedKeyStoreTest",
        )
    if "CRAFTEDG_CHECKS_OK" not in result:
        raise SystemExit("CraftedG assertion test did not report success")


def main() -> None:
    verify_tree()
    verify_device_metadata()
    verify_lyriq_platform_support()
    verify_spdx()
    verify_tailscadble()
    verify_gmscompat()
    verify_craftedg()
    print("OSVERFLOW_RELEASE_SOURCE_OK")


if __name__ == "__main__":
    main()
