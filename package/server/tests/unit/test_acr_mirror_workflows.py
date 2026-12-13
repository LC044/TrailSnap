"""Unit and bash execution tests for Docker Hub / Aliyun ACR mirror workflows (REQ-310)."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Dict

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[4]
MIRROR_SCRIPT = REPO_ROOT / ".github/scripts/mirror-acr-image.sh"
AI_WORKFLOW = REPO_ROOT / ".github/workflows/docker-build-push-ai.yml"
FRONTEND_WORKFLOW = REPO_ROOT / ".github/workflows/docker-build-push-frontend.yml"


def _find_bash() -> str:
    if os.name == "nt":
        for candidate in (
            r"C:\Program Files\Git\bin\bash.exe",
            r"C:\Program Files\Git\usr\bin\bash.exe",
        ):
            if Path(candidate).is_file():
                return candidate
    found = shutil.which("bash")
    if not found:
        pytest.skip("bash executable is not available")
    return found


def _to_bash_path(path: Path) -> str:
    posix = path.resolve().as_posix()
    if os.name == "nt" and len(posix) >= 2 and posix[1] == ":":
        return f"/{posix[0].lower()}{posix[2:]}"
    return posix


def _parse_github_kv_file(path: Path) -> Dict[str, str]:
    if not path.exists():
        return {}
    lines = path.read_text(encoding="utf-8").splitlines()
    result: Dict[str, str] = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        if "<<" in line:
            key, delimiter = line.split("<<", 1)
            i += 1
            buf = []
            while i < len(lines) and lines[i] != delimiter:
                buf.append(lines[i])
                i += 1
            result[key] = "\n".join(buf)
        elif "=" in line:
            key, val = line.split("=", 1)
            result[key] = val
        i += 1
    return result


def _get_step_by_id(workflow: dict, job_name: str, step_id: str) -> dict:
    for step in workflow["jobs"][job_name]["steps"]:
        if step.get("id") == step_id:
            return step
    raise KeyError(f"Step id {step_id!r} not found in job {job_name!r}")


def test_script_has_lf_line_endings_and_safe_password_stdin():
    raw = MIRROR_SCRIPT.read_bytes()
    assert b"\r\n" not in raw, "mirror-acr-image.sh must use LF line endings"
    text = raw.decode("utf-8")
    assert "--password-stdin" in text
    assert "--password " not in text


def test_ai_and_frontend_workflow_yaml_contracts():
    ai_wf = yaml.safe_load(AI_WORKFLOW.read_text(encoding="utf-8"))
    fe_wf = yaml.safe_load(FRONTEND_WORKFLOW.read_text(encoding="utf-8"))

    for wf, job_name in ((ai_wf, "build-and-push-ai"), (fe_wf, "build-and-push-frontend")):
        on_cfg = wf.get("on") or wf.get(True)
        assert ".github/scripts/mirror-acr-image.sh" in on_cfg["pull_request"]["paths"]
        assert ".github/scripts/mirror-acr-image.sh" in on_cfg["push"]["paths"]
        dispatch_inputs = on_cfg["workflow_dispatch"]["inputs"]
        assert "mirror_version" in dispatch_inputs
        assert "mirror_digest" in dispatch_inputs

        assert "concurrency" in wf
        assert wf["concurrency"]["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"

        job = wf["jobs"][job_name]
        assert job["timeout-minutes"] <= 180

        build_step = _get_step_by_id(wf, job_name, "build")
        assert build_step["uses"] == "docker/build-push-action@v5"
        assert build_step["with"]["tags"] == "${{ env.DOCKER_HUB_TAGS }}"
        assert "ACR_REGISTRY" not in str(build_step["with"]["tags"])

        mirror_step = _get_step_by_id(wf, job_name, "acr_mirror")
        assert mirror_step["continue-on-error"] == "${{ github.event_name == 'pull_request' }}"
        assert "mirror-acr-image.sh" in mirror_step["run"]

    ai_on = ai_wf.get("on") or ai_wf.get(True)
    variant_opts = ai_on["workflow_dispatch"]["inputs"]["mirror_variant"]["options"]
    assert variant_opts == ["all", "cpu", "gpu", "openvino", "vulkan"]
    assert ai_wf["jobs"]["build-and-push-ai"]["strategy"]["fail-fast"] is False


def _run_workflow_bash_step(tmp_path: Path, script: str, extra_env: Dict[str, str]) -> subprocess.CompletedProcess:
    bash = _find_bash()
    gh_env = tmp_path / "github_env"
    gh_out = tmp_path / "github_out"
    gh_env.write_text("", encoding="utf-8")
    gh_out.write_text("", encoding="utf-8")
    env = os.environ.copy()
    env.update(
        {
            "GITHUB_ENV": _to_bash_path(gh_env),
            "GITHUB_OUTPUT": _to_bash_path(gh_out),
            "GITHUB_SHA": "8c469efd3aec857f1ad60099c867affb3d811ff8",
        }
    )
    env.update(extra_env)
    return subprocess.run([bash, "-c", script], env=env, capture_output=True, text=True, timeout=15)


@pytest.mark.parametrize(
    "event_name,github_ref,matrix_type,tag_suffix,expected_primary,expected_aliases,expected_hub_tags",
    [
        (
            "push",
            "refs/tags/v0.22.3",
            "cpu",
            "-cpu",
            "0.22.3-cpu",
            "0.22.3 latest-cpu latest",
            [
                "siyuan044/trailsnap-ai:0.22.3-cpu",
                "siyuan044/trailsnap-ai:0.22.3",
                "siyuan044/trailsnap-ai:latest-cpu",
                "siyuan044/trailsnap-ai:latest",
            ],
        ),
        (
            "push",
            "refs/tags/v0.22.3",
            "gpu",
            "-gpu",
            "0.22.3-gpu",
            "latest-gpu",
            [
                "siyuan044/trailsnap-ai:0.22.3-gpu",
                "siyuan044/trailsnap-ai:latest-gpu",
            ],
        ),
        (
            "pull_request",
            "refs/pull/599/merge",
            "cpu",
            "-cpu",
            "preview",
            "",
            ["siyuan044/trailsnap-ai:preview"],
        ),
        (
            "schedule",
            "refs/heads/master",
            "cpu",
            "-cpu",
            "master-cpu",
            "master",
            [
                "siyuan044/trailsnap-ai:master-cpu",
                "siyuan044/trailsnap-ai:master",
            ],
        ),
        (
            "push",
            "refs/heads/feat/AI_Test",
            "vulkan",
            "-vulkan",
            "feat-ai_test-vulkan",
            "",
            ["siyuan044/trailsnap-ai:feat-ai_test-vulkan"],
        ),
    ],
)
def test_ai_tag_resolution_matches_legacy_tag_sets(
    tmp_path: Path,
    event_name: str,
    github_ref: str,
    matrix_type: str,
    tag_suffix: str,
    expected_primary: str,
    expected_aliases: str,
    expected_hub_tags: list[str],
):
    ai_wf = yaml.safe_load(AI_WORKFLOW.read_text(encoding="utf-8"))
    set_tags_script = _get_step_by_id(ai_wf, "build-and-push-ai", "set-tags")["run"]
    proc = _run_workflow_bash_step(
        tmp_path,
        set_tags_script,
        {
            "EVENT_NAME": event_name,
            "GITHUB_REF": github_ref,
            "MATRIX_TYPE": matrix_type,
            "TAG_SUFFIX": tag_suffix,
            "MIRROR_VERSION": "",
            "MIRROR_VARIANT": "all",
            "MIRROR_DIGEST": "",
            "ACR_ENABLED": "true",
            "DOCKER_HUB_USERNAME": "siyuan044",
        },
    )
    assert proc.returncode == 0, proc.stderr
    parsed = _parse_github_kv_file(tmp_path / "github_env")
    assert parsed["PRIMARY_TAG"] == expected_primary
    assert parsed["ALIAS_TAGS"] == expected_aliases
    assert parsed["DOCKER_HUB_TAGS"].splitlines() == expected_hub_tags


def test_ai_variant_activation_and_mirror_recovery_validation(tmp_path: Path):
    ai_wf = yaml.safe_load(AI_WORKFLOW.read_text(encoding="utf-8"))
    active_script = _get_step_by_id(ai_wf, "build-and-push-ai", "active")["run"]
    set_tags_script = _get_step_by_id(ai_wf, "build-and-push-ai", "set-tags")["run"]

    # PR only runs cpu, skips gpu
    proc_pr_gpu = _run_workflow_bash_step(
        tmp_path,
        active_script,
        {
            "EVENT_NAME": "pull_request",
            "MATRIX_TYPE": "gpu",
            "MIRROR_VERSION": "",
            "MIRROR_VARIANT": "all",
            "MIRROR_DIGEST": "",
        },
    )
    assert proc_pr_gpu.returncode == 0
    assert _parse_github_kv_file(tmp_path / "github_out")["run"] == "false"

    # Mirror recovery targeting single variant gpu activates only gpu
    for variant, expected in (("cpu", "false"), ("gpu", "true")):
        sub = tmp_path / f"act-{variant}"
        sub.mkdir()
        proc = _run_workflow_bash_step(
            sub,
            active_script,
            {
                "EVENT_NAME": "workflow_dispatch",
                "MATRIX_TYPE": variant,
                "MIRROR_VERSION": "0.22.3",
                "MIRROR_VARIANT": "gpu",
                "MIRROR_DIGEST": "",
            },
        )
        assert proc.returncode == 0
        assert _parse_github_kv_file(sub / "github_out")["run"] == expected

    # mirror_digest with mirror_variant=all must be rejected
    bad_sub = tmp_path / "bad-digest-all"
    bad_sub.mkdir()
    bad_proc = _run_workflow_bash_step(
        bad_sub,
        set_tags_script,
        {
            "EVENT_NAME": "workflow_dispatch",
            "GITHUB_REF": "refs/heads/master",
            "MATRIX_TYPE": "gpu",
            "TAG_SUFFIX": "-gpu",
            "MIRROR_VERSION": "0.22.3",
            "MIRROR_VARIANT": "all",
            "MIRROR_DIGEST": "sha256:" + "a" * 64,
            "ACR_ENABLED": "true",
            "DOCKER_HUB_USERNAME": "siyuan044",
        },
    )
    assert bad_proc.returncode != 0
    assert "mirror_variant" in (bad_proc.stdout + bad_proc.stderr)


def test_frontend_tag_resolution(tmp_path: Path):
    fe_wf = yaml.safe_load(FRONTEND_WORKFLOW.read_text(encoding="utf-8"))
    set_tags_script = _get_step_by_id(fe_wf, "build-and-push-frontend", "set-tags")["run"]

    proc = _run_workflow_bash_step(
        tmp_path,
        set_tags_script,
        {
            "EVENT_NAME": "push",
            "GITHUB_REF": "refs/tags/v0.22.3",
            "MIRROR_VERSION": "",
            "MIRROR_DIGEST": "",
            "ACR_ENABLED": "true",
            "DOCKER_HUB_USERNAME": "siyuan044",
        },
    )
    assert proc.returncode == 0, proc.stderr
    parsed = _parse_github_kv_file(tmp_path / "github_env")
    assert parsed["PRIMARY_TAG"] == "0.22.3"
    assert parsed["ALIAS_TAGS"] == "latest"
    assert parsed["DOCKER_HUB_TAGS"].splitlines() == [
        "siyuan044/trailsnap-frontend:0.22.3",
        "siyuan044/trailsnap-frontend:latest",
    ]


def _install_fake_skopeo(bin_dir: Path) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    skopeo_path = bin_dir / "skopeo"
    skopeo_path.write_text(
        """#!/usr/bin/env bash
