"""Regression tests for REQ-319: Windows installer discovery resilience,
PowerShell-free NSIS hooks, and .onInit GUI fallback when discovery fails.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import uuid

import pytest

pytestmark = [pytest.mark.smoke, pytest.mark.module_portable_upgrade]

REPO_ROOT = Path(__file__).resolve().parents[4]
WINDOWS_DIR = REPO_ROOT / "package/desktop/src-tauri/windows"


def test_nsis_templates_do_not_invoke_powershell_and_keep_gui_fallback():
    installer_nsi = (WINDOWS_DIR / "installer.nsi").read_text(encoding="utf-8")
    hooks_nsh = (WINDOWS_DIR / "installer-hooks.nsh").read_text(encoding="utf-8")

    for name, content in (("installer.nsi", installer_nsi), ("installer-hooks.nsh", hooks_nsh)):
        assert "powershell.exe" not in content.lower(), f"{name} still invokes powershell.exe"
        assert ".ps1" not in content.lower(), f"{name} still packs .ps1 scripts"

    # Preserve existing anchor expected by test_automatic_upgrade_install.py.
    anchor = 'StrCpy $INSTDIR "$LOCALAPPDATA\\${PRODUCTNAME}"'
    assert installer_nsi.count(anchor) == 1

    # The old fatal modal that locked GUI users out before directory selection must be gone.
    assert "无法检查原安装位置。请选择明确的安装目录后重试。" not in installer_nsi
    assert "--installer-find-installs" in installer_nsi
    assert "--installer-identity" in hooks_nsh
    assert "--installer-stop-processes" in hooks_nsh
    assert "--installer-migrate-identity" in hooks_nsh
    assert "--installer-remove-programs" in hooks_nsh


@pytest.mark.skipif(os.name != "nt", reason="Windows registry and PowerShell")
def test_find_installed_directory_ps1_ignores_malformed_and_duplicate_entries(tmp_path):
    import winreg

    script = WINDOWS_DIR / "find-installed-directory.ps1"
    product = "TrailSnap-req319-ps-" + uuid.uuid4().hex[:12]
    prefix = "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\"
    output = tmp_path / "paths.txt"
    created_keys: list[str] = []

    def add_key(suffix: str, location: str):
        subkey = prefix + product + suffix
        created_keys.append(subkey)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, subkey) as handle:
            winreg.SetValueEx(handle, "InstallLocation", 0, winreg.REG_SZ, location)

    try:
        valid = tmp_path / "便携转安装目录"
        valid.mkdir()
        (valid / "uninstall.exe").write_bytes(b"u")
        (valid / "TrailSnap.exe").write_bytes(b"t")

        # Malformed characters that previously crashed [IO.Path]::GetFullPath under Stop mode.
        add_key("-corrupt", '"C:\\invalid<>|?*path\\TrailSnap"')
        add_key("-empty", '""')
        add_key("-missing", str(tmp_path / "missing"))
        add_key("", f'"{valid}\\"')
        add_key("-dup", str(valid))

        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                "-ProductName",
                product,
                "-OutputFile",
                str(output),
            ],
            capture_output=True,
            timeout=30,
        )
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        lines = output.read_text(encoding="utf-16-le").splitlines()
        assert lines == [str(valid)]
    finally:
        for subkey in created_keys:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, subkey)
            except FileNotFoundError:
                pass


@pytest.mark.skipif(os.name != "nt", reason="Windows makensis execution")
def test_compiled_nsis_hooks_and_oninit_work_without_d_flag_or_powershell(tmp_path):
    import winreg

    makensis = Path(os.environ.get("LOCALAPPDATA", "")) / "tauri/NSIS/makensis.exe"
    helper = REPO_ROOT / "package/desktop/src-tauri/target/release/trailsnap-launcher.exe"
    if not makensis.is_file() or not helper.is_file():
        pytest.skip("Requires local makensis.exe and built release trailsnap-launcher.exe")

    # Put an unlaunchable powershell.exe first on PATH to prove zero PowerShell invocation.
    poison_bin = tmp_path / "poison-bin"
    poison_bin.mkdir()
    (poison_bin / "powershell.exe").write_bytes(b"poisoned-powershell-must-never-be-called")

    product = "TrailSnap-REQ319-NSIS-" + uuid.uuid4().hex[:10]
    fallback_dir = tmp_path / "默认安装目录"
    hooks_path = WINDOWS_DIR / "installer-hooks.nsh"
    setup_exe = tmp_path / "req319-setup.exe"
    gui_probe_marker = tmp_path / "gui-reached-post-oninit.txt"

    # Build a compact NSIS installer that includes the real installer-hooks.nsh and
    # mirrors installer.nsi's exact .onInit discovery + GUI fallback vs Silent abort logic.
    nsi_script = tmp_path / "req319-fixture.nsi"
    nsi_script.write_text(
        f"""
Unicode true
!include MUI2.nsh
!include FileFunc.nsh
!include TextFunc.nsh
!define PRODUCTNAME "{product}"
!define VERSION "0.22.3"
!define TRAILSNAP_INSTALLER_HELPER "{helper}"
!include "{hooks_path}"

