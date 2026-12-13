//! Native Windows NSIS installer/uninstaller support commands.
//! Eliminates runtime PowerShell, Add-Type (csc.exe), and WMI dependencies during setup.
use sha2::{Digest, Sha256};
use std::{
    fs,
    io::Write,
    path::{Component, Path, PathBuf},
};

const TARGET_PROCESS_NAMES: &[&str] = &[
    "trailsnap.exe",
    "portable-launcher.exe",
    "trailsnap-desktop.exe",
    "trailsnap-server.exe",
    "trailsnap-ai.exe",
    "llama-server.exe",
];

/// Intercepts `--installer-*` helper invocations before normal launcher bootstrap.
/// Returns `Some(exit_code)` when an installer subcommand was handled.
pub fn try_handle_cli() -> Option<i32> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let first = args.first()?.as_str();
    if !first.starts_with("--installer-") {
        return None;
    }
    match dispatch_installer_cli(&args) {
        Ok(code) => Some(code),
        Err(error) => {
            // nsExec::ExecToStack merges stdout and stderr; emit to stderr and flush.
            let _ = writeln!(std::io::stderr(), "{error}");
            let _ = std::io::stderr().flush();
            Some(1)
        }
    }
}

fn dispatch_installer_cli(args: &[String]) -> Result<i32, String> {
    match args[0].as_str() {
        "--installer-find-installs" => {
            let mut product_name = String::from("TrailSnap");
            let mut output_file: Option<PathBuf> = None;
            let mut i = 1;
            while i < args.len() {
                match args[i].as_str() {
                    "--product-name" => {
                        i += 1;
                        product_name = args.get(i).ok_or("缺少 --product-name 参数值")?.clone();
                    }
                    "--output" => {
                        i += 1;
                        output_file =
                            Some(PathBuf::from(args.get(i).ok_or("缺少 --output 参数值")?));
                    }
                    other => return Err(format!("未知参数：{other}")),
                }
                i += 1;
            }
            let locations = find_installed_directories(&product_name)?;
            let joined = locations.join("\r\n");
            if let Some(output) = output_file {
                write_utf16le_no_bom(&output, &joined)?;
            } else if !joined.is_empty() {
                println!("{joined}");
            }
            Ok(if locations.len() > 1 { 2 } else { 0 })
        }
        "--installer-identity" => {
            let dir = args.get(1).ok_or("缺少安装目录参数")?;
            let mut output_file: Option<PathBuf> = None;
            let mut i = 2;
            while i < args.len() {
                match args[i].as_str() {
                    "--output" => {
                        i += 1;
                        output_file =
                            Some(PathBuf::from(args.get(i).ok_or("缺少 --output 参数值")?));
                    }
                    other => return Err(format!("未知参数：{other}")),
                }
                i += 1;
            }
            let tag = compute_instance_identity(dir)?;
            if let Some(output) = output_file {
                write_utf16le_no_bom(&output, &tag)?;
            }
            print!("{tag}");
            let _ = std::io::stdout().flush();
            Ok(0)
        }
        "--installer-stop-processes" => {
            let dir = args.get(1).ok_or("缺少安装目录参数")?;
            let mut prepare_install = false;
            let mut cleanup_resources = false;
            for flag in &args[2..] {
                match flag.as_str() {
                    "--prepare-install" | "-PrepareInstall" => prepare_install = true,
                    "--cleanup-install-resources" | "-CleanupInstallResources" => {
                        cleanup_resources = true
                    }
                    "" => {}
                    other => return Err(format!("未知参数：{other}")),
                }
            }
            stop_check_and_manage_resources(dir, prepare_install, cleanup_resources)?;
            Ok(0)
        }
        "--installer-migrate-identity" => {
            let mut install_dir: Option<String> = None;
            let mut instance_tag: Option<String> = None;
            let mut product_name = String::from("TrailSnap");
            let mut i = 1;
            while i < args.len() {
                match args[i].as_str() {
                    "--install-directory" => {
                        i += 1;
                        install_dir = Some(
                            args.get(i)
                                .ok_or("缺少 --install-directory 参数值")?
                                .clone(),
                        );
                    }
                    "--instance-tag" => {
                        i += 1;
                        instance_tag =
                            Some(args.get(i).ok_or("缺少 --instance-tag 参数值")?.clone());
                    }
                    "--product-name" => {
                        i += 1;
                        product_name = args.get(i).ok_or("缺少 --product-name 参数值")?.clone();
                    }
                    other => return Err(format!("未知参数：{other}")),
                }
                i += 1;
            }
            migrate_installed_identity(
                install_dir.as_deref().ok_or("缺少 --install-directory")?,
                instance_tag.as_deref().ok_or("缺少 --instance-tag")?,
                &product_name,
            )?;
            Ok(0)
        }
        "--installer-remove-programs" => {
            let dir = args.get(1).ok_or("缺少安装目录参数")?;
            remove_instance_programs(dir)?;
            Ok(0)
        }
        other => Err(format!("不支持的安装器辅助命令：{other}")),
    }
}

