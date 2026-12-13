//! End-to-end CLI verification for native Windows NSIS installer helper subcommands.
#![cfg(windows)]

use sha2::{Digest, Sha256};
use std::{
    ffi::OsStr,
    fs,
    os::windows::{ffi::OsStrExt, process::CommandExt},
    path::Path,
    process::{Command, Stdio},
};

const HKEY_CURRENT_USER: isize = 0x8000_0001_u32 as i32 as isize;
const KEY_WRITE: u32 = 0x20006;
const KEY_QUERY_VALUE: u32 = 0x0001;
const REG_SZ: u32 = 1;

#[link(name = "advapi32")]
unsafe extern "system" {
    fn RegCreateKeyExW(
        hkey: isize,
        lpsubkey: *const u16,
        reserved: u32,
        lpclass: *mut u16,
        dwoptions: u32,
        samdesired: u32,
        lpsecurityattributes: *const std::ffi::c_void,
        phkresult: *mut isize,
        lpdwdisposition: *mut u32,
    ) -> i32;
    fn RegOpenKeyExW(
        hkey: isize,
        lpsubkey: *const u16,
        uloptions: u32,
        samdesired: u32,
        phkresult: *mut isize,
    ) -> i32;
    fn RegSetValueExW(
        hkey: isize,
        lpvaluename: *const u16,
        reserved: u32,
        dwtype: u32,
        lpdata: *const u8,
        cbdata: u32,
    ) -> i32;
    fn RegDeleteKeyW(hkey: isize, lpsubkey: *const u16) -> i32;
    fn RegCloseKey(hkey: isize) -> i32;
}

fn wide(s: &str) -> Vec<u16> {
    OsStr::new(s).encode_wide().chain(Some(0)).collect()
}

fn set_uninstall_location(subkey_name: &str, location: &str) {
    let full = wide(&format!(
        r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{subkey_name}"
    ));
    let val_name = wide("InstallLocation");
    let data = wide(location);
    unsafe {
        let mut handle: isize = 0;
        assert_eq!(
            RegCreateKeyExW(
                HKEY_CURRENT_USER,
                full.as_ptr(),
                0,
                std::ptr::null_mut(),
                0,
                KEY_WRITE,
                std::ptr::null(),
                &mut handle,
                std::ptr::null_mut()
            ),
            0
        );
        assert_eq!(
            RegSetValueExW(
                handle,
                val_name.as_ptr(),
                0,
                REG_SZ,
                data.as_ptr() as *const u8,
                (data.len() * 2) as u32
            ),
            0
        );
        RegCloseKey(handle);
    }
}

fn uninstall_key_exists(subkey_name: &str) -> bool {
    let full = wide(&format!(
        r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{subkey_name}"
    ));
    unsafe {
        let mut handle: isize = 0;
        let status = RegOpenKeyExW(
            HKEY_CURRENT_USER,
            full.as_ptr(),
            0,
            KEY_QUERY_VALUE,
            &mut handle,
        );
        if status == 0 {
            RegCloseKey(handle);
            true
        } else {
            false
        }
    }
}

fn delete_uninstall_key(subkey_name: &str) {
    let full = wide(&format!(
        r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{subkey_name}"
    ));
    unsafe {
        let _ = RegDeleteKeyW(HKEY_CURRENT_USER, full.as_ptr());
    }
}

fn read_utf16le(path: &Path) -> String {
    let bytes = fs::read(path).unwrap();
    let units: Vec<u16> = bytes
        .chunks_exact(2)
        .map(|c| u16::from_le_bytes([c[0], c[1]]))
        .collect();
    String::from_utf16(&units).unwrap()
}

#[test]
fn find_installs_handles_corrupt_entries_chinese_paths_and_multi_instance_exit_codes() {
    let launcher = env!("CARGO_BIN_EXE_trailsnap-launcher");
    let root = std::env::temp_dir().join(format!("ts-req319-find-{}", uuid::Uuid::new_v4()));
    fs::create_dir_all(&root).unwrap();
    let product = format!("TrailSnap-REQ319-{}", uuid::Uuid::new_v4());
    let output = root.join("found.txt");

    let keys_to_clean = [
        product.clone(),
        format!("{product}-corrupt"),
        format!("{product}-empty"),
        format!("{product}-missing"),
        format!("{product}-first"),
        format!("{product}-dup"),
        format!("{product}-second"),
    ];

    // 0 valid installs + malformed InstallLocation entries must still succeed with exit 0.
    set_uninstall_location(
        &format!("{product}-corrupt"),
        r#""C:\bad<>|?*path\TrailSnap""#,
    );
    set_uninstall_location(&format!("{product}-empty"), "   ");
    set_uninstall_location(
        &format!("{product}-missing"),
        &root.join("non-existent").to_string_lossy(),
    );

    let res0 = Command::new(launcher)
        .args([
            "--installer-find-installs",
            "--product-name",
            &product,
            "--output",
        ])
        .arg(&output)
        .output()
        .unwrap();
    assert_eq!(res0.status.code(), Some(0));
    assert_eq!(read_utf16le(&output), "");

    // 1 valid Chinese-path install (with duplicate entry using quotes + trailing backslash).
    let first = root.join("中文安装-甲");
    fs::create_dir_all(&first).unwrap();
    fs::write(first.join("uninstall.exe"), b"u").unwrap();
    fs::write(first.join("TrailSnap.exe"), b"t").unwrap();
    set_uninstall_location(&format!("{product}-first"), &first.to_string_lossy());
    set_uninstall_location(
        &format!("{product}-dup"),
        &format!("\"{}\\\\\"", first.display()),
    );

    let res1 = Command::new(launcher)
        .args([
            "--installer-find-installs",
            "--product-name",
            &product,
            "--output",
        ])
        .arg(&output)
        .output()
        .unwrap();
    assert_eq!(res1.status.code(), Some(0));
    let lines1: Vec<_> = read_utf16le(&output).lines().map(str::to_owned).collect();
    assert_eq!(lines1.len(), 1);
    assert_eq!(
        Path::new(&lines1[0]).canonicalize().unwrap(),
        first.canonicalize().unwrap()
    );

    // 2 valid installs -> exit code 2 and both directories listed.
    let second = root.join("中文安装-乙");
    fs::create_dir_all(&second).unwrap();
    fs::write(second.join("uninstall.exe"), b"u").unwrap();
    fs::write(second.join("trailsnap-desktop.exe"), b"t").unwrap();
    set_uninstall_location(&format!("{product}-second"), &second.to_string_lossy());

    let res2 = Command::new(launcher)
        .args([
            "--installer-find-installs",
            "--product-name",
            &product,
            "--output",
        ])
        .arg(&output)
        .output()
        .unwrap();
    assert_eq!(res2.status.code(), Some(2));
    let lines2: Vec<_> = read_utf16le(&output).lines().map(str::to_owned).collect();
    assert_eq!(lines2.len(), 2);

    for k in &keys_to_clean {
        delete_uninstall_key(k);
    }
    fs::remove_dir_all(root).unwrap();
}