Var PassiveMode
Var ForceProbeFailure
Var GuiProbeOnly
Name "${{PRODUCTNAME}}"
OutFile "{setup_exe}"
RequestExecutionLevel user
!define PLACEHOLDER_INSTALL_DIR "placeholder\\${{PRODUCTNAME}}"
InstallDir "${{PLACEHOLDER_INSTALL_DIR}}"

Function .onInit
  ${{GetOptions}} $CMDLINE "/P" $PassiveMode
  ${{IfNot}} ${{Errors}}
    StrCpy $PassiveMode 1
  ${{EndIf}}
  ${{GetOptions}} $CMDLINE "/FAILPROBE" $ForceProbeFailure
  ${{IfNot}} ${{Errors}}
    StrCpy $ForceProbeFailure 1
  ${{EndIf}}
  ${{GetOptions}} $CMDLINE "/GUIPROBE" $GuiProbeOnly
  ${{IfNot}} ${{Errors}}
    StrCpy $GuiProbeOnly 1
  ${{EndIf}}

  ${{If}} $INSTDIR == "${{PLACEHOLDER_INSTALL_DIR}}"
    StrCpy $INSTDIR "{fallback_dir}"
    !insertmacro TRAILSNAP_EXTRACT_HELPER
    Delete "$PLUGINSDIR\\trailsnap-install-path.txt"
    ${{If}} $ForceProbeFailure == 1
      StrCpy $0 1
      StrCpy $1 ""
    ${{Else}}
      nsExec::ExecToStack /TIMEOUT=15000 '"$PLUGINSDIR\\trailsnap-installer-helper.exe" --installer-find-installs --product-name "${{PRODUCTNAME}}" --output "$PLUGINSDIR\\trailsnap-install-path.txt"'
      Pop $0
      Pop $1
      StrCpy $1 ""
      ${{If}} ${{FileExists}} "$PLUGINSDIR\\trailsnap-install-path.txt"
        FileOpen $2 "$PLUGINSDIR\\trailsnap-install-path.txt" r
        ClearErrors
        read_loop:
          FileReadUTF16LE $2 $3
          ${{If}} ${{Errors}}
            Goto read_done
          ${{EndIf}}
          ${{TrimNewLines}} $3 $3
          ${{If}} $3 != ""
            ${{If}} $1 == ""
              StrCpy $1 "$3"
            ${{Else}}
              StrCpy $1 "$1$\\r$\\n$3"
            ${{EndIf}}
          ${{EndIf}}
          Goto read_loop
        read_done:
        FileClose $2
      ${{EndIf}}
    ${{EndIf}}

    ${{If}} $0 == 0
      ${{If}} $1 != ""
        StrCpy $INSTDIR $1
      ${{EndIf}}
    ${{ElseIf}} $0 == 2
      ${{If}} ${{Silent}}
      ${{OrIf}} $PassiveMode = 1
        SetErrorLevel 1
        Abort
      ${{EndIf}}
    ${{Else}}
      ${{If}} ${{Silent}}
      ${{OrIf}} $PassiveMode = 1
        SetErrorLevel 1
        Abort
      ${{EndIf}}
      ; Interactive GUI path: do NOT Abort in .onInit; record survival and exit cleanly for headless test.
      ${{If}} $GuiProbeOnly == 1
        FileOpen $4 "{gui_probe_marker}" w
        FileWriteUTF16LE $4 "$INSTDIR"
        FileClose $4
        SetErrorLevel 0
        Quit
      ${{EndIf}}
    ${{EndIf}}
  ${{EndIf}}
FunctionEnd

Section Install
  SetOutPath $INSTDIR
  !insertmacro TRAILSNAP_INSTANCE_IDENTITY
  !insertmacro TRAILSNAP_STOP_INSTALLED_PROCESSES "--prepare-install"
  CreateDirectory "$INSTDIR\\app\\0.22.3-fixture\\server"
  CreateDirectory "$INSTDIR\\app\\0.22.3-fixture\\ai"
  CreateDirectory "$INSTDIR\\server"
  FileOpen $0 "$INSTDIR\\portable.json" w
  FileWrite $0 '{{"schemaVersion":1,"activeBuild":"0.22.3-fixture"}}'
  FileClose $0
  FileOpen $0 "$INSTDIR\\app\\0.22.3-fixture\\manifest.json" w
  FileWrite $0 "{{}}"
  FileClose $0
  FileOpen $0 "$INSTDIR\\app\\0.22.3-fixture\\trailsnap-desktop.exe" w
  FileWrite $0 "shell"
  FileClose $0
  FileOpen $0 "$INSTDIR\\app\\0.22.3-fixture\\server\\trailsnap-server.exe" w
  FileWrite $0 "server"
  FileClose $0
  FileOpen $0 "$INSTDIR\\app\\0.22.3-fixture\\ai\\trailsnap-ai.exe" w
  FileWrite $0 "ai"
  FileClose $0
  FileOpen $0 "$INSTDIR\\server\\temp.dll" w
  FileWrite $0 "temp"
  FileClose $0
  File "/oname=$INSTDIR\\TrailSnap.exe" "{helper}"
  WriteUninstaller "$INSTDIR\\uninstall.exe"
  WriteRegStr HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\${{PRODUCTNAME}}-$TrailSnapInstanceTag" "InstallLocation" '"$INSTDIR"'
  !insertmacro TRAILSNAP_EXTRACT_HELPER
  nsExec::ExecToStack /TIMEOUT=15000 '"$PLUGINSDIR\\trailsnap-installer-helper.exe" --installer-migrate-identity --install-directory "$INSTDIR" --instance-tag "$TrailSnapInstanceTag" --product-name "${{PRODUCTNAME}}"'
  Pop $0
  Pop $1
  !insertmacro TRAILSNAP_STOP_INSTALLED_PROCESSES "--cleanup-install-resources"