pub fn write_utf16le_no_bom(path: &Path, content: &str) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        }
    }
    let mut bytes = Vec::with_capacity(content.len() * 2);
    for unit in content.encode_utf16() {
        bytes.extend_from_slice(&unit.to_le_bytes());
    }
    fs::write(path, bytes).map_err(|e| e.to_string())
}

pub fn has_normal_component(path: &Path) -> bool {
    path.components()
        .any(|component| matches!(component, Component::Normal(_)))
}

pub fn compute_identity_for_normalized_root(root_with_trailing_sep: &str) -> String {
    let lowered = root_with_trailing_sep.to_lowercase();
    format!("{:x}", Sha256::digest(lowered.as_bytes()))
}

pub fn compute_instance_identity(install_directory: &str) -> Result<String, String> {
    let install_root = normalized_install_root_with_slash(install_directory)?;
    Ok(compute_identity_for_normalized_root(&install_root))
}

fn normalized_install_root_with_slash(install_directory: &str) -> Result<String, String> {
    let trimmed = install_directory.trim().trim_matches('"').trim();
    if trimmed.is_empty()
        || (trimmed.len() == 2
            && trimmed.as_bytes()[0].is_ascii_alphabetic()
            && trimmed.as_bytes()[1] == b':')
    {
        return Err("Install directory cannot be empty or a bare drive designator.".into());
    }
    let long = long_full_path(Path::new(trimmed))?;
    let without_sep = trim_trailing_separators(&long);
    let check_path = format!("{without_sep}{}", std::path::MAIN_SEPARATOR);
    if !has_normal_component(Path::new(&check_path)) {
        return Err("Refusing to operate on a drive root.".into());
    }
    Ok(check_path)
}

fn trim_trailing_separators(path: &str) -> &str {
    path.trim_end_matches(['\\', '/'])
}

fn is_valid_build_id(build: &str) -> bool {
    let mut chars = build.chars();
    let Some(first) = chars.next() else {
        return false;
    };
    first.is_ascii_alphanumeric()
        && chars.all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | '-'))
}

fn read_json_allow_bom(path: &Path) -> Result<serde_json::Value, String> {
    let text = fs::read_to_string(path).map_err(|e| format!("{}：{e}", path.display()))?;
    let clean = text.strip_prefix('\u{feff}').unwrap_or(&text);
    serde_json::from_str(clean).map_err(|e| format!("Invalid JSON {}：{e}", path.display()))
}

fn is_reparse_point(metadata: &fs::Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if metadata.file_attributes() & 0x400 != 0 {
            return true;
        }
    }
    metadata.file_type().is_symlink()
}

fn inspect_tree_for_links_or_library(
    dir: &Path,
    forbid_library_markers: bool,
) -> Result<(), String> {
    for entry in fs::read_dir(dir).map_err(|e| e.to_string())? {
        let entry = entry.map_err(|e| e.to_string())?;
        let path = entry.path();
        let meta = fs::symlink_metadata(&path).map_err(|e| e.to_string())?;
        if is_reparse_point(&meta) {
            return Err("Program resources contain a link or junction.".into());
        }
        if forbid_library_markers {
            let name = entry.file_name().to_string_lossy().to_lowercase();
            if name == "trailsnap.sqlite" || name == "library.json" {
                return Err(
                    "Program resources contain a library or link. Preserve the folder and move the library before installing."
                        .into(),
                );
            }
        }
        if meta.is_dir() {
            inspect_tree_for_links_or_library(&path, forbid_library_markers)?;
        }
    }
    Ok(())
}

fn remove_tree_force(path: &Path) -> Result<(), String> {
    let meta = fs::symlink_metadata(path).map_err(|e| e.to_string())?;
    if is_reparse_point(&meta) {
        return Err("Refusing to remove a linked directory.".into());
    }
    if meta.is_dir() {
        for entry in fs::read_dir(path).map_err(|e| e.to_string())? {
            let entry = entry.map_err(|e| e.to_string())?;
            remove_tree_force(&entry.path())?;
        }
        clear_readonly(path);
        fs::remove_dir(path).map_err(|e| e.to_string())
    } else {
        clear_readonly(path);
        fs::remove_file(path).map_err(|e| e.to_string())
    }
}

fn clear_readonly(path: &Path) {
    if let Ok(meta) = fs::symlink_metadata(path) {
        let mut perms = meta.permissions();
        if perms.readonly() {
            perms.set_readonly(false);
            let _ = fs::set_permissions(path, perms);
        }
    }
}

fn configured_data_path(install_root_no_sep: &Path) -> Result<Option<String>, String> {
    let descriptor = install_root_no_sep.join("instance.json");
    if !descriptor.exists() {
        return Ok(None);
    }
    let config = read_json_allow_bom(&descriptor)?;
    let Some(data_root) = config.get("dataRoot") else {
        return Ok(None);
    };
    let Some(raw_path) = data_root.get("path").and_then(serde_json::Value::as_str) else {
        return Ok(None);
    };
    if raw_path.trim().is_empty() {
        return Ok(None);
    }
    let resolved = if data_root.get("kind").and_then(serde_json::Value::as_str) == Some("relative")
    {
        install_root_no_sep.join(raw_path)
    } else {
        PathBuf::from(raw_path)
    };
    let normalized = long_full_path(&resolved)?;
    Ok(Some(trim_trailing_separators(&normalized).to_owned()))
}

