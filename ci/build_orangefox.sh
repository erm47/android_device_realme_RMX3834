#!/usr/bin/env bash
# Manual GitLab CI build for the RMX3834 OrangeFox fox_12.1 (R12.0) recovery.
#
# Runs only from the manual `build-orangefox` GitLab CI job (never automatic
# on push or merge request).  It reproduces the former GitHub Actions build
# job with GitLab CI variables:
#   RUN_NUMBER                     internal build number (default 17)
#   RUN_ATTEMPT                    internal attempt suffix (default 1)
#   REFERENCE_VENDOR_BOOT_URL      optional HTTPS stock vendor_boot URL
#   OF_DEFAULT_KEYMASTER_VERSION   optional KeyMint version, empty by default
#
# The old GitHub Actions artifact-download route is intentionally unsupported
# here: REFERENCE_VENDOR_BOOT_ARTIFACT / REFERENCE_VENDOR_BOOT_RUN_ID fail
# loudly if set.  Use REFERENCE_VENDOR_BOOT_URL instead.
#
# Safety: the 45 GiB free-disk floor, host prerequisite check, reference
# vendor_boot magic/header-v4 check, reference repack marker verification and
# diagnostic payload verification are all fail-closed and must not be bypassed.
# The build applies the audited run-8 DRM transforms plus the run-11
# update_plane_fb() blank-state guard, verifies the expanded diagnostic payload
# and ships the run-11 VINTF/SELinux/init/ueventd overlay plus the run-12
# linker-config/service-env/SELinux/boot-AIDL overlay fixes from the device
# tree.  The run-14 KeyMint patchlevel alignment is applied by
# tools/prepare_recovery.py via KEYMINT_PATCHLEVEL_OVERRIDES when it merges
# the stock vendor ramdisk into the generated recovery prop.default, and the
# prepared root properties are verified against the required override values
# (ro.build.version.security_patch=2026-11-01 and
# ro.vendor.build.security_patch=2026-07-01) after the build.  Run-15 adds a
# per-service boot HAL compatibility directory populated at prepare time from
# the stock ramdisk's libc++.so/libbase.so plus the boot-hal-1-2 rc; the build
# verifies the prepared compat libraries (regular non-empty ELF matching stock
# SHA-256) and the rc's boot-compat-first LD_LIBRARY_PATH.  Run-16 replaces
# the service binary with the stock SPRD HIDL wrapper (registered for the
# parent 1.0/1.1/1.2 interfaces with the vendor descriptor), adds
# /system/lib64/hw to the boot-compat-first LD_LIBRARY_PATH, and overlays a
# minimal one-line vendor/etc/selinux/vendor_hwservice_contexts label for
# vendor.sprd.hardware.boot::IBootControl -> hal_bootctl_hwservice.  The build
# verifies the prepared wrapper ELF/size/SHA-256, rc, hwservice label and
# stock boot impl in verify_run16_stage.  Run-17 adds three fixes: a single
# install_keyring under on init in recovery/root/init.recovery.common.rc so
# the fscrypt-provisioning keyring exists before vold; the fastboot-only
# bounded configfs UDC bind retry helper
# recovery/root/system/bin/rmx3834-usb-fastboot-bind.sh with disabled oneshot
# service rmx3834-usb-fastboot-bind in recovery/root/init.recovery.usb.rc; and
# tools/patch_fox_theme.py applied to the synced bootable/recovery tree to fix
# over-1600 OrangeFox stock-theme layouts on the 720x1600 panel, the
# splash.xml h="1920" typo and a missing-height guard in gui/pages.cpp.  The
# patch writes FOX_THEME_PATCHED.txt and verify_run17_stage checks the
# prepared install_keyring, executable fastboot helper/service and patched
# theme payload.
# The default GitLab.com shared runner may not have enough disk or RAM or the
# long job timeout needed for a full AOSP/OrangeFox build; the capacity check
# fails before syncing when that is the case.  See README.md.

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${RMX3834_REPO_ROOT:-$(cd -- "$SCRIPT_DIR/.." && pwd)}"
WORK_ROOT="${RMX3834_CI_WORK_DIR:-$REPO_ROOT/.gitlab-build}"
ARTIFACTS_DIR="${RMX3834_CI_ARTIFACTS_DIR:-$REPO_ROOT/artifacts}"
DEVICE_DEST="$WORK_ROOT/workspace/device/realme/RMX3834"
OUT_DIR="$WORK_ROOT/workspace/out/target/product/RMX3834"

RUN_NUMBER="${RUN_NUMBER:-17}"
RUN_ATTEMPT="${RUN_ATTEMPT:-1}"
REFERENCE_VENDOR_BOOT_URL="${REFERENCE_VENDOR_BOOT_URL:-}"
OF_DEFAULT_KEYMASTER_VERSION="${OF_DEFAULT_KEYMASTER_VERSION:-}"

HAS_REFERENCE="false"
REFERENCE_PATH=""
BUILD_STATUS=0
VERIFY_REF_STATUS=0
DIAG_STATUS=0
DIAG_RESULT="not run"
RUN14_STATUS=0
RUN14_RESULT="not run"
RUN15_STATUS=0
RUN15_RESULT="not run"
RUN16_STATUS=0
RUN16_RESULT="not run"
RUN17_STATUS=0
RUN17_RESULT="not run"
BUILD_RESULT="not run"
REF_VERIFY_DONE=0
FINALIZE_DONE=0
FINALIZE_STATUS=0
SUMMARY_STATUS=0
COLLECT_STATUS=0

export PATH="${HOME:-/root}/bin:${HOME:-/root}/.local/bin:$PATH"
export LC_ALL=C

cd -- "$REPO_ROOT"

fail() {
  echo "ERROR: $*" >&2
  exit 1
}