SectionEnd

Function un.onInit
  !insertmacro TRAILSNAP_INSTANCE_IDENTITY
FunctionEnd

Section Uninstall
  !insertmacro NSIS_HOOK_PREUNINSTALL
  Delete "$INSTDIR\\uninstall.exe"
  DeleteRegKey HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\${{PRODUCTNAME}}-$TrailSnapInstanceTag"
  !insertmacro NSIS_HOOK_POSTUNINSTALL
SectionEnd
""",
        encoding="utf-8",
    )

    compiled = subprocess.run(
        [str(makensis), "/V2", "/NOCD", "/INPUTCHARSET", "UTF8", str(nsi_script)],
        capture_output=True,
        timeout=120,
    )
    assert compiled.returncode == 0, compiled.stdout.decode(errors="replace") + compiled.stderr.decode(
        errors="replace"
    )

    env = {**os.environ, "PATH": str(poison_bin)}
    created_keys: list[str] = []

    def expected_tag(directory: Path) -> str:
        normalized = str(directory.resolve()).rstrip("\\") + "\\"
        return hashlib.sha256(normalized.lower().encode("utf-8")).hexdigest()

    try:
        # 1. Probe failure in silent mode (/S without /D=) must fail closed.
        silent_fail = subprocess.run(
            [str(setup_exe), "/S", "/FAILPROBE"],
            env=env,
            capture_output=True,
            timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        assert silent_fail.returncode != 0
        assert not fallback_dir.exists()

        # 2. Probe failure in GUI mode (no /S, no /P, no /D=) must NOT Abort in .onInit;
        # it retains the default directory so the wizard can show MUI_PAGE_DIRECTORY.
        gui_survives = subprocess.run(
            [str(setup_exe), "/FAILPROBE", "/GUIPROBE"],
            env=env,
            capture_output=True,
            timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        assert gui_survives.returncode == 0
        assert gui_probe_marker.read_text(encoding="utf-16-le") == str(fallback_dir)

        # 3. 0 existing installs (fresh or portable-only user) without /D= installs cleanly to fallback_dir.
        fresh_run = subprocess.run(
            [str(setup_exe), "/S"],
            env=env,
            capture_output=True,
            timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        assert fresh_run.returncode == 0
        tag_fallback = expected_tag(fallback_dir)
        created_keys.append(
            f"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{product}-{tag_fallback}"
        )
        assert (fallback_dir / "TrailSnap.exe").is_file()
        assert not (fallback_dir / "server").exists(), "temporary server/ payload should be cleaned"

        # 4. 1 existing install is automatically selected when running without /D=.
        (fallback_dir / "userdata").mkdir(exist_ok=True)
        (fallback_dir / "userdata/photo.jpg").write_bytes(b"keep-photo")
        upgrade_run = subprocess.run(
            [str(setup_exe), "/S"],
            env=env,
            capture_output=True,
            timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        assert upgrade_run.returncode == 0
        assert (fallback_dir / "userdata/photo.jpg").read_bytes() == b"keep-photo"

        # 5. 2 existing installs without /D= in silent mode refuses ambiguous upgrade.
        second_dir = tmp_path / "第二处中文安装"
        second_run = subprocess.run(
            [str(setup_exe), "/S", f"/D={second_dir}"],
            env=env,
            capture_output=True,
            timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        assert second_run.returncode == 0
        tag_second = expected_tag(second_dir)
        created_keys.append(
            f"Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\{product}-{tag_second}"
        )

        ambiguous_run = subprocess.run(
            [str(setup_exe), "/S"],
            env=env,
            capture_output=True,
            timeout=60,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        assert ambiguous_run.returncode != 0

        # 6. Uninstaller runs cleanly without PowerShell and preserves userdata.
        for folder in (fallback_dir, second_dir):
            uninst = subprocess.run(
                [str(folder / "uninstall.exe"), "/S", f"_?={folder}"],
                env=env,
                capture_output=True,
                timeout=60,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            assert uninst.returncode == 0
            assert not (folder / "app").exists()
            assert not (folder / "TrailSnap.exe").exists()
        assert (fallback_dir / "userdata/photo.jpg").read_bytes() == b"keep-photo"
    finally:
        for key in created_keys:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except FileNotFoundError:
                pass