fn path_equals_or_inside(candidate_no_sep: &str, parent_no_sep: &str) -> bool {
    let candidate_lower = candidate_no_sep.to_lowercase();
    let parent_lower = parent_no_sep.to_lowercase();
    if candidate_lower == parent_lower {
        return true;
    }
    let prefix = format!("{parent_lower}{}", std::path::MAIN_SEPARATOR);
    candidate_lower.starts_with(&prefix)
}

pub fn stop_check_and_manage_resources(
    install_directory: &str,
    prepare_install: bool,
    cleanup_install_resources: bool,
) -> Result<(), String> {
    let install_root = normalized_install_root_with_slash(install_directory)?;
    if has_running_installed_processes(&install_root)? {
        return Err(
            "TrailSnap is still running. Use Settings > Photos and data location > Safely exit, then run setup again. Background tasks must finish before installing."
                .into(),
        );
    }
    if prepare_install || cleanup_install_resources {
        let root_no_sep = Path::new(trim_trailing_separators(&install_root));
        let configured_data = configured_data_path(root_no_sep)?;
        if cleanup_install_resources {
            let distribution = read_json_allow_bom(&root_no_sep.join("portable.json"))?;
            let build = distribution
                .get("activeBuild")
                .and_then(serde_json::Value::as_str)
                .unwrap_or("");
            if !is_valid_build_id(build) {
                return Err(
                    "Invalid installed build identity; temporary resources were preserved.".into(),
                );
            }
            let program = root_no_sep.join("app").join(build);
            for required in [
                "manifest.json",
                "trailsnap-desktop.exe",
                "server/trailsnap-server.exe",
                "ai/trailsnap-ai.exe",
            ] {
                if !program.join(required).is_file() {
                    return Err(
                        "Installed runtime is incomplete; temporary resources were preserved."
                            .into(),
                    );
                }
            }
        }
        let mut staged_resources = Vec::new();
        for resource in ["server", "ai"] {
            let candidate = long_full_path(&root_no_sep.join(resource))?;
            let candidate_no_sep = trim_trailing_separators(&candidate).to_owned();
            let candidate_with_sep = format!("{candidate_no_sep}{}", std::path::MAIN_SEPARATOR);
            if !candidate_with_sep
                .to_lowercase()
                .starts_with(&install_root.to_lowercase())
            {
                return Err("Program resources escaped the selected installation.".into());
            }
            if let Some(ref data) = configured_data {
                if path_equals_or_inside(data, &candidate_no_sep) {
                    return Err(
                        "The configured library is inside server. Move the library before installing; no files were removed."
                            .into(),
                    );
                }
            }
            let resource_path = PathBuf::from(&candidate_no_sep);
            if let Ok(meta) = fs::symlink_metadata(&resource_path) {
                if is_reparse_point(&meta) {
                    return Err("Linked program resources cannot be replaced.".into());
                }
                if meta.is_dir() {
                    inspect_tree_for_links_or_library(&resource_path, true)?;
                }
                staged_resources.push(resource_path);
            }
        }
        // Remove temporary payloads only after both trees pass validation.
        for resource_path in staged_resources {
            remove_tree_force(&resource_path)?;
        }
    }
    Ok(())
}

pub fn remove_instance_programs(install_directory: &str) -> Result<(), String> {
    let install_root = normalized_install_root_with_slash(install_directory)?;
    let root_no_sep_str = trim_trailing_separators(&install_root);
    let root_no_sep = Path::new(root_no_sep_str);
    let app_full = long_full_path(&root_no_sep.join("app"))?;
    let app_no_sep = trim_trailing_separators(&app_full).to_owned();
    let app_with_sep = format!("{app_no_sep}{}", std::path::MAIN_SEPARATOR);
    if !app_with_sep
        .to_lowercase()
        .starts_with(&install_root.to_lowercase())
    {
        return Err("Program directory escaped installation.".into());
    }
    if let Some(data) = configured_data_path(root_no_sep)? {
        if path_equals_or_inside(&data, &app_no_sep) {
            return Err(
                "Configured library is inside app; preserving it. Move the library before removing program files."
                    .into(),
            );
        }
    }
    let app_path = Path::new(&app_no_sep);
    if let Ok(meta) = fs::symlink_metadata(app_path) {
        if is_reparse_point(&meta) {
            return Err("Refusing to remove a linked program directory.".into());
        }
        if meta.is_dir() {
            inspect_tree_for_links_or_library(app_path, false)?;
        }
        remove_tree_force(app_path)?;
    }
    for name in ["TrailSnap.exe", "portable.json", "portable-launcher.exe"] {
        let target_full = long_full_path(&root_no_sep.join(name))?;
        if !target_full
            .to_lowercase()
            .starts_with(&install_root.to_lowercase())
        {
            return Err("Invalid program file path.".into());
        }
        let target = Path::new(&target_full);
        if let Ok(meta) = fs::symlink_metadata(target) {
            if meta.is_file() && !is_reparse_point(&meta) {
                clear_readonly(target);
                fs::remove_file(target).map_err(|e| e.to_string())?;
            }
        }
    }
    Ok(())
}

