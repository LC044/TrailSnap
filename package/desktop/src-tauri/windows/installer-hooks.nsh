; Capture at include time: __FILEDIR__ inside a macro refers to the generated
; installer directory rather than this hooks directory.
!define TRAILSNAP_HOOK_DIR "${__FILEDIR__}"
!ifndef TRAILSNAP_INSTALLER_HELPER
  !define TRAILSNAP_INSTALLER_HELPER "${TRAILSNAP_HOOK_DIR}\..\target\release\trailsnap-launcher.exe"
!endif
Var TrailSnapInstanceTag
Var TrailSnapInstanceName
Var TrailSnapShortTag

!macro TRAILSNAP_EXTRACT_HELPER
  InitPluginsDir
  ${IfNot} ${FileExists} "$PLUGINSDIR\trailsnap-installer-helper.exe"
    File "/oname=$PLUGINSDIR\trailsnap-installer-helper.exe" "${TRAILSNAP_INSTALLER_HELPER}"
  ${EndIf}
!macroend

!macro TRAILSNAP_INSTANCE_IDENTITY
  !insertmacro TRAILSNAP_EXTRACT_HELPER
  Delete "$PLUGINSDIR\trailsnap-instance-tag.txt"
  nsExec::ExecToStack /TIMEOUT=15000 '"$PLUGINSDIR\trailsnap-installer-helper.exe" --installer-identity "$INSTDIR" --output "$PLUGINSDIR\trailsnap-instance-tag.txt"'
  Pop $0
  Pop $1
  StrCpy $TrailSnapInstanceTag ""
  ${If} $0 == 0
  ${AndIf} ${FileExists} "$PLUGINSDIR\trailsnap-instance-tag.txt"
    FileOpen $2 "$PLUGINSDIR\trailsnap-instance-tag.txt" r
    FileReadUTF16LE $2 $TrailSnapInstanceTag
    FileClose $2
  ${EndIf}
  StrCpy $TrailSnapInstanceTag $TrailSnapInstanceTag 64
  StrLen $2 $TrailSnapInstanceTag
  ${If} $0 != 0
  ${OrIf} $2 != 64
    ${If} ${Silent}
    ${OrIf} $PassiveMode = 1
      SetErrorLevel 1
    ${EndIf}
    MessageBox MB_OK|MB_ICONSTOP "无法识别安装目录，请选择可写的独立文件夹。" /SD IDOK
    Abort
  ${EndIf}
  StrCpy $TrailSnapShortTag $TrailSnapInstanceTag 8
  ${GetFileName} "$INSTDIR" $TrailSnapInstanceName
!macroend

!macro TRAILSNAP_STOP_INSTALLED_PROCESSES MODE
  !insertmacro TRAILSNAP_EXTRACT_HELPER
  nsExec::ExecToStack /TIMEOUT=20000 '"$PLUGINSDIR\trailsnap-installer-helper.exe" --installer-stop-processes "$INSTDIR" ${MODE}'
  Pop $0
  Pop $1
  ${If} $0 != 0
    DetailPrint "$1"
    SetErrorLevel 1
    MessageBox MB_OK|MB_ICONSTOP "无法安全替换程序文件，操作已停止。若行影集仍在运行，请在“设置 → 照片与数据位置”中选择“安全退出行影集”，等待后台任务结束后重试。旧版本没有此按钮时，请先等待任务结束再退出。其他原因请保留目录并查看安装详情。" /SD IDOK
    Abort
  ${EndIf}
!macroend

!macro NSIS_HOOK_PREINSTALL
  !insertmacro TRAILSNAP_INSTANCE_IDENTITY
  !insertmacro TRAILSNAP_STOP_INSTALLED_PROCESSES "--prepare-install"
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  !insertmacro TRAILSNAP_INSTANCE_IDENTITY
  !insertmacro TRAILSNAP_STOP_INSTALLED_PROCESSES ""
!macroend

!macro NSIS_HOOK_POSTINSTALL
  ; Both distribution formats use the exact same program/data layout. The
  ; helper stages immutable program files and never replaces instance.json.
  nsExec::ExecToStack '"$INSTDIR\server\trailsnap-server.exe" --install-layout "$INSTDIR" "${VERSION}"'
  Pop $0
  Pop $1
  ${If} $0 != 0
    DetailPrint "$1"
    SetErrorLevel 1
    MessageBox MB_OK|MB_ICONSTOP "安装目录初始化失败。请选择可写目录重试，原有 userdata 不会被覆盖。$\r$\n$1" /SD IDOK
    Abort
  ${EndIf}
  ; Reinstallation may retain instance.json after uninstall removed its build.
  ; Authorize a snapshot/verification transaction without changing its library.
  nsExec::ExecToStack '"$INSTDIR\TrailSnap.exe" --prepare-reinstall'
  Pop $0
  Pop $1
  ${If} $0 != 0
    SetErrorLevel 1
    MessageBox MB_OK|MB_ICONSTOP "重装恢复准备失败，请保留图库和配置后重试。$\r$\n$1" /SD IDOK
    Abort
  ${EndIf}
  ; Tauri's existing shortcuts/updater launch this filename. Keep it as a
  ; launcher alias; the actual shell now lives in app/<build-id>.
  CopyFiles /SILENT "$INSTDIR\portable-launcher.exe" "$INSTDIR\trailsnap-desktop.exe"
  !insertmacro TRAILSNAP_EXTRACT_HELPER
  nsExec::ExecToStack /TIMEOUT=15000 '"$PLUGINSDIR\trailsnap-installer-helper.exe" --installer-migrate-identity --install-directory "$INSTDIR" --instance-tag "$TrailSnapInstanceTag" --product-name "${PRODUCTNAME}"'
  Pop $0
  Pop $1
  ${If} $0 != 0
    DetailPrint "$1"
  ${EndIf}
  ; The helper has exited and the immutable build is ready. Remove its temporary
  ; backend payload rather than retaining a second complete Python runtime.
  !insertmacro TRAILSNAP_STOP_INSTALLED_PROCESSES "--cleanup-install-resources"
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  !insertmacro TRAILSNAP_EXTRACT_HELPER
  nsExec::ExecToStack /TIMEOUT=20000 '"$PLUGINSDIR\trailsnap-installer-helper.exe" --installer-remove-programs "$INSTDIR"'
  Pop $0
  Pop $1
  ${If} $0 != 0
    DetailPrint "$1"
    MessageBox MB_OK|MB_ICONINFORMATION "部分程序文件已保留，请检查安装目录。图库和配置未删除。$\r$\n$1" /SD IDOK
  ${EndIf}
!macroend