#[test]
fn identity_process_guard_and_registry_migration_work_without_powershell() {
    let launcher = env!("CARGO_BIN_EXE_trailsnap-launcher");
    let root = std::env::temp_dir().join(format!("ts-req319-ops-{}", uuid::Uuid::new_v4()));
    let inside = root.join("便携目录A");
    let sibling = root.join("便携目录B");
    fs::create_dir_all(&inside).unwrap();
    fs::create_dir_all(&sibling).unwrap();

    // 1. Identity tag parity with Python/PowerShell SHA-256 contract.
    let tag_file = root.join("tag.txt");
    let id_out = Command::new(launcher)
        .arg("--installer-identity")
        .arg(&inside)
        .arg("--output")
        .arg(&tag_file)
        .output()
        .unwrap();
    assert!(id_out.status.success());
    let tag = read_utf16le(&tag_file);
    assert_eq!(tag.len(), 64);
    assert_eq!(String::from_utf8_lossy(&id_out.stdout), tag);
    let canon = inside.canonicalize().unwrap();
    let clean = canon
        .to_string_lossy()
        .trim_start_matches(r"\\?\")
        .to_owned();
    let expected = format!(
        "{:x}",
        Sha256::digest(
            format!("{}\\", clean.trim_end_matches('\\'))
                .to_lowercase()
                .as_bytes()
        )
    );
    assert_eq!(tag, expected);

    // 2. Scoped running-process check refuses active instance without killing it, allows sibling.
    let fake_server = inside.join("trailsnap-server.exe");
    let cmd_exe = Path::new(&std::env::var("SystemRoot").unwrap()).join("System32/cmd.exe");
    fs::copy(cmd_exe, &fake_server).unwrap();
    let mut running = Command::new(&fake_server)
        .args(["/d", "/c", "set /p wait="])
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .creation_flags(0x08000000)
        .spawn()
        .unwrap();

    let blocked = Command::new(launcher)
        .arg("--installer-stop-processes")
        .arg(&inside)
        .output()
        .unwrap();
    assert!(!blocked.status.success());
    assert!(
        String::from_utf8_lossy(&blocked.stderr).contains("TrailSnap is still running"),
        "unexpected stderr: {}",
        String::from_utf8_lossy(&blocked.stderr)
    );
    assert!(
        running.try_wait().unwrap().is_none(),
        "running sidecar must not be killed"
    );

    let sibling_ok = Command::new(launcher)
        .arg("--installer-stop-processes")
        .arg(&sibling)
        .output()
        .unwrap();
    assert!(sibling_ok.status.success());

    let _ = running.kill();
    let _ = running.wait();

    // 3. Legacy uninstall entry migration removes only matching directory's legacy key.
    let product = format!("TrailSnap-REQ319-Mig-{}", uuid::Uuid::new_v4());
    let new_subkey = format!("{product}-{tag}");
    set_uninstall_location(&new_subkey, &format!("\"{}\"", inside.display()));
    set_uninstall_location(&product, &format!("\"{}\"", sibling.display()));

    let mig_other = Command::new(launcher)
        .args(["--installer-migrate-identity", "--install-directory"])
        .arg(&inside)
        .args(["--instance-tag", &tag, "--product-name", &product])
        .output()
        .unwrap();
    assert!(mig_other.status.success());
    assert!(
        uninstall_key_exists(&product),
        "other directory's legacy key must survive"
    );

    set_uninstall_location(&product, &format!("\"{}\"", inside.display()));
    let mig_same = Command::new(launcher)
        .args(["--installer-migrate-identity", "--install-directory"])
        .arg(&inside)
        .args(["--instance-tag", &tag, "--product-name", &product])
        .output()
        .unwrap();
    assert!(mig_same.status.success());
    assert!(
        !uninstall_key_exists(&product),
        "matching legacy key must be cleaned up"
    );
    assert!(uninstall_key_exists(&new_subkey));

    delete_uninstall_key(&product);
    delete_uninstall_key(&new_subkey);
    fs::remove_dir_all(root).unwrap();
}