#[cfg(windows)]
mod platform {
    use super::*;
    use std::os::windows::ffi::{OsStrExt, OsStringExt};

    const HKEY_CURRENT_USER: isize = 0x8000_0001_u32 as i32 as isize;
    const HKEY_LOCAL_MACHINE: isize = 0x8000_0002_u32 as i32 as isize;
    const KEY_QUERY_VALUE: u32 = 0x0001;
    const KEY_ENUMERATE_SUB_KEYS: u32 = 0x0008;
    const KEY_WOW64_64KEY: u32 = 0x0100;
    const KEY_WOW64_32KEY: u32 = 0x0200;
    const REG_SZ: u32 = 1;
    const REG_EXPAND_SZ: u32 = 2;
    const ERROR_NO_MORE_ITEMS: i32 = 259;

    const TH32CS_SNAPPROCESS: u32 = 0x0000_0002;
    const PROCESS_QUERY_LIMITED_INFORMATION: u32 = 0x1000;

    #[repr(C)]
    struct PROCESSENTRY32W {
        dw_size: u32,
        cnt_usage: u32,
        th32_process_id: u32,
        th32_default_heap_id: usize,
        th32_module_id: u32,
        cnt_threads: u32,
        th32_parent_process_id: u32,
        pc_pri_class_base: i32,
        dw_flags: u32,
        sz_exe_file: [u16; 260],
    }

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn GetFullPathNameW(
            lpfilename: *const u16,
            nbufferlength: u32,
            lpbuffer: *mut u16,
            lpfilepart: *mut *mut u16,
        ) -> u32;
        fn GetLongPathNameW(
            lpszshortpath: *const u16,
            lpszlongpath: *mut u16,
            cchbuffer: u32,
        ) -> u32;
        fn ExpandEnvironmentStringsW(lpsrc: *const u16, lpdst: *mut u16, nsize: u32) -> u32;
        fn CreateToolhelp32Snapshot(dwflags: u32, th32processid: u32) -> *mut std::ffi::c_void;
        fn Process32FirstW(hsnapshot: *mut std::ffi::c_void, lppe: *mut PROCESSENTRY32W) -> i32;
        fn Process32NextW(hsnapshot: *mut std::ffi::c_void, lppe: *mut PROCESSENTRY32W) -> i32;
        fn OpenProcess(
            dwdesiredaccess: u32,
            binherithandle: i32,
            dwprocessid: u32,
        ) -> *mut std::ffi::c_void;
        fn QueryFullProcessImageNameW(
            hprocess: *mut std::ffi::c_void,
            dwflags: u32,
            lpexename: *mut u16,
            lpdwsize: *mut u32,
        ) -> i32;
        fn CloseHandle(hobject: *mut std::ffi::c_void) -> i32;
    }

    #[link(name = "advapi32")]
    unsafe extern "system" {
        fn RegOpenKeyExW(
            hkey: isize,
            lpsubkey: *const u16,
            uloptions: u32,
            samdesired: u32,
            phkresult: *mut isize,
        ) -> i32;
        fn RegEnumKeyExW(
            hkey: isize,
            dwindex: u32,
            lpname: *mut u16,
            lpcchname: *mut u32,
            lpreserved: *mut u32,
            lpclass: *mut u16,
            lpcchclass: *mut u32,
            lpftlastwritetime: *mut u64,
        ) -> i32;
        fn RegQueryValueExW(
            hkey: isize,
            lpvaluename: *const u16,
            lpreserved: *mut u32,
            lptype: *mut u32,
            lpdata: *mut u8,
            lpcbdata: *mut u32,
        ) -> i32;
        fn RegDeleteKeyW(hkey: isize, lpsubkey: *const u16) -> i32;
        fn RegCloseKey(hkey: isize) -> i32;
    }

    struct RegKeyGuard(isize);
    impl Drop for RegKeyGuard {
        fn drop(&mut self) {
            unsafe {
                let _ = RegCloseKey(self.0);
            }
        }
    }

    struct HandleGuard(*mut std::ffi::c_void);
    impl Drop for HandleGuard {
        fn drop(&mut self) {
            if !self.0.is_null() && self.0 != (-1_isize as *mut std::ffi::c_void) {
                unsafe {
                    let _ = CloseHandle(self.0);
                }
            }
        }
    }

    fn to_wide(text: &str) -> Result<Vec<u16>, String> {
        if text.contains('\0') {
            return Err("Path contains embedded NUL.".into());
        }
        Ok(std::ffi::OsStr::new(text)
            .encode_wide()
            .chain(Some(0))
            .collect())
    }

    fn os_to_wide(text: &std::ffi::OsStr) -> Result<Vec<u16>, String> {
        let units: Vec<u16> = text.encode_wide().collect();
        if units.contains(&0) {
            return Err("Path contains embedded NUL.".into());
        }
        let mut with_nul = units;
        with_nul.push(0);
        Ok(with_nul)
    }

    fn full_path_win32(path: &Path) -> Result<String, String> {
        let wide = os_to_wide(path.as_os_str())?;
        unsafe {
            let needed =
                GetFullPathNameW(wide.as_ptr(), 0, std::ptr::null_mut(), std::ptr::null_mut());
            if needed == 0 {
                return Err(std::io::Error::last_os_error().to_string());
            }
            let mut buffer = vec![0_u16; (needed as usize) + 2];
            let written = GetFullPathNameW(
                wide.as_ptr(),
                buffer.len() as u32,
                buffer.as_mut_ptr(),
                std::ptr::null_mut(),
            );
            if written == 0 || (written as usize) >= buffer.len() {
                return Err(std::io::Error::last_os_error().to_string());
            }
            Ok(std::ffi::OsString::from_wide(&buffer[..written as usize])
                .to_string_lossy()
                .into_owned())
        }
    }

    fn try_get_long_path_existing(path: &str) -> Option<String> {
        let wide = to_wide(path).ok()?;
        unsafe {
            let needed = GetLongPathNameW(wide.as_ptr(), std::ptr::null_mut(), 0);
            if needed == 0 {
                return None;
            }
            let mut buffer = vec![0_u16; (needed as usize) + 2];
            let written = GetLongPathNameW(wide.as_ptr(), buffer.as_mut_ptr(), buffer.len() as u32);
            if written == 0 || (written as usize) >= buffer.len() {
                return None;
            }
            Some(
                std::ffi::OsString::from_wide(&buffer[..written as usize])
                    .to_string_lossy()
                    .into_owned(),
            )
        }
    }

    pub fn long_full_path(path: &Path) -> Result<String, String> {
        let full = full_path_win32(path)?;
        if let Some(long) = try_get_long_path_existing(&full) {
            return Ok(long);
        }
        // When the target leaf directory does not exist yet (e.g. a brand-new
        // installation directory whose parent path contains an 8.3 short segment),
        // expand the deepest existing ancestor so pre-create and post-create tags match.
        let full_path = PathBuf::from(&full);
        let mut missing_parts = Vec::new();
        let mut cursor = full_path.as_path();
        while let Some(parent) = cursor.parent() {
            if let Some(name) = cursor.file_name() {
                missing_parts.push(name.to_os_string());
            } else {
                break;
            }
            let parent_str = parent.to_string_lossy();
            if let Some(long_parent) = try_get_long_path_existing(&parent_str) {
                let mut rebuilt = PathBuf::from(long_parent);
                for part in missing_parts.iter().rev() {
                    rebuilt.push(part);
                }
                return Ok(rebuilt.to_string_lossy().into_owned());
            }
            cursor = parent;
        }
        Ok(full)
    }

    fn expand_env_if_needed(value: &str, value_type: u32) -> String {
        if value_type != REG_EXPAND_SZ {
            return value.to_owned();
        }
        let Ok(wide) = to_wide(value) else {
            return value.to_owned();
        };
        unsafe {
            let needed = ExpandEnvironmentStringsW(wide.as_ptr(), std::ptr::null_mut(), 0);
            if needed == 0 {
                return value.to_owned();
            }
            let mut buffer = vec![0_u16; (needed as usize) + 2];
            let written =
                ExpandEnvironmentStringsW(wide.as_ptr(), buffer.as_mut_ptr(), buffer.len() as u32);
            if written == 0 || (written as usize) > buffer.len() {
                return value.to_owned();
            }
            let len = (written as usize).saturating_sub(1);
            std::ffi::OsString::from_wide(&buffer[..len])
                .to_string_lossy()
                .into_owned()
        }
    }

    fn read_reg_string(key: isize, value_name: &str) -> Option<String> {
        let wide_name = to_wide(value_name).ok()?;
        unsafe {
            let mut value_type = 0_u32;
            let mut byte_len = 0_u32;
            let status = RegQueryValueExW(
                key,
                wide_name.as_ptr(),
                std::ptr::null_mut(),
                &mut value_type,
                std::ptr::null_mut(),
                &mut byte_len,
            );
            if status != 0
                || (value_type != REG_SZ && value_type != REG_EXPAND_SZ)
                || byte_len == 0
                || byte_len > 128 * 1024
            {
                return None;
            }
            let mut buffer = vec![0_u8; (byte_len as usize) + 2];
            let mut actual_len = buffer.len() as u32;
            let status = RegQueryValueExW(
                key,
                wide_name.as_ptr(),
                std::ptr::null_mut(),
                &mut value_type,
                buffer.as_mut_ptr(),
                &mut actual_len,
            );
            if status != 0 || (value_type != REG_SZ && value_type != REG_EXPAND_SZ) {
                return None;
            }
            let u16_count = (actual_len as usize) / 2;
            let mut units = Vec::with_capacity(u16_count);
            for chunk in buffer[..u16_count * 2].chunks_exact(2) {
                units.push(u16::from_le_bytes([chunk[0], chunk[1]]));
            }
            if let Some(nul_pos) = units.iter().position(|&c| c == 0) {
                units.truncate(nul_pos);
            }
            let raw = std::ffi::OsString::from_wide(&units)
                .to_string_lossy()
                .into_owned();
            Some(expand_env_if_needed(&raw, value_type))
        }
    }

    fn matches_product_subkey(subkey_name: &str, product_name: &str) -> bool {
        if subkey_name.eq_ignore_ascii_case(product_name)
            || subkey_name.to_lowercase() == product_name.to_lowercase()
        {
            return true;
        }
        let prefix = format!("{}-", product_name.to_lowercase());
        subkey_name.to_lowercase().starts_with(&prefix)
    }

    fn normalize_registry_install_location(raw: &str) -> Option<String> {
        let trimmed = raw.trim().trim_matches('"').trim();
        if trimmed.is_empty() {
            return None;
        }
        let long = long_full_path(Path::new(trimmed)).ok()?;
        let clean = trim_trailing_separators(&long).to_owned();
        if clean.is_empty() {
            return None;
        }
        Some(clean)
    }

    pub fn find_installed_directories(product_name: &str) -> Result<Vec<String>, String> {
        if product_name.trim().is_empty() || product_name.contains(['\\', '/']) {
            return Err("Invalid product name.".into());
        }
        let uninstall_path = to_wide(r"Software\Microsoft\Windows\CurrentVersion\Uninstall")?;
        let views = [
            (HKEY_CURRENT_USER, 0_u32),
            (HKEY_CURRENT_USER, KEY_WOW64_64KEY),
            (HKEY_LOCAL_MACHINE, KEY_WOW64_64KEY),
            (HKEY_LOCAL_MACHINE, KEY_WOW64_32KEY),
        ];
        let mut by_lower: std::collections::BTreeMap<String, String> =
            std::collections::BTreeMap::new();

        for (hive, view_flag) in views {
            let mut root_key: isize = 0;
            let status = unsafe {
                RegOpenKeyExW(
                    hive,
                    uninstall_path.as_ptr(),
                    0,
                    KEY_ENUMERATE_SUB_KEYS | view_flag,
                    &mut root_key,
                )
            };
            if status != 0 {
                // Missing or restricted hive view must never abort installation discovery.
                continue;
            }
            let _root_guard = RegKeyGuard(root_key);
            let mut index = 0_u32;
            loop {
                let mut name_buf = [0_u16; 512];
                let mut name_len = name_buf.len() as u32;
                let enum_status = unsafe {
                    RegEnumKeyExW(
                        root_key,
                        index,
                        name_buf.as_mut_ptr(),
                        &mut name_len,
                        std::ptr::null_mut(),
                        std::ptr::null_mut(),
                        std::ptr::null_mut(),
                        std::ptr::null_mut(),
                    )
                };
                if enum_status == ERROR_NO_MORE_ITEMS {
                    break;
                }
                index += 1;
                if enum_status != 0 {
                    continue;
                }
                let subkey_name = std::ffi::OsString::from_wide(&name_buf[..name_len as usize])
                    .to_string_lossy()
                    .into_owned();
                // Filter strictly by name BEFORE opening any subkey so restricted
                // third-party Uninstall subkeys are never touched.
                if !matches_product_subkey(&subkey_name, product_name) {
                    continue;
                }
                let Ok(wide_subkey) = to_wide(&subkey_name) else {
                    continue;
                };
                let mut child_key: isize = 0;
                let open_status = unsafe {
                    RegOpenKeyExW(
                        root_key,
                        wide_subkey.as_ptr(),
                        0,
                        KEY_QUERY_VALUE | view_flag,
                        &mut child_key,
                    )
                };
                if open_status != 0 {
                    continue;
                }
                let _child_guard = RegKeyGuard(child_key);
                let Some(raw_location) = read_reg_string(child_key, "InstallLocation") else {
                    continue;
                };
                let Some(normalized) = normalize_registry_install_location(&raw_location) else {
                    continue;
                };
                let dir = Path::new(&normalized);
                if dir.join("uninstall.exe").is_file()
                    && (dir.join("trailsnap-desktop.exe").is_file()
                        || dir.join("TrailSnap.exe").is_file())
                {
                    by_lower
                        .entry(normalized.to_lowercase())
                        .or_insert(normalized);
                }
            }
        }
        Ok(by_lower.into_values().collect())
    }

    pub fn has_running_installed_processes(install_root_with_sep: &str) -> Result<bool, String> {
        let prefix_lower = install_root_with_sep.to_lowercase();
        let current_pid = std::process::id();
        unsafe {
            let snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
            if snapshot.is_null() || snapshot == (-1_isize as *mut std::ffi::c_void) {
                return Err(std::io::Error::last_os_error().to_string());
            }
            let _snap_guard = HandleGuard(snapshot);
            let mut entry: PROCESSENTRY32W = std::mem::zeroed();
            entry.dw_size = std::mem::size_of::<PROCESSENTRY32W>() as u32;
            if Process32FirstW(snapshot, &mut entry) == 0 {
                return Ok(false);
            }
            loop {
                let pid = entry.th32_process_id;
                if pid != 0 && pid != current_pid {
                    let name_len = entry
                        .sz_exe_file
                        .iter()
                        .position(|&c| c == 0)
                        .unwrap_or(entry.sz_exe_file.len());
                    let exe_name = std::ffi::OsString::from_wide(&entry.sz_exe_file[..name_len])
                        .to_string_lossy()
                        .to_lowercase();
                    if TARGET_PROCESS_NAMES.contains(&exe_name.as_str()) {
                        let process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid);
                        if !process.is_null() {
                            let _proc_guard = HandleGuard(process);
                            let mut path_buf = vec![0_u16; 32768];
                            let mut size = path_buf.len() as u32;
                            if QueryFullProcessImageNameW(
                                process,
                                0,
                                path_buf.as_mut_ptr(),
                                &mut size,
                            ) != 0
                            {
                                let raw_exe_path =
                                    std::ffi::OsString::from_wide(&path_buf[..size as usize])
                                        .to_string_lossy()
                                        .into_owned();
                                let normalized_exe = long_full_path(Path::new(&raw_exe_path))
                                    .unwrap_or(raw_exe_path);
                                if normalized_exe.to_lowercase().starts_with(&prefix_lower) {
                                    return Ok(true);
                                }
                            }
                        }
                    }
                }
                if Process32NextW(snapshot, &mut entry) == 0 {
                    break;
                }
            }
        }
        Ok(false)
    }

    pub fn migrate_installed_identity(
        install_directory: &str,
        instance_tag: &str,
        product_name: &str,
    ) -> Result<(), String> {
        if product_name.trim().is_empty()
            || product_name.contains(['\\', '/'])
            || instance_tag.trim().is_empty()
            || instance_tag.contains(['\\', '/'])
        {
            return Err("Invalid product name or instance tag.".into());
        }
        let install_root = normalized_install_root_with_slash(install_directory)?;
        let root_lower = trim_trailing_separators(&install_root).to_lowercase();

        let uninstall_root = to_wide(r"Software\Microsoft\Windows\CurrentVersion\Uninstall")?;
        let mut parent_key: isize = 0;
        let status = unsafe {
            RegOpenKeyExW(
                HKEY_CURRENT_USER,
                uninstall_root.as_ptr(),
                0,
                KEY_QUERY_VALUE | KEY_ENUMERATE_SUB_KEYS,
                &mut parent_key,
            )
        };
        if status != 0 {
            return Err(format!("Unable to open HKCU Uninstall key (code {status})"));
        }
        let _parent_guard = RegKeyGuard(parent_key);

        let replacement_name = to_wide(&format!("{product_name}-{instance_tag}"))?;
        let mut replacement_key: isize = 0;
        let rep_status = unsafe {
            RegOpenKeyExW(
                parent_key,
                replacement_name.as_ptr(),
                0,
                KEY_QUERY_VALUE,
                &mut replacement_key,
            )
        };
        if rep_status != 0 {
            return Err("Replacement uninstall entry is missing.".into());
        }
        let replacement_loc = {
            let _rep_guard = RegKeyGuard(replacement_key);
            read_reg_string(replacement_key, "InstallLocation")
        };
        let matches_root = |value: Option<String>| -> bool {
            value
                .and_then(|v| normalize_registry_install_location(&v))
                .is_some_and(|norm| norm.to_lowercase() == root_lower)
        };
        if !matches_root(replacement_loc) {
            return Err("Replacement uninstall entry does not match installation".into());
        }

        let legacy_name = to_wide(product_name)?;
        let mut legacy_key: isize = 0;
        let leg_status = unsafe {
            RegOpenKeyExW(
                parent_key,
                legacy_name.as_ptr(),
                0,
                KEY_QUERY_VALUE,
                &mut legacy_key,
            )
        };
        if leg_status == 0 {
            let legacy_loc = {
                let _leg_guard = RegKeyGuard(legacy_key);
                read_reg_string(legacy_key, "InstallLocation")
            };
            if matches_root(legacy_loc) {
                let del_status = unsafe { RegDeleteKeyW(parent_key, legacy_name.as_ptr()) };
                if del_status != 0 {
                    return Err(format!(
                        "Failed to delete obsolete legacy uninstall entry (code {del_status})"
                    ));
                }
            }
        }
        Ok(())
    }
}

