# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules, copy_metadata

root = Path(SPECPATH)

hiddenimports = (
    ["hnswlib"]
    +
    collect_submodules("app")
    + collect_submodules("railway")
    + collect_submodules("uvicorn")
    + collect_submodules("passlib.handlers")
    + collect_submodules("sqlalchemy.dialects.postgresql")
)

datas = [
    (str(root / 'app' / 'service' / 'clip_catalog.json'), 'app/service'),
    (str(root / "resources"), "resources"),
    (str(root / "alembic_sqlite"), "alembic_sqlite"),
    (str(root / "railway" / "migrations"), "railway/migrations"),
    (str(root / "alembic" / "railway_versions"), "alembic/railway_versions"),
]
for package in ("fastapi", "pydantic", "passlib", "langchain", "langchain_core", "langgraph"):
    try:
        datas += copy_metadata(package)
    except Exception:
        pass

# scipy / numpy / scikit-learn ship native Fortran/BLAS libraries (e.g.
# libgfortran-<hash>.so.5.0.0) inside <pkg>.libs directories. PyInstaller's
# default hooks do not always bundle them, which leaves the frozen sidecar
# referencing a .so that cannot be found later — and when Tauri's linuxdeploy
# walks the ELF dependencies to assemble the AppImage it aborts with
# "Could not find dependency: libgfortran-...so.5.0.0". collect_all pulls the
# submodules, data files AND the .libs binaries for each package.
binaries = []
for package in ("numpy", "scipy", "sklearn", "rawpy"):
    try:
        pkg_datas, pkg_binaries, pkg_hiddenimports = collect_all(package)
    except Exception:
        continue
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hiddenimports

# Linux rawpy wheels keep auditwheel-renamed dependencies beside the package.
# collect_all only searches inside rawpy; libraw_r then references missing
# liblcms2-<hash>.so during linuxdeploy. Collect the sibling libraries into
# the sidecar library directory, where both PyInstaller and linuxdeploy resolve
# the ELF dependencies (installing the system liblcms2 cannot satisfy this name).
if sys.platform.startswith('linux'):
    from importlib.util import find_spec
    rawpy_spec = find_spec('rawpy')
    if rawpy_spec and rawpy_spec.origin:
        wheel_libs = Path(rawpy_spec.origin).parent.parent / 'rawpy.libs'
        for library in wheel_libs.glob('*.so*'):
            binaries.append((str(library), '.'))

a = Analysis(
    [str(root / "desktop_entry.py")],
    pathex=[str(root)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="trailsnap-server",
    icon=str(root.parent / "desktop" / "src-tauri" / "icons" / "icon.ico") if sys.platform == "win32" else None,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    # Keep the console subsystem so redirected diagnostics remain available in
    # server.err.log. The Tauri shell starts this executable with Windows'
    # CREATE_NO_WINDOW flag, so no console is shown to the user.
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="trailsnap-server",
)