set -euo pipefail
echo "$*" >> "$FAKE_SKOPEO_LOG"
cmd=$1
shift
case "$cmd" in
  login)
    stdin_pw=$(cat)
    echo "LOGIN_PW=$stdin_pw" >> "$FAKE_SKOPEO_LOG"
    exit 0
    ;;
  inspect)
    target="${!#}"
    if [[ "$target" == *"mismatch-tag"* ]]; then
      printf '%s' '{"corrupted":true}'
    else
      printf '%s' "$FAKE_MANIFEST_JSON"
    fi
    exit 0
    ;;
  copy)
    src="${@: -2:1}"
    dst="${!#}"
    echo "COPY ${src} -> ${dst}" >> "$FAKE_SKOPEO_COPIES"
    count_file="$FAKE_SKOPEO_STATE/copy_count"
    count=0
    if [[ -f "$count_file" ]]; then count=$(cat "$count_file"); fi
    count=$((count + 1))
    echo "$count" > "$count_file"
    if [[ "${FAIL_FIRST_COPY:-0}" == "1" && "$count" -eq 1 ]]; then
      exit 124
    fi
    exit 0
    ;;
  *)
    echo "Unexpected skopeo command: $cmd" >&2
    exit 2
    ;;
esac
""",
        encoding="utf-8",
        newline="\n",
    )
    skopeo_path.chmod(skopeo_path.stat().st_mode | stat.S_IEXEC)
    return skopeo_path


def test_mirror_acr_image_retries_primary_and_reuses_acr_for_aliases(tmp_path: Path):
    bash = _find_bash()
    bin_dir = tmp_path / "bin"
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    _install_fake_skopeo(bin_dir)

    manifest_json = '{"schemaVersion":2,"mediaType":"application/vnd.oci.image.index.v1+json"}'
    expected_digest = "sha256:" + hashlib.sha256(manifest_json.encode("utf-8")).hexdigest()

    log_file = tmp_path / "skopeo.log"
    copies_file = tmp_path / "copies.log"
    auth_dir = tmp_path / "docker-cfg"

    env = os.environ.copy()
    bash_bin_dir = _to_bash_path(bin_dir)
    script_path = _to_bash_path(MIRROR_SCRIPT)
    env.update(
        {
            "DOCKER_HUB_USERNAME": "siyuan044",
            "IMAGE_NAME": "trailsnap-ai",
            "PRIMARY_TAG": "0.22.3-cpu",
            "ALIAS_TAGS": "0.22.3 latest-cpu latest 0.22.3-cpu",
            "IMAGE_DIGEST": expected_digest,
            "MIRROR_ONLY": "false",
            "ACR_REGISTRY": "crpi-test.cn-hangzhou.personal.cr.aliyuncs.com",
            "ACR_NAMESPACE": "siyuan044",
            "ACR_USERNAME": "acr-user",
            "ACR_PASSWORD": "super-secret-password",
            "DOCKER_CONFIG": _to_bash_path(auth_dir),
            "COPY_ATTEMPTS": "3",
            "RETRY_SLEEP_SECONDS": "0",
            "FAKE_MANIFEST_JSON": manifest_json,
            "FAKE_SKOPEO_LOG": _to_bash_path(log_file),
            "FAKE_SKOPEO_COPIES": _to_bash_path(copies_file),
            "FAKE_SKOPEO_STATE": _to_bash_path(state_dir),
            "FAIL_FIRST_COPY": "1",
        }
    )

    proc = subprocess.run(
        [bash, "-c", f'export PATH="{bash_bin_dir}:$PATH"; bash "{script_path}"'],
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert proc.returncode == 0, f"STDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "ACR publication verified (trailsnap-ai): 0.22.3-cpu 0.22.3 latest-cpu latest" in proc.stdout

    copies = copies_file.read_text(encoding="utf-8").splitlines()
    # Attempt 1 timed out (124) on primary tag, attempt 2 succeeded, then 3 intra-ACR aliases ran (deduping 0.22.3-cpu)
    assert copies == [
        f"COPY docker://siyuan044/trailsnap-ai@{expected_digest} -> docker://crpi-test.cn-hangzhou.personal.cr.aliyuncs.com/siyuan044/trailsnap-ai:0.22.3-cpu",
        f"COPY docker://siyuan044/trailsnap-ai@{expected_digest} -> docker://crpi-test.cn-hangzhou.personal.cr.aliyuncs.com/siyuan044/trailsnap-ai:0.22.3-cpu",
        f"COPY docker://crpi-test.cn-hangzhou.personal.cr.aliyuncs.com/siyuan044/trailsnap-ai@{expected_digest} -> docker://crpi-test.cn-hangzhou.personal.cr.aliyuncs.com/siyuan044/trailsnap-ai:0.22.3",
        f"COPY docker://crpi-test.cn-hangzhou.personal.cr.aliyuncs.com/siyuan044/trailsnap-ai@{expected_digest} -> docker://crpi-test.cn-hangzhou.personal.cr.aliyuncs.com/siyuan044/trailsnap-ai:latest-cpu",
        f"COPY docker://crpi-test.cn-hangzhou.personal.cr.aliyuncs.com/siyuan044/trailsnap-ai@{expected_digest} -> docker://crpi-test.cn-hangzhou.personal.cr.aliyuncs.com/siyuan044/trailsnap-ai:latest",
    ]
    full_log = log_file.read_text(encoding="utf-8")
    assert "LOGIN_PW=super-secret-password" in full_log


def test_mirror_only_auto_resolves_digest_and_rejects_mismatch(tmp_path: Path):
    bash = _find_bash()
    bin_dir = tmp_path / "bin"
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    _install_fake_skopeo(bin_dir)

    manifest_json = '{"schemaVersion":2,"layers":[{"size":4055492904}]}'
    expected_digest = "sha256:" + hashlib.sha256(manifest_json.encode("utf-8")).hexdigest()

    bash_bin_dir = _to_bash_path(bin_dir)
    script_path = _to_bash_path(MIRROR_SCRIPT)
    base_env = os.environ.copy()
    base_env.update(
        {
            "DOCKER_HUB_USERNAME": "siyuan044",
            "IMAGE_NAME": "trailsnap-ai",
            "PRIMARY_TAG": "0.22.3-gpu",
            "ALIAS_TAGS": "latest-gpu",
            "IMAGE_DIGEST": "",
            "MIRROR_ONLY": "true",
            "ACR_REGISTRY": "crpi-test.cn-hangzhou.personal.cr.aliyuncs.com",
            "ACR_NAMESPACE": "siyuan044",
            "ACR_USERNAME": "acr-user",
            "ACR_PASSWORD": "pw",
            "DOCKER_CONFIG": _to_bash_path(tmp_path / "cfg"),
            "RETRY_SLEEP_SECONDS": "0",
            "FAKE_MANIFEST_JSON": manifest_json,
            "FAKE_SKOPEO_LOG": _to_bash_path(tmp_path / "skopeo.log"),
            "FAKE_SKOPEO_COPIES": _to_bash_path(tmp_path / "copies.log"),
            "FAKE_SKOPEO_STATE": _to_bash_path(state_dir),
        }
    )

    ok_proc = subprocess.run(
        [bash, "-c", f'export PATH="{bash_bin_dir}:$PATH"; bash "{script_path}"'],
        env=base_env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert ok_proc.returncode == 0, ok_proc.stderr
    assert f"Resolved source digest: docker://siyuan044/trailsnap-ai:0.22.3-gpu -> {expected_digest}" in ok_proc.stdout

    # Wrong pinned IMAGE_DIGEST in MIRROR_ONLY mode must fail before copying
    bad_env = dict(base_env)
    bad_env["IMAGE_DIGEST"] = "sha256:" + "f" * 64
    bad_proc = subprocess.run(
        [bash, "-c", f'export PATH="{bash_bin_dir}:$PATH"; bash "{script_path}"'],
        env=bad_env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert bad_proc.returncode != 0
    assert "Source tag digest mismatch" in bad_proc.stderr