#[cfg(not(windows))]
mod platform {
    use super::*;

    pub fn long_full_path(path: &Path) -> Result<String, String> {
        let absolute = if path.is_absolute() {
            path.to_path_buf()
        } else {
            std::env::current_dir()
                .map_err(|e| e.to_string())?
                .join(path)
        };
        if let Ok(canon) = absolute.canonicalize() {
            return Ok(canon.to_string_lossy().into_owned());
        }
        Ok(absolute.to_string_lossy().into_owned())
    }

    pub fn find_installed_directories(_product_name: &str) -> Result<Vec<String>, String> {
        Ok(Vec::new())
    }

    pub fn has_running_installed_processes(_install_root_with_sep: &str) -> Result<bool, String> {
        Ok(false)
    }

    pub fn migrate_installed_identity(
        _install_directory: &str,
        _instance_tag: &str,
        _product_name: &str,
    ) -> Result<(), String> {
        Ok(())
    }
}

pub use platform::{
    find_installed_directories, has_running_installed_processes, long_full_path,
    migrate_installed_identity,
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn utf16le_writer_omits_bom_and_preserves_chinese_paths() {
        let dir = std::env::temp_dir().join(format!("ts-inst-utf16-{}", uuid::Uuid::new_v4()));
        fs::create_dir_all(&dir).unwrap();
        let file = dir.join("paths.txt");
        write_utf16le_no_bom(&file, "D:\\行影集\\安装A\r\nE:\\TrailSnap").unwrap();
        let bytes = fs::read(&file).unwrap();
        assert!(!bytes.starts_with(&[0xFF, 0xFE]));
        let units: Vec<u16> = bytes
            .chunks_exact(2)
            .map(|c| u16::from_le_bytes([c[0], c[1]]))
            .collect();
        assert_eq!(
            String::from_utf16(&units).unwrap(),
            "D:\\行影集\\安装A\r\nE:\\TrailSnap"
        );
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn identity_hash_matches_python_and_powershell_contract_and_rejects_drive_roots() {
        let dir =
            std::env::temp_dir().join(format!("ts-inst-id-家庭安装-{}", uuid::Uuid::new_v4()));
        fs::create_dir_all(&dir).unwrap();
        let tag_without_slash = compute_instance_identity(&dir.to_string_lossy()).unwrap();
        let tag_with_slash =
            compute_instance_identity(&format!("{}{}", dir.display(), std::path::MAIN_SEPARATOR))
                .unwrap();
        assert_eq!(tag_without_slash.len(), 64);
        assert_eq!(tag_without_slash, tag_with_slash);

        let normalized = format!(
            "{}{}",
            trim_trailing_separators(&long_full_path(&dir).unwrap()),
            std::path::MAIN_SEPARATOR
        );
        let expected = format!("{:x}", Sha256::digest(normalized.to_lowercase().as_bytes()));
        assert_eq!(tag_without_slash, expected);

        #[cfg(windows)]
        {
            assert!(compute_instance_identity("C:\\").is_err());
            assert!(compute_instance_identity("C:").is_err());
        }
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn resource_staging_and_uninstall_preserve_userdata_and_configured_libraries() {
        let root = std::env::temp_dir().join(format!("ts-inst-res-{}", uuid::Uuid::new_v4()));
        fs::create_dir_all(root.join("server")).unwrap();
        fs::create_dir_all(root.join("ai")).unwrap();
        fs::create_dir_all(root.join("userdata")).unwrap();
        fs::write(root.join("server/obsolete.dll"), b"old").unwrap();
        fs::write(root.join("ai/obsolete.dll"), b"old").unwrap();
        fs::write(root.join("userdata/keep.jpg"), b"photo").unwrap();

        // Cleanup refuses when portable.json / build runtime is incomplete.
        fs::write(root.join("portable.json"), r#"{"activeBuild":"../bad"}"#).unwrap();
        assert!(stop_check_and_manage_resources(&root.to_string_lossy(), false, true).is_err());
        assert!(root.join("server/obsolete.dll").is_file());

        // PrepareInstall removes temporary server/ and ai/ when no library is inside.
        fs::write(
            root.join("instance.json"),
            r#"{"dataRoot":{"kind":"relative","path":"userdata"}}"#,
        )
        .unwrap();
        stop_check_and_manage_resources(&root.to_string_lossy(), true, false).unwrap();
        assert!(!root.join("server").exists());
        assert!(!root.join("ai").exists());
        assert_eq!(fs::read(root.join("userdata/keep.jpg")).unwrap(), b"photo");

        // Uninstall preserves app/ if configured library is inside app/, then removes when normal.
        fs::create_dir_all(root.join("app/v1/custom")).unwrap();
        fs::write(root.join("app/v1/program.exe"), b"bin").unwrap();
        fs::write(root.join("TrailSnap.exe"), b"launcher").unwrap();
        fs::write(
            root.join("instance.json"),
            r#"{"dataRoot":{"kind":"relative","path":"app/v1/custom"}}"#,
        )
        .unwrap();
        assert!(remove_instance_programs(&root.to_string_lossy()).is_err());
        assert!(root.join("app/v1/program.exe").is_file());

        fs::write(
            root.join("instance.json"),
            r#"{"dataRoot":{"kind":"relative","path":"userdata"}}"#,
        )
        .unwrap();
        remove_instance_programs(&root.to_string_lossy()).unwrap();
        assert!(!root.join("app").exists());
        assert!(!root.join("TrailSnap.exe").exists());
        assert!(root.join("instance.json").is_file());
        assert_eq!(fs::read(root.join("userdata/keep.jpg")).unwrap(), b"photo");
        fs::remove_dir_all(root).unwrap();
    }
}