validate_inputs() {
  if ! [[ "$RUN_NUMBER" =~ ^[1-9][0-9]{0,9}$ ]]; then
    fail "RUN_NUMBER must be a positive integer (1-10 digits, default 17)"
  fi
  if ! [[ "$RUN_ATTEMPT" =~ ^[1-9][0-9]{0,9}$ ]]; then
    fail "RUN_ATTEMPT must be a positive integer (1-10 digits, default 1)"
  fi
  if [ -n "${REFERENCE_VENDOR_BOOT_ARTIFACT:-}" ] \
    || [ -n "${REFERENCE_VENDOR_BOOT_RUN_ID:-}" ] \
    || [ -n "${reference_vendor_boot_artifact:-}" ] \
    || [ -n "${reference_vendor_boot_run_id:-}" ]; then
    fail "GitLab CI does not support the former GitHub Actions artifact route (REFERENCE_VENDOR_BOOT_ARTIFACT / REFERENCE_VENDOR_BOOT_RUN_ID). Leave those unset and use REFERENCE_VENDOR_BOOT_URL with a direct HTTPS URL, or leave all reference variables unset."
  fi
  if [ -n "${reference_vendor_boot_url:-}" ] || [ -n "${of_default_keymaster_version:-}" ]; then
    fail "Use uppercase GitLab CI variables REFERENCE_VENDOR_BOOT_URL and OF_DEFAULT_KEYMASTER_VERSION (GitLab CI variable names are case-sensitive)."
  fi
  if [ -n "$REFERENCE_VENDOR_BOOT_URL" ]; then
    if [ "${#REFERENCE_VENDOR_BOOT_URL}" -gt 2048 ]; then
      fail "REFERENCE_VENDOR_BOOT_URL is too long (max 2048 characters)"
    fi
    if [[ "$REFERENCE_VENDOR_BOOT_URL" != https://* ]]; then
      fail "REFERENCE_VENDOR_BOOT_URL must be an https:// URL"
    fi
    if [[ "$REFERENCE_VENDOR_BOOT_URL" =~ [[:space:][:cntrl:]] ]]; then
      fail "REFERENCE_VENDOR_BOOT_URL must not contain whitespace or control characters"
    fi
  fi
  if [ -n "$OF_DEFAULT_KEYMASTER_VERSION" ]; then
    if [ "${#OF_DEFAULT_KEYMASTER_VERSION}" -gt 16 ] \
      || ! [[ "$OF_DEFAULT_KEYMASTER_VERSION" =~ ^[0-9]+(\.[0-9]+)?$ ]]; then
      fail "OF_DEFAULT_KEYMASTER_VERSION must look like 4.1 (or be empty)"
    fi
  fi

  if [ -n "$REFERENCE_VENDOR_BOOT_URL" ]; then
    echo "Input validation passed: RUN_NUMBER=${RUN_NUMBER} RUN_ATTEMPT=${RUN_ATTEMPT}, reference=https URL"
  else
    echo "Input validation passed: RUN_NUMBER=${RUN_NUMBER} RUN_ATTEMPT=${RUN_ATTEMPT}, no reference vendor_boot"
  fi
  if [ -n "$OF_DEFAULT_KEYMASTER_VERSION" ]; then
    echo "OF_DEFAULT_KEYMASTER_VERSION will be set to ${OF_DEFAULT_KEYMASTER_VERSION}"
  else
    echo "OF_DEFAULT_KEYMASTER_VERSION left unset (stock uses KeyMint 2.0)"
  fi
}

show_env() {
  echo "== Runner environment =="
  echo "Project: ${CI_PROJECT_PATH:-unknown} (${CI_PROJECT_URL:-unknown})"
  echo "Pipeline: id=${CI_PIPELINE_ID:-unknown} iid=${CI_PIPELINE_IID:-unknown} source=${CI_PIPELINE_SOURCE:-unknown}"
  echo "Job: id=${CI_JOB_ID:-unknown} ref=${CI_COMMIT_REF_NAME:-unknown} commit=${CI_COMMIT_SHA:-unknown}"
  echo "Runner: ${CI_RUNNER_DESCRIPTION:-unknown}"
  echo "Internal run: RUN_NUMBER=${RUN_NUMBER} RUN_ATTEMPT=${RUN_ATTEMPT} artifact=OrangeFox-RMX3834-fox_12.1-run-${RUN_NUMBER}-${RUN_ATTEMPT}"
  uname -a || true
  echo "CPU count: $(nproc 2>/dev/null || echo unknown)"
  free -h || true
  df -h . || true
}

reset_work_dirs() {
  case "$WORK_ROOT" in
    "$REPO_ROOT"/*) ;;
    *) fail "RMX3834_CI_WORK_DIR must be inside $REPO_ROOT" ;;
  esac
  case "$ARTIFACTS_DIR" in
    "$REPO_ROOT"/*) ;;
    *) fail "RMX3834_CI_ARTIFACTS_DIR must be inside $REPO_ROOT" ;;
  esac
  rm -rf -- "$WORK_ROOT" "$ARTIFACTS_DIR"
  mkdir -p -- "$WORK_ROOT" "$ARTIFACTS_DIR"
}

in_container() {
  [ -f /.dockerenv ] || [ -f /run/.containerenv ]
}

root_cmd() {
  if [ "$(id -u)" -eq 0 ]; then
    ROOT_CMD=()
  elif command -v sudo >/dev/null 2>&1; then
    ROOT_CMD=(sudo)
  else
    fail "Container is not running as root and sudo is unavailable; cannot install build dependencies"
  fi
}

cleanup_and_install_dependencies() {
  export DEBIAN_FRONTEND=noninteractive
  if in_container; then
    root_cmd
    echo "== Clean up ephemeral container filesystem =="
    df -h / || true
    "${ROOT_CMD[@]}" rm -rf -- \
      /usr/local/lib/android \
      /usr/share/dotnet \
      /opt/ghc \
      /usr/local/.ghcup \
      /opt/hostedtoolcache \
      /usr/local/share/chromium || true
    "${ROOT_CMD[@]}" apt-get clean || true
    if command -v docker >/dev/null 2>&1; then
      docker system prune -af --volumes >/dev/null 2>&1 || true
    fi
    echo "Disk usage after cleanup:"
    df -h / || true

    echo "== Install build dependencies (ephemeral container) =="
    "${ROOT_CMD[@]}" apt-get update
    "${ROOT_CMD[@]}" apt-get install -y \
      git-core \
      gnupg \
      flex \
      bison \
      build-essential \
      gcc-multilib \
      g++-multilib \
      gperf \
      bc \
      zip \
      unzip \
      curl \
      zlib1g-dev \
      libc6-dev-i386 \
      libncurses-dev \
      libssl-dev \
      libelf-dev \
      x11proto-core-dev \
      libx11-dev \
      libgl1-mesa-dev \
      libxml2-utils \
      xsltproc \
      fontconfig \
      python3 \
      binutils \
      file \
      rsync \
      device-tree-compiler \
      libfdt-dev \
      cpio \
      lz4
    "${ROOT_CMD[@]}" apt-get clean
  else
    echo "== Not running inside an ephemeral container; skipping disk cleanup and apt-get install =="
    echo "Self-managed runner must pre-provision the build dependencies (checked below)."
  fi
}

ensure_python() {
  if ! command -v python3 >/dev/null 2>&1; then
    fail "python3 is not installed"
  fi
  if command -v python >/dev/null 2>&1 \
    && python -c 'import sys; raise SystemExit(0 if sys.version_info.major == 3 else 1)' >/dev/null 2>&1; then
    echo "python already resolves to Python 3: $(command -v python)"
  else
    mkdir -p "$HOME/.local/bin"
    ln -sf "$(command -v python3)" "$HOME/.local/bin/python"
    echo "Queued Python 3 symlink in $HOME/.local/bin (PATH updated for this job)"
  fi
}

check_prerequisites() {
  local missing=()
  local cmd
  for cmd in \
    git curl python3 make gcc g++ flex bison gperf bc zip unzip \
    perl rsync file cpio lz4 patch diff tar gzip rm cp mv mkdir \
    sha256sum nproc head stat od awk sed find xargs; do
    if ! command -v "$cmd" >/dev/null 2>&1; then
      missing+=("$cmd")
    fi
  done
  if [ "${#missing[@]}" -gt 0 ]; then
    fail "Missing required commands: ${missing[*]}. Self-managed/self-hosted runners must provision them (and the AOSP build dependencies) in advance."
  fi
  echo "All required host commands are available."
}

check_disk_capacity() {
  echo "== Check free disk capacity =="
  local min_kib=$((45 * 1024 * 1024))
  local avail_kib
  avail_kib=$(df -Pk . | awk 'NR==2 {print $4}')
  if ! [[ "$avail_kib" =~ ^[0-9]+$ ]]; then
    fail "Could not determine free disk space for the workspace"
  fi
  echo "Available space in workspace filesystem: $((avail_kib / 1024 / 1024)) GiB"
  df -h .
  if [ "$avail_kib" -lt "$min_kib" ]; then
    fail "OrangeFox fox_12.1 sync needs at least 45 GiB free (300 GB recommended for a full build environment); only $((avail_kib / 1024 / 1024)) GiB available. Use a GitLab runner with sufficient disk (larger/self-managed runner); this fail-closed capacity check is intentional."
  fi
}

install_repo_tool() {
  echo "== Install repo tool =="
  mkdir -p "$HOME/bin"
  curl --fail --silent --show-error --location --proto '=https' --tlsv1.2 \
    --retry 3 --retry-delay 5 \
    https://storage.googleapis.com/git-repo-downloads/repo \
    --output "$HOME/bin/repo"
  test -s "$HOME/bin/repo"
  chmod +x "$HOME/bin/repo"
  echo "repo launcher downloaded to $HOME/bin/repo"
}

sync_orangefox() {
  echo "== Sync OrangeFox sources (fox_12.1) =="
  export GIT_TERMINAL_PROMPT=0
  rm -rf -- "$WORK_ROOT/OrangeFox_sync" "$WORK_ROOT/workspace"
  if ! git config --global --get user.name >/dev/null 2>&1; then
    git config --global user.name "gitlab-ci"
  fi
  if ! git config --global --get user.email >/dev/null 2>&1; then
    git config --global user.email "gitlab-ci@users.noreply.gitlab.com"
  fi
  git clone --depth 1 https://gitlab.com/OrangeFox/sync.git "$WORK_ROOT/OrangeFox_sync"
  (
    cd "$WORK_ROOT/OrangeFox_sync"
    bash ./orangefox_sync.sh --branch 12.1 --path "$WORK_ROOT/workspace"
  )
  local required
  for required in \
    "$WORK_ROOT/workspace/build/envsetup.sh" \
    "$WORK_ROOT/workspace/bootable/recovery/minuitwrp/graphics_drm.cpp" \
    "$WORK_ROOT/workspace/vendor/recovery/OrangeFox_A12.sh" \
    "$WORK_ROOT/workspace/vendor/twrp"; do
    if [ ! -e "$required" ]; then
      fail "OrangeFox sync did not produce expected path: $required"
    fi
  done
  if [ ! -x "$WORK_ROOT/workspace/vendor/recovery/tools/magiskboot" ]; then
    fail "OrangeFox sync did not produce executable vendor/recovery/tools/magiskboot"
  fi
  echo "OrangeFox fox_12.1 sync completed."
}

place_device_tree() {
  echo "== Copy device tree into OrangeFox workspace =="
  rm -rf -- "$DEVICE_DEST"
  mkdir -p -- "$DEVICE_DEST"
  if git -c safe.directory="$REPO_ROOT" -C "$REPO_ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    git -c safe.directory="$REPO_ROOT" -C "$REPO_ROOT" archive --format=tar HEAD | tar -x -C "$DEVICE_DEST"
  else
    tar -C "$REPO_ROOT" \
      --exclude=./.git \
      --exclude=./.gitlab-build \
      --exclude=./artifacts \
      --exclude=./workspace \
      --exclude=./OrangeFox_sync \
      --exclude=./reference_vendor_boot \
      --exclude=__pycache__ \
      --exclude='*.pyc' \
      -cf - . | tar -x -C "$DEVICE_DEST"
  fi
  local required
  for required in BoardConfig.mk AndroidProducts.mk twrp_RMX3834.mk vendorsetup.sh; do
    if [ ! -f "$DEVICE_DEST/$required" ]; then
      fail "Missing device tree file after copy: device/realme/RMX3834/$required"
    fi
  done
  echo "Device tree copied to workspace/device/realme/RMX3834"
}

download_reference_vendor_boot() {
  HAS_REFERENCE="false"
  REFERENCE_PATH=""
  if [ -z "$REFERENCE_VENDOR_BOOT_URL" ]; then
    echo "No reference vendor_boot requested."
    return 0
  fi
  echo "== Download reference vendor_boot URL =="
  local refdir="$WORK_ROOT/reference_vendor_boot"
  local part="$refdir/vendor_boot.img.part"
  local final="$refdir/vendor_boot.img"
  mkdir -p "$refdir"
  rm -f -- "$part" "$final"
  if ! curl --fail --location --silent --show-error \
    --proto '=https' --proto-redir '=https' --tlsv1.2 --globoff \
    --retry 3 --retry-delay 5 --connect-timeout 30 --max-time 1800 \
    --max-filesize 268435456 \
    --output "$part" \
    "$REFERENCE_VENDOR_BOOT_URL"; then
    rm -f -- "$part"
    fail "Failed to download REFERENCE_VENDOR_BOOT_URL (URL is not echoed because signed URLs may contain credentials)"
  fi
  mv -f -- "$part" "$final"
  ls -lh "$final"

  if [ ! -f "$final" ] || [ ! -s "$final" ]; then
    fail "Reference vendor_boot is not a non-empty regular file"
  fi
  local size
  size=$(stat -c '%s' -- "$final")
  if [ "$size" -lt 4096 ] || [ "$size" -gt 268435456 ]; then
    fail "Reference vendor_boot size ($size bytes) is outside the expected 4 KiB..256 MiB range"
  fi
  local magic header_version
  magic=$(head -c 8 -- "$final")
  if [ "$magic" != "VNDRBOOT" ]; then
    fail "Reference file does not start with the VNDRBOOT magic"
  fi
  header_version=$(od -An -tu4 -j 8 -N 4 -- "$final" | tr -d '[:space:]')
  if [ "$header_version" != "4" ]; then
    fail "Reference vendor_boot header version is '${header_version:-unknown}', expected 4 (RMX3834 stock vendor_boot is header v4)"
  fi
  echo "Reference vendor_boot image: $final"
  echo "size=${size} header_version=${header_version}"
  sha256sum "$final"
  REFERENCE_PATH="$final"
  HAS_REFERENCE="true"
}

patch_graphics_drm() {
  echo "== Apply audited RMX3834 run-8/run-11 graphics_drm.cpp patch =="
  local upstream="$WORK_ROOT/workspace/bootable/recovery/minuitwrp/graphics_drm.cpp"
  if [ ! -s "$upstream" ]; then
    fail "Synced OrangeFox tree is missing minuitwrp/graphics_drm.cpp"
  fi
  local patch_tool="$REPO_ROOT/tools/patch_graphics_drm.py"
  if [ ! -f "$patch_tool" ]; then
    patch_tool="$DEVICE_DEST/tools/patch_graphics_drm.py"
  fi
  if [ ! -f "$patch_tool" ]; then
    fail "tools/patch_graphics_drm.py not found in the checked-out device tree"
  fi
  mkdir -p "$ARTIFACTS_DIR"
  local before after marker
  before=$(sha256sum "$upstream" | awk '{print $1}')
  echo "graphics_drm.cpp SHA-256 before patch: $before"
  python3 "$patch_tool" "$upstream"
  after=$(sha256sum "$upstream" | awk '{print $1}')
  echo "graphics_drm.cpp SHA-256 after patch:  $after"
  for marker in \
    'plane_prop_takes' \
    'DRM_MODE_PROP_IMMUTABLE' \
    'has_mode_properties' \
    'number_of_lms = 1' \
    'if (current_blank_state)'; do
    if ! grep -qF "$marker" "$upstream"; then
      fail "Patched graphics_drm.cpp missing expected marker: $marker"
    fi
  done
  if python3 - "$upstream" <<'PY'
import re
import sys

text = open(sys.argv[1], encoding="utf-8").read()
for match in re.finditer(
    r'atomic_add_prop_to_plane\s*\([^;]*?"zpos"\s*,\s*zpos\s*\)',
    text,
    re.S,
):
    prefix = text[max(0, match.start() - 400):match.start()]
    if "plane_prop_takes" not in prefix:
        sys.exit(0)
sys.exit(1)
PY
  then
    fail "Patched graphics_drm.cpp still contains the old unconditional zpos add pattern"
  fi
  {
    echo "graphics_drm.cpp patched with tools/patch_graphics_drm.py"
    echo "upstream: $upstream"
    echo "patch_tool: $patch_tool"
    echo "sha256_before: $before"
    echo "sha256_after: $after"
    echo "markers:"
    grep -nE 'plane_prop_takes|DRM_MODE_PROP_IMMUTABLE|has_mode_properties|number_of_lms = 1|if \(current_blank_state\)' "$upstream" | sed 's/^/  /'
    echo "run11_drm_blank_state_guard: if (current_blank_state) return;"
    echo "legacy issue_atomic/graphics_drm.cpp applied: no"
  } > "$ARTIFACTS_DIR/GRAPHICS_DRM_PATCHED.txt"
  local legacy="$DEVICE_DEST/issue_atomic/graphics_drm.cpp"
  if [ -f "$legacy" ]; then
    echo "WARNING: issue_atomic/graphics_drm.cpp exists in the device tree but is NOT copied or applied; the audited run-8/run-11 patch edits upstream minuitwrp/graphics_drm.cpp instead." >&2
  fi
}

patch_fox_theme() {
  echo "== Apply RMX3834 run-17 fox_12.1 720x1600 theme patch =="
  local theme_root="$WORK_ROOT/workspace/bootable/recovery"
  local vars="$theme_root/gui/theme/portrait_hdpi/resources/vars.xml"
  local settings="$theme_root/gui/theme/portrait_hdpi/pages/settings.xml"
  local customization="$theme_root/gui/theme/portrait_hdpi/pages/customization.xml"
  local install="$theme_root/gui/theme/portrait_hdpi/pages/install.xml"
  local splash="$theme_root/gui/theme/portrait_hdpi/splash.xml"
  local pages_cpp="$theme_root/gui/pages.cpp"
  local rel
  for rel in \
    gui/theme/portrait_hdpi/resources/vars.xml \
    gui/theme/portrait_hdpi/pages/settings.xml \
    gui/theme/portrait_hdpi/pages/customization.xml \
    gui/theme/portrait_hdpi/pages/install.xml \
    gui/theme/portrait_hdpi/splash.xml \
    gui/pages.cpp; do
    if [ ! -s "$theme_root/$rel" ]; then
      fail "Synced OrangeFox tree is missing $rel"
    fi
  done
  local patch_tool="$REPO_ROOT/tools/patch_fox_theme.py"
  if [ ! -f "$patch_tool" ]; then
    patch_tool="$DEVICE_DEST/tools/patch_fox_theme.py"
  fi
  if [ ! -f "$patch_tool" ]; then
    fail "tools/patch_fox_theme.py not found in the checked-out device tree"
  fi
  mkdir -p "$ARTIFACTS_DIR"
  local log="$ARTIFACTS_DIR/FOX_THEME_PATCHED.txt"
  local before after
  before=$(sha256sum "$vars" "$settings" "$customization" "$install" "$splash" "$pages_cpp" | awk '{print $1}' | paste -sd, -)
  {
    echo "fox_12.1 720x1600 theme patched with tools/patch_fox_theme.py"
    echo "theme_root: $theme_root"
    echo "patch_tool: $patch_tool"
    echo "sha256_before: $before"
  } > "$log"
  if ! python3 "$patch_tool" "$theme_root" >> "$log" 2>&1; then
    cat "$log" >&2
    fail "tools/patch_fox_theme.py failed"
  fi
  if ! python3 "$patch_tool" --check "$theme_root" >> "$log" 2>&1; then
    cat "$log" >&2
    fail "tools/patch_fox_theme.py --check failed after patch"
  fi
  after=$(sha256sum "$vars" "$settings" "$customization" "$install" "$splash" "$pages_cpp" | awk '{print $1}' | paste -sd, -)
  echo "sha256_after: $after" >> "$log"
  for marker in \
    '<variable name="ws_cards_y5" value="%cutout_w%+1380"/>' \
    '<variable name="card4_btn_y" value="1432+%cutout_w%"/>'; do
    if ! grep -qF "$marker" "$vars"; then
      fail "Patched vars.xml missing expected run-17 marker: $marker"
    fi
  done
  if ! grep -qF '<placement x="0" y="%row1_2_y%" w="%screen_w%" h="540"/>' "$settings" \
    || ! grep -qF '<placement x="%gl_text_x%" y="916"/>' "$settings"; then
    fail "Patched settings.xml missing expected run-17 timezone markers"
  fi
  local caption
  for caption in 286 560 816; do
    if ! grep -qF "<placement x=\"%col1_x%\" y=\"${caption}\" />" "$customization"; then
      fail "Patched customization.xml missing expected run-17 workshop caption y=${caption}"
    fi
  done
  if ! grep -qF '<placement x="0" y="%row2_2a_y%" w="%screen_w%" h="360"/>' "$install"; then
    fail "Patched install.xml missing expected run-17 flash-image list height"
  fi
  if ! grep -qF '<resolution width="1080" height="1920"/>' "$splash"; then
    fail "Patched splash.xml missing height=\"1920\" resolution"
  fi
  if grep -qF 'h="1920"' "$splash" || grep -qF 'resizing' "$splash"; then
    fail "Patched splash.xml still has h= typo or unexpected resizing"
  fi
  if ! grep -qF 'if (height_res_attr) {' "$pages_cpp"; then
    fail "Patched gui/pages.cpp missing run-17 missing-height guard"
  fi
  echo "fox_12.1 720x1600 theme patch applied and verified" >> "$log"
  echo "fox_12.1 720x1600 theme patch applied and verified"
}

prepare_workspace_stubs() {
  echo "== Prepare build tree stubs and locate tools =="
  (
    cd "$WORK_ROOT/workspace"
    test -s build/envsetup.sh
    test -s bootable/recovery/minuitwrp/graphics_drm.cpp
    test -f vendor/recovery/OrangeFox_A12.sh
    mkdir -p vendor/twrp/build
    if [ ! -e vendor/twrp/build/envsetup.sh ]; then
      : > vendor/twrp/build/envsetup.sh
    fi
    vts_mk="frameworks/base/services/core/xsd/vts/Android.mk"
    if [ ! -s "$vts_mk" ]; then
      mkdir -p "$(dirname "$vts_mk")"
      printf '# stub for OrangeFox envsetup check\n' > "$vts_mk"
    fi
  )
  local magiskboot=""
  local candidate
  for candidate in \
    "$WORK_ROOT/workspace/vendor/recovery/tools/magiskboot" \
    "$WORK_ROOT/workspace/vendor/twrp/tools/magiskboot"; do
    if [ -x "$candidate" ]; then
      magiskboot="$candidate"
      break
    fi
  done
  if [ -z "$magiskboot" ]; then
    magiskboot=$(find "$WORK_ROOT/workspace/vendor" -type f -path '*/tools/magiskboot' -perm -u+x -print -quit 2>/dev/null || true)
  fi
  if [ -n "$magiskboot" ]; then
    echo "magiskboot found: $magiskboot"
    sha256sum "$magiskboot"
  elif [ "$HAS_REFERENCE" = "true" ]; then
    fail "magiskboot not found under vendor/recovery/tools or vendor/twrp/tools; cannot repack reference vendor_boot"
  else
    echo "WARNING: magiskboot not found under vendor/recovery/tools or vendor/twrp/tools; reference repack and v4 ZIP installer may be unavailable" >&2
  fi
}

run_build_stage() (
  # AOSP/OrangeFox envsetup and build scripts reference unset variables (for
  # example TOP before envsetup.sh initializes it). The old GitHub Actions
  # build step deliberately used `set -eo pipefail` without nounset for this
  # stage, so disable nounset in this build-stage subshell only; -e and
  # pipefail remain active.
  set +u
  mkdir -p "$ARTIFACTS_DIR"
  cd "$WORK_ROOT/workspace"
  {
    export FOX_BUILD_DEVICE=RMX3834
    export FOX_AB_DEVICE=1
    export FOX_VIRTUAL_AB_DEVICE=1
    export FOX_VANILLA_BUILD=1
    export FOX_VENDOR_BOOT_RECOVERY=1
    export ALLOW_MISSING_DEPENDENCIES=true
    export LC_ALL=C
    export LANG=C

    if [ -n "$OF_DEFAULT_KEYMASTER_VERSION" ]; then
      export OF_DEFAULT_KEYMASTER_VERSION
      echo "-- OF_DEFAULT_KEYMASTER_VERSION=${OF_DEFAULT_KEYMASTER_VERSION}"
    else
      echo "-- OF_DEFAULT_KEYMASTER_VERSION is unset (stock uses KeyMint 2.0; do not force 4.1 blindly)"
    fi
    if [ -n "$REFERENCE_PATH" ]; then
      export FOX_REFERENCE_VENDOR_BOOT_IMAGE="$REFERENCE_PATH"
      echo "-- FOX_REFERENCE_VENDOR_BOOT_IMAGE=${FOX_REFERENCE_VENDOR_BOOT_IMAGE}"
    else
      echo "WARNING: No reference stock vendor_boot supplied; vendor_boot.img keeps the OrangeFox 4-byte empty PLATFORM fragment and is NOT safe to flash whole. Stock PLATFORM-only references are not fixed by the current OrangeFox repack either; see README.md."
    fi

    # AOSP/OrangeFox envsetup can return non-zero from its final addcompletions
    # call after successfully sourcing vendorsetup.sh and defining lunch/mka.
    # Log the rc for diagnostics only, then verify lunch is actually defined.
    set +e
    source build/envsetup.sh
    envsetup_rc=$?
    set -e
    echo "## envsetup rc=${envsetup_rc} (informational; not fatal)"
    if ! type lunch >/dev/null 2>&1; then
      echo "ERROR: build/envsetup.sh did not define the lunch function" >&2
      exit 1
    fi
    lunch twrp_RMX3834-eng
    mka adbd vendorbootimage -j"$(nproc)"
  } 2>&1 | tee "$ARTIFACTS_DIR/build.log"
)

verify_reference_merge_stage() {
  echo "== Verify reference vendor_boot was actually repacked =="
  local outcome="failure"
  if [ "$BUILD_STATUS" -eq 0 ]; then
    outcome="success"
  fi
  python3 "$REPO_ROOT/ci/verify_reference_merge.py" \
    "$OUT_DIR/vendor_boot.img" \
    "$ARTIFACTS_DIR" \
    --build-outcome "$outcome"
}

verify_diag_stage() {
  echo "== Verify run-8 diagnostic payload in vendor_boot.img =="
  local img="$OUT_DIR/vendor_boot.img"
  if [ ! -f "$img" ]; then
    echo "ERROR: Expected built vendor_boot.img for diagnostic payload verification: $img" >&2
    exit 1
  fi
  local verify_tool="$REPO_ROOT/tools/verify_diag_image.py"
  if [ ! -f "$verify_tool" ]; then
    verify_tool="$DEVICE_DEST/tools/verify_diag_image.py"
  fi
  if [ ! -f "$verify_tool" ]; then
    echo "ERROR: tools/verify_diag_image.py not found in the checked-out device tree" >&2
    exit 1
  fi
  python3 "$verify_tool" "$img" \
    --summary "$ARTIFACTS_DIR/DIAG_PAYLOAD_VERIFIED.txt"
}

verify_run14_stage() {
  echo "== Verify run-14 KeyMint patchlevel override properties in prepared prop.default =="
  local prop="$OUT_DIR/recovery/root/prop.default"
  if [ ! -f "$prop" ]; then
    echo "ERROR: Expected prepared recovery prop.default for run-14 verification: $prop" >&2
    return 1
  fi
  local tools_dir="$REPO_ROOT/tools"
  if [ ! -f "$tools_dir/prepare_recovery.py" ]; then
    tools_dir="$DEVICE_DEST/tools"
  fi
  if [ ! -f "$tools_dir/prepare_recovery.py" ]; then
    echo "ERROR: tools/prepare_recovery.py not found for run-14 verification" >&2
    return 1
  fi
  python3 - "$prop" "$tools_dir" <<'PY'
import sys

prop_path, tools_dir = sys.argv[1:3]
sys.path.insert(0, tools_dir)
import prepare_recovery

EXPECTED = {
    "ro.build.version.security_patch": "2026-11-01",
    "ro.vendor.build.security_patch": "2026-07-01",
}


def parse_props(path):
    values = {}
    with open(path, "rb") as handle:
        data = handle.read()
    for raw_line in data.splitlines():
        line = raw_line.strip()
        if (
            not line
            or line.startswith(b"#")
            or line.startswith(b"import ")
            or b"=" not in line
        ):
            continue
        key, value = line.split(b"=", 1)
        key_text = key.strip().decode("utf-8", "replace")
        if key_text in EXPECTED:
            values.setdefault(key_text, []).append(
                value.strip().decode("utf-8", "replace")
            )
    return values


def parse_overrides():
    overrides = {}
    raw_overrides = getattr(
        prepare_recovery, "KEYMINT_PATCHLEVEL_OVERRIDES", None
    )
    if not isinstance(raw_overrides, dict):
        return None
    for key, value in raw_overrides.items():
        if not isinstance(key, bytes) or not isinstance(value, bytes):
            return None
        overrides[key.decode("utf-8", "replace")] = value.decode(
            "utf-8", "replace"
        )
    return overrides


errors = []
overrides = parse_overrides()
if overrides != EXPECTED:
    errors.append(
        "KEYMINT_PATCHLEVEL_OVERRIDES %r does not match required overrides %r"
        % (overrides, EXPECTED)
    )

generated = parse_props(prop_path)
for key, expected in EXPECTED.items():
    generated_values = generated.get(key, [])
    if not generated_values:
        errors.append("prepared prop.default is missing %s" % key)
    elif any(not value for value in generated_values):
        errors.append("prepared %s has an empty value" % key)
    elif any(value != expected for value in generated_values):
        errors.append(
            "prepared %s values %r do not match required override %r"
            % (key, generated_values, expected)
        )
if errors:
    print(
        "ERROR: run-14 patchlevel verification failed: %s"
        % "; ".join(errors),
        file=sys.stderr,
    )
    sys.exit(1)
print(
    "run-14 patchlevel properties match required overrides: %s"
    % ", ".join("%s=%s" % (key, EXPECTED[key]) for key in EXPECTED)
)
PY
}

verify_run15_stage() {
  echo "== Verify run-15 boot HAL compat libraries and boot-hal-1-2 rc =="
  local rc="$REPO_ROOT/recovery/root/system/etc/init/android.hardware.boot@1.2-service.rc"
  local tools_dir="$REPO_ROOT/tools"
  if [ ! -f "$tools_dir/prepare_recovery.py" ]; then
    tools_dir="$DEVICE_DEST/tools"
  fi
  if [ ! -f "$tools_dir/prepare_recovery.py" ]; then
    echo "ERROR: tools/prepare_recovery.py not found for run-15 verification" >&2
    return 1
  fi
  local compat_dir="$OUT_DIR/recovery/root/system/lib64/boot-compat"
  python3 - "$rc" "$compat_dir" "$tools_dir" <<'PY'
import hashlib
import os
import stat
import sys

rc_path, compat_dir, tools_dir = sys.argv[1:4]
sys.path.insert(0, tools_dir)
import prepare_recovery

EXPECTED_LD_LIBRARY_PATH = "setenv LD_LIBRARY_PATH /system/lib64/boot-compat:/vendor/lib64:/vendor/lib:/system/lib64:/system/lib64/hw:/system/lib:/sbin"
EXPECTED = {
    "libc++.so": (
        "794eb8fafd7be35da3725e9ec0b15189c6f4f2544f5b78afd8a647dde5b69195"
    ),
    "libbase.so": (
        "404b929eb577c19d8b072be4fa1073ad99d7fd2fbf43ea6ef977e694b8c0c584"
    ),
}
errors = []
if getattr(prepare_recovery, "BOOT_COMPAT_REL", None) != "system/lib64/boot-compat":
    errors.append(
        "prepare_recovery.BOOT_COMPAT_REL is %r"
        % (getattr(prepare_recovery, "BOOT_COMPAT_REL", None),)
    )
if tuple(getattr(prepare_recovery, "BOOT_COMPAT_LIBS", ())) != (
    "libc++.so",
    "libbase.so",
):
    errors.append(
        "prepare_recovery.BOOT_COMPAT_LIBS is %r"
        % (getattr(prepare_recovery, "BOOT_COMPAT_LIBS", None),)
    )

try:
    with open(rc_path, "r", encoding="utf-8") as handle:
        rc_lines = handle.read().splitlines()
except OSError as exc:
    errors.append("cannot read overlay rc %s: %s" % (rc_path, exc))
    rc_lines = []
code_lines = [
    line.strip()
    for line in rc_lines
    if line.strip() and not line.lstrip().startswith("#")
]
required_rc_lines = [
    "service boot-hal-1-2 /system/bin/vendor.sprd.hardware.boot@1.2-service",
    "interface android.hardware.boot@1.0::IBootControl default",
    "interface android.hardware.boot@1.1::IBootControl default",
    "interface android.hardware.boot@1.2::IBootControl default",
    "user root",
    "group root",
    "disabled",
    "seclabel u:r:recovery:s0",
]
if rc_lines:
    for line in required_rc_lines:
        if line not in code_lines:
            errors.append("overlay rc missing required line: %s" % line)
    ld_lines = [
        line
        for line in code_lines
        if line.startswith("setenv LD_LIBRARY_PATH")
    ]
    if ld_lines != [EXPECTED_LD_LIBRARY_PATH]:
        errors.append(
            "overlay rc LD_LIBRARY_PATH lines %r, expected only %r"
            % (ld_lines, EXPECTED_LD_LIBRARY_PATH)
        )

for name, expected_sha in EXPECTED.items():
    path = os.path.join(compat_dir, name)
    try:
        st = os.lstat(path)
    except OSError as exc:
        errors.append("missing prepared boot-compat library %s: %s" % (name, exc))
        continue
    if not stat.S_ISREG(st.st_mode):
        errors.append("prepared boot-compat library is not a regular file: %s" % name)
        continue
    if st.st_size <= 0:
        errors.append("prepared boot-compat library is empty: %s" % name)
        continue
    try:
        with open(path, "rb") as handle:
            header = handle.read(4)
            handle.seek(0)
            digest = hashlib.sha256(handle.read()).hexdigest()
    except OSError as exc:
        errors.append("cannot read prepared boot-compat library %s: %s" % (name, exc))
        continue
    if header != b"\x7fELF":
        errors.append("prepared boot-compat library is not ELF: %s" % name)
    if digest != expected_sha:
        errors.append(
            "prepared boot-compat library %s SHA-256 %s != expected stock %s"
            % (name, digest, expected_sha)
        )
if errors:
    print(
        "ERROR: run-15 boot HAL verification failed: %s" % "; ".join(errors),
        file=sys.stderr,
    )
    sys.exit(1)
print(
    "run-15 boot HAL verified: boot-compat libs match stock SHA-256 and "
    "boot-hal-1-2 rc has boot-compat-first LD_LIBRARY_PATH"
)
PY
}

verify_run16_stage() {
  echo "== Verify run-16 stock SPRD boot wrapper, rc, hwservice label and impl =="
  local root_dir="$OUT_DIR/recovery/root"
  local wrapper_path="$root_dir/system/bin/vendor.sprd.hardware.boot@1.2-service"
  local rc_path="$root_dir/system/etc/init/android.hardware.boot@1.2-service.rc"
  local hwsvc_path="$root_dir/vendor/etc/selinux/vendor_hwservice_contexts"
  local impl_path="$root_dir/system/lib64/hw/android.hardware.boot@1.0-impl-1.2.so"
  local aidl_rc="$root_dir/system/etc/init/android.hardware.boot-service.default_recovery.rc"
  local sprd_aidl_rc="$root_dir/system/etc/init/vendor.sprd.hardware.boot-service.default_recovery.rc"
  python3 - "$wrapper_path" "$rc_path" "$hwsvc_path" "$impl_path" "$aidl_rc" "$sprd_aidl_rc" <<'PY'
import hashlib
import os
import stat
import sys

wrapper_path, rc_path, hwsvc_path, impl_path, aidl_rc, sprd_aidl_rc = sys.argv[1:7]
EXPECTED_WRAPPER_SIZE = 26080
EXPECTED_WRAPPER_SHA256 = "691e74eea0e34065e81650b0ca2bf12862a2310b1ba0d0c6daa126b11ec7e368"
EXPECTED_SERVICE = "boot-hal-1-2"
EXPECTED_BINARY = "/system/bin/vendor.sprd.hardware.boot@1.2-service"
EXPECTED_LD_LIBRARY_PATH = "setenv LD_LIBRARY_PATH /system/lib64/boot-compat:/vendor/lib64:/vendor/lib:/system/lib64:/system/lib64/hw:/system/lib:/sbin"
EXPECTED_HWSERVICE_LINE = "vendor.sprd.hardware.boot::IBootControl   u:object_r:hal_bootctl_hwservice:s0"
errors = []


def read_regular(path, label):
    try:
        st = os.lstat(path)
    except OSError as exc:
        errors.append("missing prepared %s: %s" % (label, exc))
        return None, None
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
        errors.append("prepared %s is not a regular non-symlink file" % label)
        return None, st
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        errors.append("cannot read prepared %s: %s" % (label, exc))
        return None, st
    return data, st


wrapper_data, wrapper_st = read_regular(wrapper_path, "stock SPRD boot wrapper")
if wrapper_data is not None:
    mode = wrapper_st.st_mode & 0o777
    if mode != 0o755:
        errors.append("prepared wrapper mode %04o, expected 0755" % mode)
    if len(wrapper_data) != EXPECTED_WRAPPER_SIZE:
        errors.append(
            "prepared wrapper size %d, expected %d"
            % (len(wrapper_data), EXPECTED_WRAPPER_SIZE)
        )
    if wrapper_data[:4] != b"\x7fELF":
        errors.append("prepared wrapper is not ELF")
    digest = hashlib.sha256(wrapper_data).hexdigest()
    if digest != EXPECTED_WRAPPER_SHA256:
        errors.append(
            "prepared wrapper SHA-256 %s != expected %s"
            % (digest, EXPECTED_WRAPPER_SHA256)
        )

try:
    with open(rc_path, "r", encoding="utf-8") as handle:
        rc_raw = handle.read().splitlines()
except OSError as exc:
    errors.append("cannot read prepared boot-hal-1-2 rc: %s" % exc)
    rc_raw = []
if rc_raw:
    code_lines = [
        line.strip()
        for line in rc_raw
        if line.strip() and not line.lstrip().startswith("#")
    ]
    expected_service_line = "service " + EXPECTED_SERVICE + " " + EXPECTED_BINARY
    expected_interfaces = [
        "interface android.hardware.boot@1.0::IBootControl default",
        "interface android.hardware.boot@1.1::IBootControl default",
        "interface android.hardware.boot@1.2::IBootControl default",
    ]
    expected_lines = [
        expected_service_line,
        expected_interfaces[0],
        expected_interfaces[1],
        expected_interfaces[2],
        "user root",
        "group root",
        "disabled",
        "seclabel u:r:recovery:s0",
    ]
    for line in expected_lines:
        if line not in code_lines:
            errors.append("prepared rc missing required line: %s" % line)
    service_lines = [line for line in code_lines if line.startswith("service ")]
    if service_lines != [expected_service_line]:
        errors.append("prepared rc service lines %r" % (service_lines,))
    interface_lines = [
        line for line in code_lines if line.startswith("interface ")
    ]
    if interface_lines != expected_interfaces:
        errors.append("prepared rc interfaces %r" % (interface_lines,))
    ld_lines = [
        line
        for line in code_lines
        if line.startswith("setenv LD_LIBRARY_PATH")
    ]
    if ld_lines != [EXPECTED_LD_LIBRARY_PATH]:
        errors.append(
            "prepared rc LD_LIBRARY_PATH lines %r, expected only %r"
            % (ld_lines, EXPECTED_LD_LIBRARY_PATH)
        )

try:
    hwsvc_st = os.lstat(hwsvc_path)
except OSError as exc:
    errors.append("missing prepared hwservice contexts file: %s" % exc)
else:
    if not stat.S_ISREG(hwsvc_st.st_mode) or stat.S_ISLNK(hwsvc_st.st_mode):
        errors.append(
            "prepared hwservice contexts file is not a regular non-symlink file"
        )
    else:
        try:
            with open(hwsvc_path, "rb") as handle:
                hwsvc_data = handle.read()
        except OSError as exc:
            errors.append("cannot read prepared hwservice contexts file: %s" % exc)
        else:
            if b"\x00" in hwsvc_data:
                errors.append("prepared hwservice contexts file contains NUL bytes")
            else:
                try:
                    hwsvc_text = hwsvc_data.decode("utf-8")
                except UnicodeDecodeError:
                    errors.append("prepared hwservice contexts file is not UTF-8")
                else:
                    active = [
                        line.strip()
                        for line in hwsvc_text.splitlines()
                        if line.strip() and not line.lstrip().startswith("#")
                    ]
                    if active != [EXPECTED_HWSERVICE_LINE]:
                        errors.append(
                            "prepared hwservice contexts active mappings %r, expected only %r"
                            % (active, EXPECTED_HWSERVICE_LINE)
                        )

impl_data, impl_st = read_regular(
    impl_path, "stock boot HAL impl android.hardware.boot@1.0-impl-1.2.so"
)
if impl_data is not None:
    if len(impl_data) == 0:
        errors.append("prepared boot HAL impl is empty")
    if impl_data[:4] != b"\x7fELF":
        errors.append("prepared boot HAL impl is not ELF")


def service_disabled(path, service_name):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError as exc:
        errors.append("cannot read AIDL boot rc for %s: %s" % (service_name, exc))
        return
    in_service = False
    seen = False
    disabled = False
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if not raw[:1].isspace():
            if in_service:
                in_service = False
            parts = stripped.split()
            if (
                len(parts) >= 2
                and parts[0] == "service"
                and parts[1] == service_name
            ):
                in_service = True
                seen = True
            continue
        if in_service and stripped == "disabled":
            disabled = True
    if not seen:
        errors.append("missing AIDL boot service %s" % service_name)
    elif not disabled:
        errors.append("AIDL boot service %s is not disabled" % service_name)


service_disabled(aidl_rc, "vendor.boot-default")
service_disabled(sprd_aidl_rc, "vendor.sprd.boot-aidl-V1-recovery")

if errors:
    print(
        "ERROR: run-16 boot HAL provider verification failed: %s"
        % "; ".join(errors),
        file=sys.stderr,
    )
    sys.exit(1)
print(
    "run-16 boot HAL verified: stock SPRD wrapper ELF/size/SHA-256, rc, "
    "hwservice label and boot impl match"
)
PY
}

verify_run17_stage() {
  echo "== Verify run-17 FBE keyring, fastboot UDC retry helper and theme payload =="
  local root_dir="$OUT_DIR/recovery/root"
  local workspace_recovery="$WORK_ROOT/workspace/bootable/recovery"
  local theme_tool="$REPO_ROOT/tools/patch_fox_theme.py"
  if [ ! -f "$theme_tool" ]; then
    theme_tool="$DEVICE_DEST/tools/patch_fox_theme.py"
  fi
  if [ ! -f "$theme_tool" ]; then
    echo "ERROR: tools/patch_fox_theme.py not found for run-17 verification" >&2
    return 1
  fi
  if [ ! -f "$ARTIFACTS_DIR/FOX_THEME_PATCHED.txt" ]; then
    echo "ERROR: missing run-17 theme patch log FOX_THEME_PATCHED.txt" >&2
    return 1
  fi
  if ! python3 "$theme_tool" --check "$workspace_recovery"; then
    echo "ERROR: patched workspace theme tree failed patch_fox_theme.py --check" >&2
    return 1
  fi
  python3 - "$root_dir" "$workspace_recovery" <<'PY'
import os
import stat
import sys
import xml.etree.ElementTree as ET

root_dir, workspace_recovery = sys.argv[1:3]
errors = []


def read_text(path, label):
    try:
        st = os.lstat(path)
    except OSError as exc:
        errors.append("missing prepared %s: %s" % (label, exc))
        return None, None
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
        errors.append("prepared %s is not a regular non-symlink file" % label)
        return None, st
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        errors.append("cannot read prepared %s: %s" % (label, exc))
        return None, st
    if b"\x00" in data:
        errors.append("prepared %s contains NUL bytes" % label)
        return None, st
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        errors.append("prepared %s is not UTF-8" % label)
        return None, st
    return text, st


def parse_rc_sections(text):
    sections = []
    current = None
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if not raw[:1].isspace():
            current = {
                "header": raw.strip(),
                "commands": [],
            }
            sections.append(current)
        elif current is not None:
            current["commands"].append(raw.strip())
    return sections


# 1) FBE keyring fix: exactly one install_keyring, first command under on init.
common_text, _ = read_text(
    os.path.join(root_dir, "init.recovery.common.rc"),
    "init.recovery.common.rc",
)
if common_text is not None:
    sections = parse_rc_sections(common_text)
    install_hits = []
    for section in sections:
        for command in section["commands"]:
            normalized = " ".join(command.split())
            if (
                normalized == "install_keyring"
                or normalized.startswith("install_keyring ")
            ):
                install_hits.append((section["header"], normalized))
    if len(install_hits) != 1:
        errors.append(
            "prepared init.recovery.common.rc must contain exactly one active "
            "install_keyring command (found %d: %r)"
            % (len(install_hits), install_hits)
        )
    elif install_hits[0] != ("on init", "install_keyring"):
        errors.append(
            "prepared init.recovery.common.rc install_keyring must be a bare "
            "command under on init (found %r)" % (install_hits[0],)
        )
    on_init = [s for s in sections if s["header"] == "on init"]
    if len(on_init) != 1:
        errors.append(
            "prepared init.recovery.common.rc must have exactly one on init "
            "section (found %d)" % len(on_init)
        )
    else:
        commands = [
            " ".join(command.split()) for command in on_init[0]["commands"]
        ]
        if not commands or commands[0] != "install_keyring":
            errors.append(
                "prepared init.recovery.common.rc must have install_keyring "
                "as the first command under on init"
            )

# 2) Fastboot-only bounded configfs UDC bind retry helper + rc service/trigger.
helper_rel = "system/bin/rmx3834-usb-fastboot-bind.sh"
helper_text, helper_st = read_text(
    os.path.join(root_dir, helper_rel), helper_rel
)
if helper_st is not None:
    mode = helper_st.st_mode & 0o777
    if mode != 0o755:
        errors.append("prepared fastboot helper mode %04o, expected 0755" % mode)
    if helper_st.st_size == 0:
        errors.append("prepared fastboot helper is empty")
if helper_text is not None:
    if not helper_text.startswith("#!/system/bin/sh\n"):
        errors.append("prepared fastboot helper lacks #!/system/bin/sh shebang")
    if "\r\n" in helper_text:
        errors.append("prepared fastboot helper has CRLF line endings")
    if not helper_text.endswith("\n"):
        errors.append("prepared fastboot helper is not newline-terminated")
    active_lines = [
        line for line in helper_text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    active = "\n".join(active_lines)
    for marker in (
        "getprop sys.usb.controller",
        "sys.usb.state",
        "sys.usb.config",
        "sys.usb.configfs",
        "sys.usb.ffs.ready",
        "UDC_PATH=${RMX3834_USB_UDC_PATH:-/config/usb_gadget/g1/UDC}",
        "UDC_CLASS_DIR=${RMX3834_USB_UDC_CLASS_DIR:-/sys/class/udc}",
        'log -t "$TAG"',
        "MAX_ATTEMPTS=50",
        "INTERVAL=0.2",
    ):
        if marker not in active:
            errors.append("prepared fastboot helper missing marker: %s" % marker)
    if active.count('> "$UDC_PATH"') != 1:
        errors.append("prepared fastboot helper must have exactly one UDC write")
    for forbidden in (
        "idProduct",
        "idVendor",
        "symlink",
        "/f1",
        "configs/b.1",
        "musb-hdrc",
    ):
        if forbidden in active:
            errors.append(
                "prepared fastboot helper must not touch or hardcode %s"
                % forbidden
            )

usb_rc_text, _ = read_text(
    os.path.join(root_dir, "init.recovery.usb.rc"),
    "init.recovery.usb.rc",
)
if usb_rc_text is not None:
    sections = parse_rc_sections(usb_rc_text)
    svc_header = (
        "service rmx3834-usb-fastboot-bind /system/bin/sh "
        "/system/bin/rmx3834-usb-fastboot-bind.sh"
    )
    svc_blocks = [
        s for s in sections
        if s["header"].startswith("service rmx3834-usb-fastboot-bind ")
    ]
    if len(svc_blocks) != 1:
        errors.append(
            "prepared init.recovery.usb.rc must define exactly one helper "
            "service (found %d)" % len(svc_blocks)
        )
    else:
        block = svc_blocks[0]
        if block["header"] != svc_header:
            errors.append(
                "prepared helper service header %r != expected %r"
                % (block["header"], svc_header)
            )
        expected_options = [
            "user root",
            "group root system",
            "disabled",
            "oneshot",
            "seclabel u:r:recovery:s0",
        ]
        if block["commands"] != expected_options:
            errors.append(
                "prepared helper service options %r != expected %r"
                % (block["commands"], expected_options)
            )
    trigger = (
        "on property:sys.usb.state=fastboot && "
        "property:sys.usb.config=fastboot && "
        "property:sys.usb.ffs.ready=1 && property:sys.usb.configfs=1"
    )
    triggers = [s for s in sections if s["header"] == trigger]
    if len(triggers) != 1:
        errors.append(
            "prepared init.recovery.usb.rc must have exactly one fastboot "
            "helper trigger (found %d)" % len(triggers)
        )
    elif triggers[0]["commands"] != ["start rmx3834-usb-fastboot-bind"]:
        errors.append(
            "prepared helper trigger actions %r != expected single start"
            % (triggers[0]["commands"],)
        )
    active_lines = [
        line.strip()
        for line in usb_rc_text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if any("/sys/class/android_usb" in line for line in active_lines):
        errors.append(
            "prepared init.recovery.usb.rc references legacy android_usb"
        )
    if sum(
        1 for line in active_lines
        if line.startswith("write /config/usb_gadget/g1/idProduct ")
    ) != 2:
        errors.append(
            "prepared init.recovery.usb.rc must keep exactly two upstream "
            "combined-ADB idProduct bind actions"
        )
    if sum(
        1 for line in active_lines
        if line.startswith("write /config/usb_gadget/g1/UDC ")
    ) != 2:
        errors.append(
            "prepared init.recovery.usb.rc must keep exactly two upstream "
            "combined-ADB UDC writes"
        )

# 3) Patched OrangeFox theme payload in prepared twres and workspace pages.cpp.
twres_dir = os.path.join(root_dir, "twres")
theme_relpaths = (
    "resources/vars.xml",
    "pages/settings.xml",
    "pages/customization.xml",
    "pages/install.xml",
    "splash.xml",
)
theme_texts = {}
for rel in theme_relpaths:
    text, _ = read_text(os.path.join(twres_dir, rel), "twres/" + rel)
    theme_texts[rel] = text
    if text is not None:
        try:
            ET.fromstring(text)
        except ET.ParseError as exc:
            errors.append("prepared twres/%s is not well formed XML: %s" % (rel, exc))

expected_markers = {
    "resources/vars.xml": (
        '<variable name="ws_cards_y1" value="%cutout_w%+430"/>',
        '<variable name="ws_cards_y2" value="%cutout_w%+690"/>',
        '<variable name="ws_cards_y3" value="%cutout_w%+940"/>',
        '<variable name="ws_cards_y4" value="%cutout_w%+1160"/>',
        '<variable name="ws_cards_y5" value="%cutout_w%+1380"/>',
        '<variable name="card1_y" value="516+%cutout_w%"/>',
        '<variable name="card2_y" value="744+%cutout_w%"/>',
        '<variable name="card3_y" value="972+%cutout_w%"/>',
        '<variable name="card4_y" value="1200+%cutout_w%"/>',
        '<variable name="card4_btn_y" value="1432+%cutout_w%"/>',
        '<variable name="cardtxt_1" value="624+%cutout_w%"/>',
        '<variable name="cardtxt_7" value="1308+%cutout_w%"/>',
        '<variable name="card_img4_y" value="1248+%cutout_w%"/>',
    ),
    "pages/settings.xml": (
        '<placement x="0" y="%row1_2_y%" w="%screen_w%" h="540"/>',
        '<placement x="%gl_text_x%" y="916"/>',
        '<placement x="0" y="966" w="%screen_w%" h="%lb_group_l2%"/>',
        '<placement x="%gl_text_x%" y="1246"/>',
        '<placement x="%gl_text_x%" y="1296"/>',
        '<placement x="%gl_text_x%" y="1390"/>',
        '<placement x="%gl_text_x%" y="1440"/>',
    ),
    "pages/customization.xml": (
        '<placement x="%col1_x%" y="286" />',
        '<placement x="%col1_x%" y="560" />',
        '<placement x="%col1_x%" y="816" />',
    ),
    "pages/install.xml": (
        '<placement x="0" y="%row2_2a_y%" w="%screen_w%" h="360"/>',
        '<placement x="%col1_x_caption%" y="950"/>',
        '<placement x="0" y="995" w="%screen_w%" h="%lb_l1%"/>',
    ),
    "splash.xml": (
        '<resolution width="1080" height="1920"/>',
    ),
}
old_markers = {
    "resources/vars.xml": (
        '<variable name="ws_cards_y5" value="%cutout_w%+1720"/>',
        '<variable name="card4_y" value="1440+%cutout_w%"/>',
        '<variable name="card4_btn_y" value="1604+%cutout_w%"/>',
    ),
    "pages/settings.xml": (
        '<placement x="0" y="%row1_2_y%" w="%screen_w%" h="%lb_group_l7%"/>',
        '<placement x="%gl_text_x%" y="%row5_2a_y%"/>',
        '<placement x="%gl_text_x%" y="%row8_2a_y%"/>',
    ),
    "pages/customization.xml": (
        '<placement x="%col1_x%" y="%row1_1_y%" />',
        '<placement x="%col1_x%" y="%row3_1_y%" />',
        '<placement x="%col1_x%" y="%row5_1_y%" />',
    ),
    "pages/install.xml": (
        '<placement x="0" y="%row2_2a_y%" w="%screen_w%" h="%options_list_num_2%"/>',
        '<placement x="%col1_x_caption%" y="%row7_3_y%"/>',
        '<placement x="0" y="%row8_1_y%" w="%screen_w%" h="%lb_l1%"/>',
    ),
}
for rel, markers in expected_markers.items():
    text = theme_texts.get(rel)
    if text is None:
        continue
    for marker in markers:
        if marker not in text:
            errors.append("prepared twres/%s missing marker: %s" % (rel, marker))
for rel, markers in old_markers.items():
    text = theme_texts.get(rel)
    if text is None:
        continue
    for marker in markers:
        if marker in text:
            errors.append("prepared twres/%s still has old marker: %s" % (rel, marker))
splash_text = theme_texts.get("splash.xml")
if splash_text:
    if 'h="1920"' in splash_text:
        errors.append('prepared twres/splash.xml still has malformed h="1920"')
    if "resizing" in splash_text:
        errors.append("prepared twres/splash.xml unexpectedly has resizing")

pages_text, _ = read_text(
    os.path.join(workspace_recovery, "gui", "pages.cpp"),
    "workspace gui/pages.cpp",
)
if pages_text is not None:
    if pages_text.count("if (height_res_attr) {") != 1:
        errors.append(
            "patched workspace gui/pages.cpp must contain exactly one "
            "if (height_res_attr) missing-height guard"
        )

if errors:
    print(
        "ERROR: run-17 recovery fixes verification failed: %s"
        % "; ".join(errors),
        file=sys.stderr,
    )
    sys.exit(1)
print(
    "run-17 recovery fixes verified: install_keyring under on init, "
    "executable fastboot UDC retry helper with disabled oneshot service and "
    "trigger, patched 720x1600 theme payload and pages.cpp guard"
)
PY
}

inspect_outputs_stage() {
  echo "== Inspect build outputs (unpack_bootimg / avbtool) =="
  shopt -s nullglob
  local images=(
    "$OUT_DIR/vendor_boot.img"
    "$OUT_DIR"/OrangeFox*.img
  )
  local found=0
  local img
  for img in "${images[@]}"; do
    if [ ! -f "$img" ]; then
      continue
    fi
    found=1
    echo "== $(basename "$img") =="
    ls -l "$img"
    sha256sum "$img"
    if command -v unpack_bootimg >/dev/null 2>&1; then
      unpack_bootimg --boot_img "$img" --format info || true
    elif [ -f "$WORK_ROOT/workspace/system/tools/mkbootimg/unpack_bootimg.py" ]; then
      python3 "$WORK_ROOT/workspace/system/tools/mkbootimg/unpack_bootimg.py" \
        --boot_img "$img" --format info || true
    else
      echo "WARNING: unpack_bootimg is not available; skipping tool header inspection for $(basename "$img")" >&2
    fi
    if command -v avbtool >/dev/null 2>&1; then
      avbtool info_image --image "$img" 2>&1 \
        || echo "note: avbtool found no readable AVB footer in $(basename "$img")"
    elif [ -f "$WORK_ROOT/workspace/external/avb/avbtool" ]; then
      python3 "$WORK_ROOT/workspace/external/avb/avbtool" info_image --image "$img" 2>&1 \
        || echo "note: avbtool found no readable AVB footer in $(basename "$img")"
    else
      echo "WARNING: avbtool is not available; skipping AVB footer inspection for $(basename "$img")" >&2
    fi
  done
  if [ "$found" -eq 0 ]; then
    echo "WARNING: No vendor_boot.img or OrangeFox*.img found to inspect" >&2
  fi
  local zip
  for zip in "$OUT_DIR"/OrangeFox*.zip; do
    if [ ! -f "$zip" ]; then
      continue
    fi
    echo "== $(basename "$zip") =="
    ls -lh "$zip"
    if command -v unzip >/dev/null 2>&1; then
      unzip -l "$zip" 2>/dev/null | head -n 40 || true
    fi
  done
}

summarize_stage() {
  echo "== Summarize vendor_boot image headers and fragments =="
  python3 "$REPO_ROOT/ci/summarize_vendor_boot.py" "$OUT_DIR" "$ARTIFACTS_DIR"
}

collect_stage() {
  echo "== Collect build artifacts =="
  mkdir -p "$ARTIFACTS_DIR"
  shopt -s nullglob
  local f
  for f in \
    "$OUT_DIR/vendor_boot.img" \
    "$OUT_DIR"/OrangeFox*.img \
    "$OUT_DIR"/OrangeFox*.zip \
    "$OUT_DIR"/OrangeFox*.md5; do
    if [ -f "$f" ]; then
      cp -f -- "$f" "$ARTIFACTS_DIR/"
      echo "collected: $(basename -- "$f")"
    fi
  done
  local checksums=()
  for f in \
    "$ARTIFACTS_DIR/vendor_boot.img" \
    "$ARTIFACTS_DIR"/OrangeFox*.img \
    "$ARTIFACTS_DIR"/OrangeFox*.zip; do
    if [ -f "$f" ]; then
      checksums+=("$(basename -- "$f")")
    fi
  done
  if [ "${#checksums[@]}" -gt 0 ]; then
    (cd "$ARTIFACTS_DIR" && sha256sum "${checksums[@]}" > SHA256SUMS.txt)
  fi
  cat > "$ARTIFACTS_DIR/DEPLOYMENT-CAUTION.txt" <<'EOF'
OrangeFox RMX3834 build artifacts - read README.md before flashing.

If DO_NOT_FLASH_WHOLE.txt or REFERENCE_MERGE_UNVERIFIED.txt is present,
or REFERENCE_MERGE_VERIFIED.txt is absent, do NOT flash the built
vendor_boot.img (or any OrangeFox*.img containing it) as a whole image.

Built vendor_boot.img is expected to carry a 4-byte empty PLATFORM
vendor ramdisk fragment unless a reference merge was verified. Stock
RMX3834 vendor_boot_a/b carry a single ~36 MB PLATFORM fragment with
the stock vendor/recovery resources. Flashing vendor_boot.img whole
replaces that stock PLATFORM fragment and may break normal boot and
rollback.

OrangeFox FOX_REFERENCE_VENDOR_BOOT_IMAGE repack does not preserve the
stock PLATFORM fragment for a stock PLATFORM-only reference (verified
locally with magiskboot: its expected recovery-fragment filename is
absent, so repacking is silently skipped). If requested, the CI build
fails when PLATFORM is still empty and writes DO_NOT_FLASH_WHOLE.txt.

Do not whole-flash vendor_boot.img without a verified PLATFORM-preserving
deployment method and verified stock vendor_boot_a/b backups. AVB is
test-key or unsigned/hash-only at best; stock private keys are
unavailable. Run-10 hardware testing on RMX3834 confirmed the run-8 DRM
startup fixes but hit the blanked fastboot atomic-commit ret=-22 failure
(the existing fastboot-path log was built Mon Dec 28 10:09:15 2026 and
also showed janky touch/theme/vibrator) and normal-recovery
VINTF/SELinux/init/ueventd failures. Run-11 (commits bd4dbce, 7ea9263,
34c65fd; GitLab pipeline 3258401560, build job 19376042905) built
successfully on saas-linux-xlarge-amd64 and was hardware-tested on
normal recovery: it reached the OrangeFox splash/UI with DRM rendering,
then stalled at decryption. Run-12 (commit 0bb2f2b; GitLab pipeline
3258875360, build job 19378803758) was built and hardware-tested on
normal recovery: VINTF processing, keystore2 and KeyMint 2.0 started and
the OrangeFox UI was reached, but /data decryption failed with KeyMint
ErrorCode(-33) INVALID_KEY_BLOB (stale/empty recovery security_patch
properties versus stock 2026-05-01), and the gatekeeper Trusty TA TIPC
err=110 timeout remains unresolved. Run-13 (commit 123b7b2; GitLab
pipeline 3260181594, build job 19387572599) was built and hardware-tested
on normal recovery (active slot _b): the OrangeFox UI was reached, the
KeyMint patchlevel-format warning disappeared and KeyMint started
(KmVersion 200), but /data metadata decryption still failed with KeyMint
ErrorCode(-33) INVALID_KEY_BLOB. The installed Android 17 keyblob
(/metadata/vold/metadata_encryption/key/keymaster_key_blob) carries tags
OS 202611, vendor 20260701 and boot 20260701, while run-13 props were
OS 202605 and vendor 20260501; active vbmeta_b has
com.android.build.boot.security_patch=2026-07-01, so the boot patchlevel
already matched. Run-14 (commit db3f801; GitLab pipeline 3260481295,
build job 19389705762) overrides ro.build.version.security_patch to
2026-11-01 and ro.vendor.build.security_patch to 2026-07-01 in the
prepared recovery prop.default and was hardware-tested on normal
recovery: the KeyMint keyblob upgrade succeeded with zero
ErrorCode(-33) INVALID_KEY_BLOB errors, but the OrangeFox UI stalled at
the splash because /data metadata decrypt waits in cp_needsCheckpoint()
for HIDL android.hardware.boot@1.0::IBootControl/default. The lazy
service boot-hal-1-2 crash-loops because stock
/system/lib64/hw/android.hardware.boot@1.0-impl-1.2.so needs
__libcpp_verbose_abort, missing from the built libc++. Run-15 keeps the
patchlevel override and adds a per-service boot-compat directory
populated at prepare time from stock system/lib64 libc++.so/libbase.so
plus the boot-hal-1-2 rc with boot-compat-first LD_LIBRARY_PATH; no
global libc++ replacement or sepolicy is added. Run-15 was built and
hardware-tested on normal recovery: the per-service stock
libc++.so/libbase.so loaded, patchlevel props were correct and /metadata
mounted, but /data stayed unmounted and the UI stayed on the splash. The
AOSP 1.2 wrapper rejected the stock SPRD implementation descriptor
(LegacySupport: Implementation of android.hardware.boot@1.0::IBootControl/
default is actually vendor.sprd.hardware.boot@1.2::IBootControl, not a
android.hardware.boot@1.2::IBootControl!) and init reported Service
'boot-hal-1-2' exited with status 1. Run-16 uses the stock SPRD HIDL
wrapper binary, adds /system/lib64/hw to the boot-compat-first
LD_LIBRARY_PATH, and overlays a minimal one-line vendor_hwservice_contexts
label mapping vendor.sprd.hardware.boot::IBootControl to
hal_bootctl_hwservice; the VINTF manifest is unchanged. Run-16 awaits
build and hardware testing. The gatekeeper err=110 remains separate and
unresolved: trustos shows tam_load_request failed to load
com.android.trusty.gatekeeper and handle_conn_req failed (-2) sending
the response, but the run-15 audit corrected the /odm mount claim: /odm
mounts at 19.032 (dm-4) before the first TA request at 23.740 and
/odm/firmware/gatekeeper.elf is present. The cause is the missing
userspace TAM loader (stock vendor.tsupplicant/com.android.trusty.tamanager)
that uploads com.android.trusty.gatekeeper from gatekeeper.elf.
Fastboot-path DRM/touch/torch/vibrator retests remain deferred (the
existing fastboot-path log is from the run-10 build).

Note: minuitwrp/graphics_drm.cpp is patched in CI by
tools/patch_graphics_drm.py with the audited RMX3834 run-8 DRM fix
(sprd-drm has no mode_properties connector property, so number_of_lms
is set to 1 when absent, and immutable zpos properties that reject
updates with -EINVAL are skipped) plus the run-11 update_plane_fb()
blank-state guard (if (current_blank_state) return) for blanked fastboot
redraws. The legacy issue_atomic/graphics_drm.cpp is intentionally not
applied. The device tree also carries the run-11 VINTF, SELinux/init
targeted restorecon and ueventd overlay fixes, the run-12 linker config,
vendor-first keymint/gatekeeper environment/SELinux and disabled boot
AIDL service fixes, run-14's KEYMINT_PATCHLEVEL_OVERRIDES KeyMint
patchlevel alignment in tools/prepare_recovery.py, run-15's per-service
boot-compat libc++/libbase population plus boot-hal-1-2 rc, and run-16's
stock SPRD boot wrapper plus minimal vendor hwservice label.
Diagnostic misc slots
cover 0x20000 (boot), 0x40000/0x60000 (heartbeats), 0x80000 (klog),
0xA0000 (adbd) and 0xC0000/0xE0000 (adbd-late); the payload is
diagnostic-only. Run-11 and run-12 were hardware-tested on normal
recovery (run-11 reached UI/DRM rendering then stalled at decryption;
run-12 reached UI and started KeyMint/keystore2, but /data decryption
failed with KeyMint ErrorCode(-33) INVALID_KEY_BLOB and gatekeeper
err=110 remained unresolved; see caution above). Run-13 was built and
hardware-tested (UI reached, patchlevel-format warning gone, KeyMint
started, /data still failed -33 due to the newer installed keyblob,
gatekeeper err=110 unresolved because the userspace TAM loader
(vendor.tsupplicant/com.android.trusty.tamanager) is missing while /odm
mounts at 19.032 and gatekeeper.elf is present). Run-14 was
built and hardware-tested (KeyMint keyblob upgrade succeeded with zero
-33 errors, but the UI stalled at the splash waiting on
cp_needsCheckpoint()/IBootControl while boot-hal-1-2 crash-looped on
__libcpp_verbose_abort). Run-15 was built and hardware-tested (boot-compat
libs loaded, /metadata mounted, but the AOSP 1.2 wrapper rejected the
stock SPRD descriptor and boot-hal-1-2 exited with status 1 while /data
stayed unmounted); run-16 targets that descriptor mismatch and the
unlabeled hwservice with the stock SPRD wrapper, updated rc and minimal
vendor_hwservice_contexts label pending build and hardware testing.
Run-17 adds three fixes: a single install_keyring under on init in
recovery/root/init.recovery.common.rc so init creates the fscrypt
keyring before vold (run-16 logs showed 'Unable to find device
keyring' and vold wrappedkey fallback), a fastboot-only bounded
configfs UDC bind retry helper recovery/root/system/bin/rmx3834-usb-fastboot-bind.sh
with disabled oneshot service rmx3834-usb-fastboot-bind in
recovery/root/init.recovery.usb.rc (the upstream configfs bind is
one-shot and can fail -19 before the UDC is ready), and
tools/patch_fox_theme.py applied to the synced bootable/recovery tree
to fix over-1600 OrangeFox stock-theme layouts on the 720x1600 panel,
the splash.xml h="1920" typo and a missing-height guard in
gui/pages.cpp. Run-17 awaits build and hardware testing.
EOF
  local reference_requested="not requested"
  if [ "$HAS_REFERENCE" = "true" ]; then
    reference_requested="requested"
  fi
  local reference_result="not applicable"
  if [ "$HAS_REFERENCE" = "true" ]; then
    if [ -f "$ARTIFACTS_DIR/REFERENCE_MERGE_VERIFIED.txt" ]; then
      reference_result="verified"
    elif [ -f "$ARTIFACTS_DIR/REFERENCE_MERGE_UNVERIFIED.txt" ]; then
      reference_result="unverified"
    elif [ -f "$ARTIFACTS_DIR/DO_NOT_FLASH_WHOLE.txt" ]; then
      reference_result="do_not_flash_whole"
    else
      reference_result="no marker written"
    fi
  fi
  local graphics_patch="not applied"
  if [ -f "$ARTIFACTS_DIR/GRAPHICS_DRM_PATCHED.txt" ]; then
    graphics_patch="applied (see GRAPHICS_DRM_PATCHED.txt)"
  fi
  local drm_blank_guard="not recorded"
  if [ -f "$ARTIFACTS_DIR/GRAPHICS_DRM_PATCHED.txt" ]; then
    if grep -qF 'if (current_blank_state)' "$ARTIFACTS_DIR/GRAPHICS_DRM_PATCHED.txt"; then
      drm_blank_guard="applied (see GRAPHICS_DRM_PATCHED.txt)"
    else
      drm_blank_guard="missing marker (see GRAPHICS_DRM_PATCHED.txt)"
    fi
  fi
  local fox_theme_patch="not applied"
  if [ -f "$ARTIFACTS_DIR/FOX_THEME_PATCHED.txt" ]; then
    if grep -qF 'theme patch applied and verified' "$ARTIFACTS_DIR/FOX_THEME_PATCHED.txt"; then
      fox_theme_patch="applied (see FOX_THEME_PATCHED.txt)"
    else
      fox_theme_patch="incomplete (see FOX_THEME_PATCHED.txt)"
    fi
  fi
  local run17_overlay="incomplete (run validate job)"
  local run17_fbe_rc="$REPO_ROOT/recovery/root/init.recovery.common.rc"
  local run17_usb_rc="$REPO_ROOT/recovery/root/init.recovery.usb.rc"
  local run17_helper="$REPO_ROOT/recovery/root/system/bin/rmx3834-usb-fastboot-bind.sh"
  local run17_theme_tool="$REPO_ROOT/tools/patch_fox_theme.py"
  if [ -f "$run17_fbe_rc" ] \
    && [ -x "$run17_helper" ] \
    && [ -f "$run17_usb_rc" ] \
    && [ -f "$run17_theme_tool" ] \
    && grep -Eq '^[[:space:]]*install_keyring[[:space:]]*$' "$run17_fbe_rc" \
    && grep -qF 'service rmx3834-usb-fastboot-bind ' "$run17_usb_rc"; then
    run17_overlay="present (validated by ci/validate_static.py)"
  fi
  local run11_overlay="incomplete (run validate job)"
  local run11_required=(
    "recovery/root/vendor/etc/vintf/manifest.xml"
    "recovery/root/vendor/etc/vintf/manifest/android.hardware.boot@1.1.xml"
    "recovery/root/system/manifest.xml"
    "recovery/root/vendor_file_contexts"
    "recovery/root/vendor_service_contexts"
    "recovery/root/init.recovery.common.rc"
    "recovery/root/vendor/etc/init/trusty-default.rc"
    "recovery/root/system/etc/init/android.hardware.boot-service.default_recovery.rc"
    "recovery/root/system/etc/init/vendor.sprd.hardware.boot-service.default_recovery.rc"
    "recovery/root/vendor/etc/ueventd.rc"
    "recovery/DRM_UI_AUDIT.md"
  )
  local run11_all_present=1
  local run11_file
  for run11_file in "${run11_required[@]}"; do
    if [ ! -f "$REPO_ROOT/$run11_file" ]; then
      run11_all_present=0
      break
    fi
  done
  if [ "$run11_all_present" -eq 1 ]; then
    run11_overlay="present (validated by ci/validate_static.py)"
  fi
  local run12_overlay="incomplete (run validate job)"
  local run12_required=(
    "recovery/root/init.recovery.ldconfig.rc"
    "recovery/root/vendor/etc/init/android.hardware.security.keymint@2.0-unisoc.service.trusty.rc"
    "recovery/root/vendor/etc/init/android.hardware.gatekeeper@1.0-service.trusty.rc"
    "recovery/root/system/etc/init/android.hardware.boot-service.default_recovery.rc"
    "recovery/root/system/etc/init/vendor.sprd.hardware.boot-service.default_recovery.rc"
    "recovery/OVERLAY_AUDIT.md"
  )
  local run12_all_present=1
  local run12_file
  for run12_file in "${run12_required[@]}"; do
    if [ ! -f "$REPO_ROOT/$run12_file" ]; then
      run12_all_present=0
      break
    fi
  done
  if [ "$run12_all_present" -eq 1 ]; then
    local run12_linker_rc="$REPO_ROOT/recovery/root/init.recovery.ldconfig.rc"
    local run12_keymint_rc="$REPO_ROOT/recovery/root/vendor/etc/init/android.hardware.security.keymint@2.0-unisoc.service.trusty.rc"
    local run12_gatekeeper_rc="$REPO_ROOT/recovery/root/vendor/etc/init/android.hardware.gatekeeper@1.0-service.trusty.rc"
    local run12_boot_rc="$REPO_ROOT/recovery/root/system/etc/init/android.hardware.boot-service.default_recovery.rc"
    local run12_sprd_boot_rc="$REPO_ROOT/recovery/root/system/etc/init/vendor.sprd.hardware.boot-service.default_recovery.rc"
    local run12_audit="$REPO_ROOT/recovery/OVERLAY_AUDIT.md"
    if grep -Eq '^[[:space:]]*export[[:space:]]+LD_CONFIG_FILE[[:space:]]+/linkerconfig/ld\.config\.txt[[:space:]]*$' "$run12_linker_rc" \
      && grep -Eq '^[[:space:]]*setenv[[:space:]]+LD_LIBRARY_PATH[[:space:]]+/vendor/lib64:/vendor/lib64/hw:/system/lib64[[:space:]]*$' "$run12_keymint_rc" \
      && grep -Eq '^[[:space:]]*seclabel[[:space:]]+u:r:recovery:s0[[:space:]]*$' "$run12_keymint_rc" \
      && grep -Eq '^[[:space:]]*setenv[[:space:]]+LD_LIBRARY_PATH[[:space:]]+/vendor/lib64:/vendor/lib64/hw:/system/lib64[[:space:]]*$' "$run12_gatekeeper_rc" \
      && grep -Eq '^[[:space:]]*seclabel[[:space:]]+u:r:recovery:s0[[:space:]]*$' "$run12_gatekeeper_rc" \
      && grep -Eq '^[[:space:]]*disabled[[:space:]]*$' "$run12_boot_rc" \
      && grep -Eq '^[[:space:]]*disabled[[:space:]]*$' "$run12_sprd_boot_rc" \
      && grep -Eq '^##[[:space:]]+15\.' "$run12_audit" \
      && grep -qF 'err=110' "$run12_audit"; then
      run12_overlay="present (validated by ci/validate_static.py)"
    fi
  fi
  local run15_overlay="incomplete (run validate job)"
  local run15_rc="$REPO_ROOT/recovery/root/system/etc/init/android.hardware.boot@1.2-service.rc"
  if [ -f "$run15_rc" ] \
    && grep -Eq '^service[[:space:]]+boot-hal-1-2[[:space:]]+/system/bin/vendor\.sprd\.hardware\.boot@1\.2-service[[:space:]]*$' "$run15_rc" \
    && grep -Eq '^[[:space:]]*setenv[[:space:]]+LD_LIBRARY_PATH[[:space:]]+/system/lib64/boot-compat:/vendor/lib64:/vendor/lib:/system/lib64:/system/lib64/hw:/system/lib:/sbin[[:space:]]*$' "$run15_rc" \
    && grep -Eq '^[[:space:]]*seclabel[[:space:]]+u:r:recovery:s0[[:space:]]*$' "$run15_rc"; then
    run15_overlay="present (validated by ci/validate_static.py)"
  fi
  local run16_overlay="incomplete (run validate job)"
  local run16_rc="$REPO_ROOT/recovery/root/system/etc/init/android.hardware.boot@1.2-service.rc"
  local run16_wrapper="$REPO_ROOT/recovery/root/system/bin/vendor.sprd.hardware.boot@1.2-service"
  local run16_hwsvc="$REPO_ROOT/recovery/root/vendor/etc/selinux/vendor_hwservice_contexts"
  if [ -f "$run16_rc" ] \
    && [ -f "$run16_wrapper" ] \
    && [ -f "$run16_hwsvc" ] \
    && grep -qF 'vendor.sprd.hardware.boot::IBootControl' "$run16_hwsvc" \
    && grep -qF 'hal_bootctl_hwservice' "$run16_hwsvc"; then
    run16_overlay="present (validated by ci/validate_static.py)"
  fi
  local artifact_listing
  artifact_listing=$(cd "$ARTIFACTS_DIR" && ls -1 | grep -v '^BUILD_SUMMARY\.txt$' | sed 's/^/  /' || true)
  {
    echo "RMX3834 OrangeFox fox_12.1 build summary"
    echo "artifact_name: OrangeFox-RMX3834-fox_12.1-run-${RUN_NUMBER}-${RUN_ATTEMPT}"
    echo "run_number: ${RUN_NUMBER}"
    echo "run_attempt: ${RUN_ATTEMPT}"
    echo "build_result: ${BUILD_RESULT:-unknown}"
    echo "reference_vendor_boot: ${reference_requested}"
    echo "reference_merge: ${reference_result}"
    echo "diag_payload_verify: ${DIAG_RESULT:-not run}"
    echo "graphics_drm_patch: ${graphics_patch}"
    echo "drm_blank_state_guard: ${drm_blank_guard}"
    echo "fox_theme_patch: ${fox_theme_patch}"
    echo "run11_vintf_selinux_ueventd_overlay: ${run11_overlay}"
    echo "run12_linkerconfig_env_selinux_boot_overlay: ${run12_overlay}"
    echo "run14_patchlevel_prop_override: present (validated by ci/validate_static.py)"
    echo "run14_patchlevel_prop_override_verify: ${RUN14_RESULT}"
    echo "run15_boot_hal_overlay: ${run15_overlay}"
    echo "run15_boot_hal_compat_verify: ${RUN15_RESULT}"
    echo "run16_boot_hal_provider: ${run16_overlay}"
    echo "run16_boot_hal_verify: ${RUN16_RESULT}"
    echo "run17_fbe_fastboot_ui_overlay: ${run17_overlay}"
    echo "run17_verify: ${RUN17_RESULT}"
    echo "gitlab_project: ${CI_PROJECT_PATH:-unknown}"
    echo "gitlab_pipeline_id: ${CI_PIPELINE_ID:-unknown}"
    echo "gitlab_pipeline_iid: ${CI_PIPELINE_IID:-unknown}"
    echo "gitlab_job_id: ${CI_JOB_ID:-unknown}"
    echo "gitlab_runner: ${CI_RUNNER_DESCRIPTION:-unknown}"
    echo "commit_sha: ${CI_COMMIT_SHA:-unknown}"
    echo "commit_ref: ${CI_COMMIT_REF_NAME:-unknown}"
    echo "pipeline_source: ${CI_PIPELINE_SOURCE:-unknown}"
    echo "generated_utc: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "artifacts:"
    if [ -n "$artifact_listing" ]; then
      echo "$artifact_listing"
    else
      echo "  (none besides caution/summary)"
    fi
  } > "$ARTIFACTS_DIR/BUILD_SUMMARY.txt"
  ls -lh "$ARTIFACTS_DIR" || true
}

finalize_artifacts() {
  local inspect_rc=0 summary_rc=0 collect_rc=0
  echo "== Finalize build artifacts =="
  set +e
  ( set -uo pipefail; inspect_outputs_stage )
  inspect_rc=$?
  ( set -euo pipefail; summarize_stage )
  summary_rc=$?
  ( set -euo pipefail; collect_stage )
  collect_rc=$?
  set -e
  if [ "$inspect_rc" -ne 0 ]; then
    echo "WARNING: output inspection step exited ${inspect_rc} (non-fatal)" >&2
  fi
  if [ "$summary_rc" -ne 0 ]; then
    echo "ERROR: header summary step failed (exit ${summary_rc})" >&2
  fi
  if [ "$collect_rc" -ne 0 ]; then
    echo "ERROR: artifact collection step failed (exit ${collect_rc})" >&2
  fi
  SUMMARY_STATUS=$summary_rc
  COLLECT_STATUS=$collect_rc
  if [ "$summary_rc" -ne 0 ] || [ "$collect_rc" -ne 0 ]; then
    return 1
  fi
  return 0
}

on_exit() {
  local rc=$?
  trap - EXIT
  if [ "$FINALIZE_DONE" -eq 1 ]; then
    exit "$rc"
  fi
  set +e
  echo "ERROR: build orchestration exited early (status ${rc}); collecting diagnostic artifacts" >&2
  if [ "$BUILD_STATUS" -eq 0 ]; then
    BUILD_STATUS="$rc"
  fi
  if [ "$BUILD_STATUS" -eq 0 ]; then
    BUILD_STATUS=1
  fi
  if [ -z "${BUILD_RESULT:-}" ] || [ "$BUILD_RESULT" = "not run" ]; then
    BUILD_RESULT="failed during setup (exit ${rc})"
  fi
  if [ "$HAS_REFERENCE" = "true" ] && [ "$REF_VERIFY_DONE" -eq 0 ]; then
    ( set -euo pipefail; verify_reference_merge_stage )
    VERIFY_REF_STATUS=$?
    REF_VERIFY_DONE=1
  fi
  finalize_artifacts
  FINALIZE_STATUS=$?
  echo "Artifacts directory after early failure:" >&2
  ls -lh "$ARTIFACTS_DIR" >&2 2>/dev/null || true
  if [ "$rc" -ne 0 ]; then
    exit "$rc"
  fi
  exit 1
}

main() {
  validate_inputs
  show_env
  reset_work_dirs
  trap on_exit EXIT

  # Fail-fast setup: any failure triggers on_exit, which still collects
  # artifacts and safety markers for diagnosis.
  cleanup_and_install_dependencies
  ensure_python
  check_prerequisites
  check_disk_capacity
  install_repo_tool
  sync_orangefox
  place_device_tree
  download_reference_vendor_boot
  patch_graphics_drm
  patch_fox_theme
  prepare_workspace_stubs

  set +e
  ( set -euo pipefail; run_build_stage )
  BUILD_STATUS=$?
  set -e
  if [ "$BUILD_STATUS" -eq 0 ]; then
    BUILD_RESULT="success"
  else
    BUILD_RESULT="failed (exit ${BUILD_STATUS})"
    echo "ERROR: OrangeFox build failed with exit status ${BUILD_STATUS}" >&2
  fi

  # Reference repack verification runs even when the build failed, matching
  # the old always() step; a missing image with a failed build writes
  # DO_NOT_FLASH_WHOLE.txt and a warning, while a malformed/empty result fails.
  if [ "$HAS_REFERENCE" = "true" ]; then
    set +e
    ( set -euo pipefail; verify_reference_merge_stage )
    VERIFY_REF_STATUS=$?
    REF_VERIFY_DONE=1
    set -e
    if [ "$VERIFY_REF_STATUS" -ne 0 ]; then
      echo "ERROR: reference vendor_boot merge verification failed" >&2
    fi
  fi

  if [ "$BUILD_STATUS" -eq 0 ]; then
    set +e
    ( set -euo pipefail; verify_diag_stage )
    DIAG_STATUS=$?
    set -e
    if [ "$DIAG_STATUS" -eq 0 ]; then
      DIAG_RESULT="passed"
    else
      DIAG_RESULT="failed (exit ${DIAG_STATUS})"
      echo "ERROR: diagnostic payload verification failed" >&2
    fi
  else
    DIAG_STATUS=0
    DIAG_RESULT="skipped (build failed)"
  fi

  if [ "$BUILD_STATUS" -eq 0 ]; then
    set +e
    ( set -euo pipefail; verify_run14_stage )
    RUN14_STATUS=$?
    set -e
    if [ "$RUN14_STATUS" -eq 0 ]; then
      RUN14_RESULT="passed (prepared prop.default matches required 2026-11-01/2026-07-01 overrides)"
    else
      RUN14_RESULT="failed (exit ${RUN14_STATUS})"
      echo "ERROR: run-14 patchlevel property verification failed" >&2
    fi
  else
    RUN14_STATUS=0
    RUN14_RESULT="skipped (build failed)"
  fi

  if [ "$BUILD_STATUS" -eq 0 ]; then
    set +e
    ( set -euo pipefail; verify_run15_stage )
    RUN15_STATUS=$?
    set -e
    if [ "$RUN15_STATUS" -eq 0 ]; then
      RUN15_RESULT="passed (prepared boot-compat libs match stock SHA-256 and boot-hal-1-2 rc sets LD_LIBRARY_PATH)"
    else
      RUN15_RESULT="failed (exit ${RUN15_STATUS})"
      echo "ERROR: run-15 boot HAL compatibility verification failed" >&2
    fi
  else
    RUN15_STATUS=0
    RUN15_RESULT="skipped (build failed)"
  fi

  if [ "$BUILD_STATUS" -eq 0 ]; then
    set +e
    ( set -euo pipefail; verify_run16_stage )
    RUN16_STATUS=$?
    set -e
    if [ "$RUN16_STATUS" -eq 0 ]; then
      RUN16_RESULT="passed (prepared stock SPRD wrapper, rc, hwservice label and boot impl verified)"
    else
      RUN16_RESULT="failed (exit ${RUN16_STATUS})"
      echo "ERROR: run-16 boot HAL provider verification failed" >&2
    fi
  else
    RUN16_STATUS=0
    RUN16_RESULT="skipped (build failed)"
  fi

  if [ "$BUILD_STATUS" -eq 0 ]; then
    set +e
    ( set -euo pipefail; verify_run17_stage )
    RUN17_STATUS=$?
    set -e
    if [ "$RUN17_STATUS" -eq 0 ]; then
      RUN17_RESULT="passed (prepared install_keyring, fastboot UDC retry helper/service and patched 720x1600 theme payload verified)"
    else
      RUN17_RESULT="failed (exit ${RUN17_STATUS})"
      echo "ERROR: run-17 FBE/fastboot/theme verification failed" >&2
    fi
  else
    RUN17_STATUS=0
    RUN17_RESULT="skipped (build failed)"
  fi

  set +e
  finalize_artifacts
  FINALIZE_STATUS=$?
  set -e
  FINALIZE_DONE=1

  local overall=0
  if [ "$BUILD_STATUS" -ne 0 ] \
    || [ "$VERIFY_REF_STATUS" -ne 0 ] \
    || [ "$DIAG_STATUS" -ne 0 ] \
    || [ "$RUN14_STATUS" -ne 0 ] \
    || [ "$RUN15_STATUS" -ne 0 ] \
    || [ "$RUN16_STATUS" -ne 0 ] \
    || [ "$RUN17_STATUS" -ne 0 ] \
    || [ "$FINALIZE_STATUS" -ne 0 ]; then
    overall=1
  fi
  if [ "$overall" -eq 0 ]; then
    echo "== Build job succeeded: OrangeFox-RMX3834-fox_12.1-run-${RUN_NUMBER}-${RUN_ATTEMPT} =="
  else
    echo "== Build job failed (build=${BUILD_STATUS}, reference_verify=${VERIFY_REF_STATUS}, diag_verify=${DIAG_STATUS}, run14_verify=${RUN14_STATUS}, run15_verify=${RUN15_STATUS}, run16_verify=${RUN16_STATUS}, run17_verify=${RUN17_STATUS}, finalize=${FINALIZE_STATUS}) ==" >&2
  fi
  exit "$overall"
}

main "$@"
