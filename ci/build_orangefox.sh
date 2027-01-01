#!/usr/bin/env bash
# Manual GitLab CI build for the RMX3834 OrangeFox fox_12.1 (R12.0) recovery.
#
# Runs only from the manual `build-orangefox` GitLab CI job (never automatic
# on push or merge request).  It reproduces the former GitHub Actions build
# job with GitLab CI variables:
#   RUN_NUMBER                     internal build number (default 16)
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
# update_plane_fb() blank-state guard, the 720x1600 fox_12.1 theme patch
# (tools/patch_fox_theme.py, next-fbe), the raw SPRD flashlight patch
# (tools/patch_flashlight.py, next-fbe), verifies the expanded diagnostic payload
# and ships the run-11 VINTF/SELinux/init/ueventd overlay plus the run-12
# linker-config/service-env/SELinux/boot-AIDL overlay fixes from the device
# tree.  Branch test/next-fbe adds only the deferred FBE keyring trigger in
# recovery/root/init.recovery.common.rc (install_keyring on
# ro.crypto.state=encrypted && ro.crypto.type=file, not on init); it is
# statically validated only, not hardware-tested, and does not claim FBE
# decryption is fixed.  RUN_NUMBER defaults to 16 and RUN_ATTEMPT to 1.  The run-14 KeyMint patchlevel alignment is applied by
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
# stock boot impl in verify_run16_stage.  Stage 1 adds the stock TAM loader
# vendor/bin/tsupplicant, the whole stock ASTO vendor/firmware/gatekeeper.elf
# and an authored vendor/etc/init/tsupplicant.rc (class core); it leaves the
# gatekeeper rc (class hal), board ordering and deferred install_keyring block
# unchanged; Stage 1 adds no storage proxies.  Stage 2 adds only the stock
# prodNV storage proxy (vendor/bin/sprdstorageproxyd), the recovery-only
# vendor/etc/init/storageproxyd_recovery.rc helper/proxy services and the
# fail-closed system/bin/rmx3834-prodnv-setup.sh mount gate, removes the
# rootfs /mnt/vendor/productinfo mkdir fallback and leaves the deferred
# install_keyring block unchanged.  The build verifies the prepared Stage 1
# payload and closure in verify_stage1_tsupplicant_closure and the prepared
# Stage 2 prodNV payload in verify_stage2_prodnv_proxy.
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

RUN_NUMBER="${RUN_NUMBER:-16}"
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
STAGE1_STATUS=0
STAGE1_RESULT="not run"
STAGE2_STATUS=0
STAGE2_RESULT="not run"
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
    fail "RUN_NUMBER must be a positive integer (1-10 digits, default 16)"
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
    "$WORK_ROOT/workspace/bootable/recovery/gui/action.cpp" \
    "$WORK_ROOT/workspace/bootable/recovery/gui/pages.cpp" \
    "$WORK_ROOT/workspace/bootable/recovery/gui/theme/portrait_hdpi/resources/vars.xml" \
    "$WORK_ROOT/workspace/bootable/recovery/gui/theme/portrait_hdpi/pages/settings.xml" \
    "$WORK_ROOT/workspace/bootable/recovery/gui/theme/portrait_hdpi/pages/customization.xml" \
    "$WORK_ROOT/workspace/bootable/recovery/gui/theme/portrait_hdpi/pages/install.xml" \
    "$WORK_ROOT/workspace/bootable/recovery/gui/theme/portrait_hdpi/splash.xml" \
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
  echo "== Apply RMX3834 run-17 720x1600 fox_12.1 theme patch =="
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
  local before after marker caption
  before=$(sha256sum "$vars" "$settings" "$customization" "$install" "$splash" "$pages_cpp" | awk '{print $1}' | paste -sd, -)
  {
    echo "fox_12.1 720x1600 theme patched with tools/patch_fox_theme.py"
    echo "theme_root: $theme_root"
    echo "patch_tool: $patch_tool"
    echo "sha256_before: $before"
  } > "$ARTIFACTS_DIR/FOX_THEME_PATCHED.txt"
  if ! python3 "$patch_tool" "$theme_root" >> "$ARTIFACTS_DIR/FOX_THEME_PATCHED.txt" 2>&1; then
    fail "tools/patch_fox_theme.py failed to apply the 720x1600 theme patch"
  fi
  if ! python3 "$patch_tool" --check "$theme_root" >> "$ARTIFACTS_DIR/FOX_THEME_PATCHED.txt" 2>&1; then
    fail "Patched fox_12.1 theme failed --check verification"
  fi
  after=$(sha256sum "$vars" "$settings" "$customization" "$install" "$splash" "$pages_cpp" | awk '{print $1}' | paste -sd, -)
  echo "sha256_after: $after" >> "$ARTIFACTS_DIR/FOX_THEME_PATCHED.txt"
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
  echo "fox_12.1 720x1600 theme patch applied and verified" >> "$ARTIFACTS_DIR/FOX_THEME_PATCHED.txt"
  echo "fox_12.1 720x1600 theme patch applied and verified"
}

patch_flashlight() {
  echo "== Apply audited RMX3834 flashlight gui/action.cpp patch =="
  local upstream="$WORK_ROOT/workspace/bootable/recovery/gui/action.cpp"
  if [ ! -s "$upstream" ]; then
    fail "Synced OrangeFox tree is missing gui/action.cpp"
  fi
  local patch_tool="$REPO_ROOT/tools/patch_flashlight.py"
  if [ ! -f "$patch_tool" ]; then
    patch_tool="$DEVICE_DEST/tools/patch_flashlight.py"
  fi
  if [ ! -f "$patch_tool" ]; then
    fail "tools/patch_flashlight.py not found in the checked-out device tree"
  fi
  mkdir -p "$ARTIFACTS_DIR"
  local before after marker
  before=$(sha256sum "$upstream" | awk '{print $1}')
  echo "action.cpp SHA-256 before patch: $before"
  python3 "$patch_tool" "$upstream"
  after=$(sha256sum "$upstream" | awk '{print $1}')
  echo "action.cpp SHA-256 after patch:  $after"
  for marker in \
    'static int sprd_flashlight_write(' \
    'path_one == "/sys/devices/virtual/misc/sprd_flash/test"' \
    'value = "0x0012\n"' \
    'value = "0x0013\n"' \
    'fl_used == "0" ? "1" : "0"'; do
    if ! grep -qF "$marker" "$upstream"; then
      fail "Patched gui/action.cpp missing expected marker: $marker"
    fi
  done
  if ! python3 "$patch_tool" --check "$upstream"; then
    fail "Patched gui/action.cpp failed --check verification"
  fi
  {
    echo "gui/action.cpp patched with tools/patch_flashlight.py"
    echo "upstream: $upstream"
    echo "patch_tool: $patch_tool"
    echo "sha256_before: $before"
    echo "sha256_after: $after"
    echo "markers:"
    grep -nE 'sprd_flashlight_write|sprd_flash/test|0x0012|0x0013|fl_used == "0"' "$upstream" | sed 's/^/  /'
    echo "sprd_torch_protocol: on=0x0012\\n off=0x0013\\n state=of_flash_on"
    echo "path_two_generic_led_unchanged: yes"
  } > "$ARTIFACTS_DIR/FLASHLIGHT_PATCHED.txt"
}

prepare_workspace_stubs() {
  echo "== Prepare build tree stubs and locate tools =="
  (
    cd "$WORK_ROOT/workspace"
    test -s build/envsetup.sh
    test -s bootable/recovery/minuitwrp/graphics_drm.cpp
    test -s bootable/recovery/gui/action.cpp
    test -s bootable/recovery/gui/pages.cpp
    test -s bootable/recovery/gui/theme/portrait_hdpi/resources/vars.xml
    test -s bootable/recovery/gui/theme/portrait_hdpi/pages/settings.xml
    test -s bootable/recovery/gui/theme/portrait_hdpi/pages/customization.xml
    test -s bootable/recovery/gui/theme/portrait_hdpi/pages/install.xml
    test -s bootable/recovery/gui/theme/portrait_hdpi/splash.xml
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

verify_stage1_tsupplicant_closure() {
  echo "== Verify Stage 1 stock tsupplicant, whole ASTO gatekeeper.elf and tsupplicant.rc =="
  local root_dir="$OUT_DIR/recovery/root"
  python3 - "$root_dir" <<'PY'
import hashlib
import os
import stat
import sys
from pathlib import Path

root = Path(sys.argv[1])
TSUPPLICANT_REL = "vendor/bin/tsupplicant"
TSUPPLICANT_SIZE = 11232
TSUPPLICANT_SHA256 = "2b9fd66cf8d3e45ac51690ac0d80042c3d79408c9b07e36fd721b063e1c7e343"
GATEKEEPER_TA_REL = "vendor/firmware/gatekeeper.elf"
GATEKEEPER_TA_SIZE = 90448
GATEKEEPER_TA_SHA256 = "6132b71ff6764901e8e18996ca343202589714f5325164a561263b0e49dd6e0d"
RC_REL = "vendor/etc/init/tsupplicant.rc"
SERVICE_LINE = "service vendor.tsupplicant /vendor/bin/tsupplicant odm/firmware odm/firmware/fingerprint vendor/firmware"
EXPECTED_OPTIONS = [
    "class core",
    "user system",
    "group system",
    "seclabel u:r:recovery:s0",
]
GATEKEEPER_RC_REL = "vendor/etc/init/android.hardware.gatekeeper@1.0-service.trusty.rc"
GATEKEEPER_RC_SHA256 = "01029ab02448dfb0977ccbd178b4a303c6655d156ae031cfd3ee9fb80d11ccb8"
BOARD_RC_REL = "init.recovery.ums9230_hulk.rc"
COMMON_RC_REL = "init.recovery.common.rc"
DEFERRED_TRIGGER = "on property:ro.crypto.state=encrypted && property:ro.crypto.type=file"
errors = []


def read_regular(rel, label, expected_mode):
    path = root / rel
    try:
        st = os.lstat(path)
    except OSError as exc:
        errors.append("missing prepared %s (%s): %s" % (label, rel, exc))
        return None
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
        errors.append("prepared %s is not a regular non-symlink file" % label)
        return None
    mode = st.st_mode & 0o777
    if mode != expected_mode:
        errors.append(
            "prepared %s mode %04o, expected %04o"
            % (label, mode, expected_mode)
        )
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError as exc:
        errors.append("cannot read prepared %s: %s" % (label, exc))
        return None


def strip_comment(line):
    if line.lstrip().startswith("#"):
        return ""
    return line.split("#", 1)[0]


def parse_sections(text):
    sections = []
    current = None
    for raw in text.splitlines():
        code_raw = strip_comment(raw).rstrip()
        if not code_raw.strip():
            continue
        if not code_raw[:1].isspace():
            header = " ".join(code_raw.strip().split())
            current = {
                "kind": header.split(None, 1)[0],
                "header": header,
                "commands": [],
            }
            sections.append(current)
        elif current is not None:
            current["commands"].append(" ".join(code_raw.strip().split()))
    return sections


def read_utf8(data, label):
    if data is None:
        return None
    if b"\x00" in data:
        errors.append("prepared %s contains NUL bytes" % label)
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        errors.append("prepared %s is not valid UTF-8" % label)
        return None


ts_data = read_regular(TSUPPLICANT_REL, "stock tsupplicant", 0o755)
if ts_data is not None:
    if len(ts_data) != TSUPPLICANT_SIZE:
        errors.append(
            "prepared stock tsupplicant size %d, expected %d"
            % (len(ts_data), TSUPPLICANT_SIZE)
        )
    if ts_data[:4] != b"\x7fELF":
        errors.append("prepared stock tsupplicant is not ELF")
    digest = hashlib.sha256(ts_data).hexdigest()
    if digest != TSUPPLICANT_SHA256:
        errors.append(
            "prepared stock tsupplicant SHA-256 %s != expected %s"
            % (digest, TSUPPLICANT_SHA256)
        )

ta_data = read_regular(GATEKEEPER_TA_REL, "whole ASTO gatekeeper.elf", 0o644)
if ta_data is not None:
    if len(ta_data) != GATEKEEPER_TA_SIZE:
        errors.append(
            "prepared gatekeeper.elf size %d, expected %d (whole ASTO, not bare ELF)"
            % (len(ta_data), GATEKEEPER_TA_SIZE)
        )
    if ta_data[:4] != b"ASTO":
        errors.append(
            "prepared gatekeeper.elf magic %r != ASTO container" % (ta_data[:4],)
        )
    if ta_data[0x30:0x34] != b"\x7fELF":
        errors.append(
            "prepared gatekeeper.elf lacks embedded ELF magic at offset 0x30"
        )
    digest = hashlib.sha256(ta_data).hexdigest()
    if digest != GATEKEEPER_TA_SHA256:
        errors.append(
            "prepared gatekeeper.elf SHA-256 %s != expected %s"
            % (digest, GATEKEEPER_TA_SHA256)
        )

ts_rc_data = read_regular(RC_REL, "tsupplicant.rc", 0o644)
if ts_rc_data is not None and not ts_rc_data.endswith(b"\n"):
    errors.append("prepared tsupplicant.rc must end with a trailing newline")
ts_rc_text = read_utf8(ts_rc_data, "tsupplicant.rc")
if ts_rc_text is not None:
    comments = [
        line.strip()
        for line in ts_rc_text.splitlines()
        if line.lstrip().startswith("#")
    ]
    comment_text = " ".join(comments).lower()
    if not comments or "recovery" not in comment_text or "core" not in comment_text:
        errors.append(
            "prepared tsupplicant.rc must explain the class-core recovery start"
        )
    for raw in ts_rc_text.splitlines():
        code = strip_comment(raw).strip()
        if not code:
            continue
        tokens = code.split()
        if tokens and tokens[0] in ("on", "disabled", "oneshot"):
            errors.append(
                "prepared tsupplicant.rc has forbidden trigger/option: %s" % code
            )
        for marker in (
            "factorytest",
            "ro.bootmode=cali",
            "vendor.sprd.tsupplicant.enabled",
            "vendor.tsupplicant-cali",
            "storageproxy",
            "sprdstorageproxyd",
            "vendor.rpmbproxy",
            "vendor.nsproxy",
            "vendor.prodproxy",
            "vendor.teensproxy",
        ):
            if marker in code:
                errors.append(
                    "prepared tsupplicant.rc references forbidden %s: %s"
                    % (marker, code)
                )
    sections = parse_sections(ts_rc_text)
    if len(sections) != 1:
        errors.append(
            "prepared tsupplicant.rc must contain exactly one service section, found %d"
            % len(sections)
        )
    else:
        section = sections[0]
        if section["kind"] != "service":
            errors.append("prepared tsupplicant.rc section is not a service")
        if section["header"] != SERVICE_LINE:
            errors.append(
                "prepared tsupplicant.rc service header %r != %r"
                % (section["header"], SERVICE_LINE)
            )
        if section["commands"] != EXPECTED_OPTIONS:
            errors.append(
                "prepared tsupplicant.rc options %r != %r"
                % (section["commands"], EXPECTED_OPTIONS)
            )

gk_rc_data = read_regular(GATEKEEPER_RC_REL, "gatekeeper rc", 0o644)
if gk_rc_data is not None:
    digest = hashlib.sha256(gk_rc_data).hexdigest()
    if digest != GATEKEEPER_RC_SHA256:
        errors.append(
            "prepared gatekeeper rc SHA-256 %s != unchanged %s"
            % (digest, GATEKEEPER_RC_SHA256)
        )
gk_rc_text = read_utf8(gk_rc_data, "gatekeeper rc")
if gk_rc_text is not None:
    gk_blocks = [
        section
        for section in parse_sections(gk_rc_text)
        if section["kind"] == "service"
        and section["header"].split()[:2]
        == ["service", "vendor.gatekeeper-1-0"]
    ]
    if len(gk_blocks) != 1:
        errors.append(
            "prepared gatekeeper rc must define exactly one vendor.gatekeeper-1-0 service"
        )
    elif "class hal" not in gk_blocks[0]["commands"]:
        errors.append("prepared gatekeeper rc must keep class hal")

board_data = read_regular(BOARD_RC_REL, "board recovery rc", 0o644)
board_text = read_utf8(board_data, "board recovery rc")
if board_text is not None:
    boot_commands = []
    for section in parse_sections(board_text):
        if section["kind"] == "on" and section["header"] == "on boot":
            boot_commands.extend(section["commands"])
    core_count = boot_commands.count("class_start core")
    hal_count = boot_commands.count("class_start hal")
    if core_count != 1 or hal_count != 1:
        errors.append(
            "prepared board rc on boot must contain one class_start core and one class_start hal (found %d/%d)"
            % (core_count, hal_count)
        )
    elif boot_commands.index("class_start core") > boot_commands.index("class_start hal"):
        errors.append(
            "prepared board rc must run class_start core before class_start hal"
        )

common_data = read_regular(COMMON_RC_REL, "common recovery rc", 0o644)
common_text = read_utf8(common_data, "common recovery rc")
if common_text is not None:
    common_sections = parse_sections(common_text)
    if not common_sections:
        errors.append("prepared common recovery rc has no action block")
    else:
        last = common_sections[-1]
        if (
            last["kind"] != "on"
            or last["header"] != DEFERRED_TRIGGER
            or last["commands"] != ["install_keyring"]
        ):
            errors.append(
                "prepared common recovery rc final deferred install_keyring block changed: %r %r"
                % (last["header"], last["commands"])
            )

if errors:
    print(
        "ERROR: Stage 1 tsupplicant/Gatekeeper closure verification failed: %s"
        % "; ".join(errors),
        file=sys.stderr,
    )
    sys.exit(1)
print(
    "Stage 1 tsupplicant/Gatekeeper closure verified: stock tsupplicant "
    "ELF/size/SHA-256, whole ASTO gatekeeper.elf size/SHA-256, exact "
    "tsupplicant.rc, gatekeeper class hal, core-before-hal board order and "
    "deferred install_keyring block unchanged"
)
PY
}

verify_stage2_prodnv_proxy() {
  echo "== Verify Stage 2 prodNV storage proxy and fail-closed mount gate =="
  local root_dir="$OUT_DIR/recovery/root"
  python3 - "$root_dir" <<'PY'
import hashlib
import os
import re
import stat
import sys
from pathlib import Path

root = Path(sys.argv[1])
PROXY_REL = "vendor/bin/sprdstorageproxyd"
PROXY_SIZE = 96776
PROXY_SHA256 = "1dc7403462f9ba422b21440cbe4ad825774a76e67b3727ec1d80a7cc3388b473"
LIBBASE_REL = "system/lib64/prodproxy/libbase.so"
LIBBASE_DIR_REL = "system/lib64/prodproxy"
LEGACY_LIBBASE_REL = "vendor/lib64/prodproxy/libbase.so"
LEGACY_DIR_REL = "vendor/lib64/prodproxy"
LIBBASE_SIZE = 251152
LIBBASE_SHA256 = (
    "0504e8d6b8c362e2b3d5ee4f14e8ce719176109e01a3ac2a277af6fabbc82ed9"
)
LIBBASE_TOKENIZE = (
    b"_ZN7android4base8TokenizeERKNSt3__112basic_string"
    b"IcNS1_11char_traitsIcEENS1_9allocatorIcEEEES9_"
)
LD_CONFIG_REL = "system/etc/ld.config.txt"
LD_CONFIG_SHA256 = (
    "7bfbfea5b72869f089206a467515f38e5fbdc63d118749479d0d42be5ecaba18"
)
PROXY_SETENV = (
    "setenv LD_LIBRARY_PATH "
    "/system/lib64/prodproxy:/vendor/lib64:/vendor/lib64/hw:/system/lib64"
)
RC_REL = "vendor/etc/init/storageproxyd_recovery.rc"
HELPER_REL = "system/bin/rmx3834-prodnv-setup.sh"
PROXY_SERVICE_LINE = (
    "service vendor.prodproxy /vendor/bin/sprdstorageproxyd "
    "-f prodnv -d /dev/trusty-ipc-dev0 "
    "-p /mnt/vendor/productinfo/sprd_ss"
)
PROXY_OPTIONS = [
    "disabled",
    "oneshot",
    "group system",
    "seclabel u:r:recovery:s0",
    PROXY_SETENV,
]
SETUP_SERVICE_LINE = (
    "service vendor.sprdstorage-setup "
    "/system/bin/rmx3834-prodnv-setup.sh"
)
SETUP_OPTIONS = [
    "user root",
    "group root system",
    "disabled",
    "oneshot",
    "seclabel u:r:recovery:s0",
]
BOARD_RC_REL = "init.recovery.ums9230_hulk.rc"
COMMON_RC_REL = "init.recovery.common.rc"
DEFERRED_TRIGGER = (
    "on property:ro.crypto.state=encrypted && property:ro.crypto.type=file"
)
HELPER_MARKERS = (
    "#!/system/bin/sh",
    "MOUNT_POINT=/mnt/vendor",
    "BLOCK_DEV=/dev/block/by-name/prodnv",
    "EXPECTED_REAL=/dev/block/mmcblk0p1",
    "MOUNT_OPTS=noatime,nosuid,nodev,nomblk_io_submit,noauto_da_alloc",
    "/proc/mounts",
    "realpath",
    "mountpoint -q",
    'mount -t ext4 -o "$MOUNT_OPTS" "$BLOCK_DEV" "$MOUNT_POINT"',
    "PRODUCTINFO_DIR=/mnt/vendor/productinfo",
    "SS_DIR=/mnt/vendor/productinfo/sprd_ss",
    '[ ! -d "$PRODUCTINFO_DIR" ]',
    '[ ! -d "$SS_DIR" ]',
    "refusing empty directory fallback",
    "TRUSTY_DEV=/dev/trusty-ipc-dev0",
    "start vendor.prodproxy",
    "exit 1",
    "exit 0",
)
FORBIDDEN_RC_MARKERS = (
    "factorytest",
    "ro.bootmode=cali",
    "vendor.sprd.storageproxyd.enabled",
    "ro.vendor.tee.gpapi.support",
    "post-fs-data",
    "class late_start",
    "storageproxyd_android.rc",
    "vendor.rpmbproxy",
    "vendor.nsproxy",
    "vendor.teensproxy",
    "vendor.emmcproxy",
    "vendor.plaintext",
)
errors = []


def read_regular(rel, label, expected_mode):
    path = root / rel
    try:
        st = os.lstat(path)
    except OSError as exc:
        errors.append("missing prepared %s (%s): %s" % (label, rel, exc))
        return None
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode):
        errors.append("prepared %s is not a regular non-symlink file" % label)
        return None
    mode = st.st_mode & 0o777
    if mode != expected_mode:
        errors.append(
            "prepared %s mode %04o, expected %04o"
            % (label, mode, expected_mode)
        )
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError as exc:
        errors.append("cannot read prepared %s: %s" % (label, exc))
        return None


def strip_comment(line):
    if line.lstrip().startswith("#"):
        return ""
    return line.split("#", 1)[0]


def parse_sections(text):
    sections = []
    current = None
    for raw in text.splitlines():
        code_raw = strip_comment(raw).rstrip()
        if not code_raw.strip():
            continue
        if not code_raw[:1].isspace():
            header = " ".join(code_raw.strip().split())
            current = {
                "kind": header.split(None, 1)[0],
                "header": header,
                "commands": [],
            }
            sections.append(current)
        elif current is not None:
            current["commands"].append(" ".join(code_raw.strip().split()))
    return sections


def active_lines(text):
    lines = []
    for number, raw in enumerate(text.splitlines(), 1):
        code = strip_comment(raw).strip()
        if code:
            lines.append((number, code))
    return lines


def read_utf8(data, label):
    if data is None:
        return None
    if b"\x00" in data:
        errors.append("prepared %s contains NUL bytes" % label)
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        errors.append("prepared %s is not valid UTF-8" % label)
        return None


proxy_data = read_regular(PROXY_REL, "stock sprdstorageproxyd", 0o755)
if proxy_data is not None:
    if len(proxy_data) != PROXY_SIZE:
        errors.append(
            "prepared stock sprdstorageproxyd size %d, expected %d"
            % (len(proxy_data), PROXY_SIZE)
        )
    if proxy_data[:4] != b"\x7fELF":
        errors.append("prepared stock sprdstorageproxyd is not ELF")
    digest = hashlib.sha256(proxy_data).hexdigest()
    if digest != PROXY_SHA256:
        errors.append(
            "prepared stock sprdstorageproxyd SHA-256 %s != expected %s"
            % (digest, PROXY_SHA256)
        )

libbase_data = read_regular(
    LIBBASE_REL, "stock VNDK33 libbase.so", 0o644
)
if libbase_data is not None:
    if len(libbase_data) != LIBBASE_SIZE:
        errors.append(
            "prepared stock VNDK33 libbase.so size %d, expected %d"
            % (len(libbase_data), LIBBASE_SIZE)
        )
    if libbase_data[:4] != b"\x7fELF":
        errors.append("prepared stock VNDK33 libbase.so is not ELF")
    libbase_digest = hashlib.sha256(libbase_data).hexdigest()
    if libbase_digest != LIBBASE_SHA256:
        errors.append(
            "prepared stock VNDK33 libbase.so SHA-256 %s != expected %s"
            % (libbase_digest, LIBBASE_SHA256)
        )
    if LIBBASE_TOKENIZE not in libbase_data:
        errors.append(
            "prepared stock VNDK33 libbase.so does not export "
            "android::base::Tokenize"
        )

prodproxy_dir = root / LIBBASE_DIR_REL
if os.path.islink(prodproxy_dir) or not os.path.isdir(prodproxy_dir):
    errors.append(
        "prepared %s must be a real directory" % LIBBASE_DIR_REL
    )
else:
    try:
        prodproxy_entries = sorted(os.listdir(prodproxy_dir))
    except OSError as exc:
        errors.append(
            "cannot list prepared %s: %s" % (LIBBASE_DIR_REL, exc)
        )
    else:
        if prodproxy_entries != ["libbase.so"]:
            errors.append(
                "prepared %s entries %r != ['libbase.so']"
                % (LIBBASE_DIR_REL, prodproxy_entries)
            )

legacy_dir = root / LEGACY_DIR_REL
if os.path.lexists(legacy_dir) or os.path.lexists(root / LEGACY_LIBBASE_REL):
    errors.append(
        "legacy vendor/lib64/prodproxy must be absent from prepared "
        "recovery root (relocated to %s)" % LIBBASE_REL
    )

ld_config_data = read_regular(
    LD_CONFIG_REL, "recovery ld.config.txt", 0o644
)
if ld_config_data is not None:
    ld_config_digest = hashlib.sha256(ld_config_data).hexdigest()
    if ld_config_digest != LD_CONFIG_SHA256:
        errors.append(
            "prepared recovery ld.config.txt SHA-256 %s != expected %s"
            % (ld_config_digest, LD_CONFIG_SHA256)
        )
    if b"prodproxy" in ld_config_data:
        errors.append(
            "prepared recovery ld.config.txt must not add a prodproxy "
            "linker path/namespace"
        )

rc_data = read_regular(RC_REL, "storageproxyd_recovery.rc", 0o644)
if rc_data is not None and not rc_data.endswith(b"\n"):
    errors.append(
        "prepared storageproxyd_recovery.rc must end with a trailing newline"
    )
rc_text = read_utf8(rc_data, "storageproxyd_recovery.rc")
if rc_text is not None:
    comments = [
        line.strip()
        for line in rc_text.splitlines()
        if line.lstrip().startswith("#")
    ]
    comment_text = " ".join(comments).lower()
    if (
        not comments
        or "recovery" not in comment_text
        or "prodnv" not in comment_text
    ):
        errors.append(
            "prepared storageproxyd_recovery.rc must explain the "
            "recovery-only prodNV gate"
        )
    for number, code in active_lines(rc_text):
        if code.split()[0] == "on":
            errors.append(
                "prepared storageproxyd_recovery.rc:%d has action trigger: %s"
                % (number, code)
            )
        if "mkdir" in code:
            errors.append(
                "prepared storageproxyd_recovery.rc:%d creates directories: %s"
                % (number, code)
            )
        if "/vendor/lib64/prodproxy" in code:
            errors.append(
                "prepared storageproxyd_recovery.rc:%d retains legacy vendor "
                "prodproxy path: %s" % (number, code)
            )
        for marker in FORBIDDEN_RC_MARKERS:
            if marker in code:
                errors.append(
                    "prepared storageproxyd_recovery.rc:%d has forbidden "
                    "%s: %s" % (number, marker, code)
                )
    sections = parse_sections(rc_text)
    if len(sections) != 2:
        errors.append(
            "prepared storageproxyd_recovery.rc must contain exactly two "
            "service sections and no triggers, found %d" % len(sections)
        )
    else:
        by_name = {}
        for section in sections:
            if section["kind"] != "service":
                errors.append(
                    "prepared storageproxyd_recovery.rc section is not a service"
                )
                continue
            parts = section["header"].split()
            if len(parts) < 2:
                errors.append(
                    "prepared storageproxyd_recovery.rc malformed service: %r"
                    % section["header"]
                )
                continue
            by_name[parts[1]] = section
        if set(by_name) != {"vendor.sprdstorage-setup", "vendor.prodproxy"}:
            errors.append(
                "prepared storageproxyd_recovery.rc services %r != expected "
                "vendor.sprdstorage-setup and vendor.prodproxy"
                % sorted(by_name)
            )
        for name, expected_header, expected_options in (
            (
                "vendor.sprdstorage-setup",
                SETUP_SERVICE_LINE,
                SETUP_OPTIONS,
            ),
            ("vendor.prodproxy", PROXY_SERVICE_LINE, PROXY_OPTIONS),
        ):
            section = by_name.get(name)
            if section is None:
                continue
            if section["header"] != expected_header:
                errors.append(
                    "prepared storageproxyd_recovery.rc %s header %r != %r"
                    % (name, section["header"], expected_header)
                )
            if section["commands"] != expected_options:
                errors.append(
                    "prepared storageproxyd_recovery.rc %s options %r != %r"
                    % (name, section["commands"], expected_options)
                )
            if name == "vendor.prodproxy" and any(
                option == "user" or option.startswith("user ")
                for option in section["commands"]
            ):
                errors.append(
                    "prepared vendor.prodproxy must omit user (binary drops "
                    "to uid/gid 1000 itself)"
                )

helper_data = read_regular(
    HELPER_REL, "prodNV setup helper", 0o755
)
if helper_data is not None and not helper_data.endswith(b"\n"):
    errors.append(
        "prepared rmx3834-prodnv-setup.sh must end with a trailing newline"
    )
helper_text = read_utf8(helper_data, "prodNV setup helper")
if helper_text is not None:
    for marker in HELPER_MARKERS:
        if marker not in helper_text:
            errors.append(
                "prepared rmx3834-prodnv-setup.sh missing marker %r" % marker
            )
    mkdir_lines = []
    starts = []
    for number, code in active_lines(helper_text):
        if "mkdir" in code:
            mkdir_lines.append(code)
            if (
                "productinfo" in code
                or "sprd_ss" in code
                or "PRODUCTINFO_DIR" in code
                or "SS_DIR" in code
            ):
                errors.append(
                    "prepared rmx3834-prodnv-setup.sh:%d must never create "
                    "productinfo/sprd_ss: %s" % (number, code)
                )
        if re.search(r"(?:^|[;&|]\s*)(?:stop|restart)\s+", code):
            errors.append(
                "prepared rmx3834-prodnv-setup.sh:%d must not stop/restart "
                "services: %s" % (number, code)
            )
        if any(
            marker in code
            for marker in (
                "tsupplicant",
                "gatekeeper",
                "setprop",
                "rmdir",
            )
        ):
            errors.append(
                "prepared rmx3834-prodnv-setup.sh:%d references forbidden "
                "action: %s" % (number, code)
            )
        match = re.search(r"(?:^|[;&|]\s*)start\s+(\S+)", code)
        if match:
            starts.append(match.group(1))
    expected_mkdir = (
        'mkdir -p "$MOUNT_POINT" || fail "cannot create mount point '
        '$MOUNT_POINT"'
    )
    if mkdir_lines != [expected_mkdir]:
        errors.append(
            "prepared rmx3834-prodnv-setup.sh must only mkdir the /mnt/vendor "
            "mount point, found %r" % mkdir_lines
        )
    if starts != ["vendor.prodproxy"]:
        errors.append(
            "prepared rmx3834-prodnv-setup.sh must start only "
            "vendor.prodproxy, found %r" % starts
        )
    if (
        'fail "missing $SS_DIR on mounted prodNV; refusing empty directory '
        'fallback"'
        not in helper_text
    ):
        errors.append(
            "prepared rmx3834-prodnv-setup.sh must fail closed when prodNV "
            "lacks productinfo/sprd_ss"
        )

board_data = read_regular(BOARD_RC_REL, "board recovery rc", 0o644)
board_text = read_utf8(board_data, "board recovery rc")
if board_text is not None:
    boot_commands = []
    for section in parse_sections(board_text):
        if section["kind"] == "on" and section["header"] == "on boot":
            boot_commands.extend(section["commands"])
    expected_boot = [
        "class_start core",
        "class_start hal",
        "class_start early_hal",
        "start vendor.sprdstorage-setup",
    ]
    if boot_commands != expected_boot:
        errors.append(
            "prepared board rc on boot commands %r != expected %r"
            % (boot_commands, expected_boot)
        )
    for rc_path in sorted(root.glob("*.rc")):
        rc_other = read_utf8(rc_path.read_bytes(), rc_path.name)
        if rc_other is None:
            continue
        for section in parse_sections(rc_other):
            if section["kind"] != "on":
                continue
            for command in section["commands"]:
                if command.startswith("start vendor.prodproxy") or any(
                    marker in command
                    for marker in (
                        "vendor.rpmbproxy",
                        "vendor.nsproxy",
                        "vendor.teensproxy",
                    )
                ):
                    errors.append(
                        "%s: rc action must not start vendor.prodproxy or "
                        "unrelated proxies directly: %s"
                        % (rc_path.name, command)
                    )

common_data = read_regular(COMMON_RC_REL, "common recovery rc", 0o644)
common_text = read_utf8(common_data, "common recovery rc")
if common_text is not None:
    for number, code in active_lines(common_text):
        if "/mnt/vendor/productinfo" in code or (
            "mkdir" in code and "/mnt/vendor" in code
        ):
            errors.append(
                "prepared common recovery rc:%d retains rootfs /mnt/vendor "
                "productinfo fallback: %s" % (number, code)
            )
    common_sections = parse_sections(common_text)
    if not common_sections:
        errors.append("prepared common recovery rc has no action block")
    else:
        last = common_sections[-1]
        if (
            last["kind"] != "on"
            or last["header"] != DEFERRED_TRIGGER
            or last["commands"] != ["install_keyring"]
        ):
            errors.append(
                "prepared common recovery rc final deferred install_keyring "
                "block changed: %r %r" % (last["header"], last["commands"])
            )

if (root / "vendor/etc/init/storageproxyd_android.rc").exists():
    errors.append(
        "prepared recovery root must not contain stock "
        "storageproxyd_android.rc"
    )

if errors:
    print(
        "ERROR: Stage 2 prodNV storage proxy verification failed: %s"
        % "; ".join(errors),
        file=sys.stderr,
    )
    sys.exit(1)
print(
    "Stage 2 prodNV storage proxy verified: stock sprdstorageproxyd "
    "ELF/size/SHA-256, per-service VNDK33 libbase.so ELF/size/SHA-256 "
    "exporting android::base::Tokenize with vendor.prodproxy-only "
    "LD_LIBRARY_PATH, unchanged ld.config.txt/global libraries, exact "
    "recovery-only storageproxyd_recovery.rc, fail-closed prodNV "
    "mount/helper gate, real /mnt/vendor and "
    "/mnt/vendor/productinfo/sprd_ss check without creation, board helper "
    "order and removed rootfs fallback with deferred install_keyring "
    "unchanged"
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

Note: bootable/recovery fox_12.1 720x1600 theme files and gui/pages.cpp
are patched in CI by tools/patch_fox_theme.py before the build; the
workflow/build script verify the patched markers and --check and record
FOX_THEME_PATCHED.txt. The integrated UI layout is not yet hardware-tested.

Note: bootable/recovery/gui/action.cpp is patched in CI by
tools/patch_flashlight.py so the configured marker path
/sys/devices/virtual/misc/sprd_flash/test toggles the raw SPRD flash test
node (0x0012 newline on, 0x0013 newline off) using of_flash_on and
fox_RMX3834.mk sets OF_FLASHLIGHT_ENABLE := 1 and OF_FL_PATH1 accordingly.
The raw node protocol was user-tested via recovery ADB; the integrated
OrangeFox UI torch toggle is not yet hardware-tested.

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
    if grep -qF 'marker workshop_row_y=present' "$ARTIFACTS_DIR/FOX_THEME_PATCHED.txt" \
      && grep -qF 'marker pages_cpp_missing_height_guard=present' "$ARTIFACTS_DIR/FOX_THEME_PATCHED.txt" \
      && grep -qF 'CHECK PASS:' "$ARTIFACTS_DIR/FOX_THEME_PATCHED.txt"; then
      fox_theme_patch="applied (see FOX_THEME_PATCHED.txt)"
    else
      fox_theme_patch="missing marker (see FOX_THEME_PATCHED.txt)"
    fi
  fi
  local flashlight_patch="not applied"
  if [ -f "$ARTIFACTS_DIR/FLASHLIGHT_PATCHED.txt" ]; then
    if grep -qF 'value = "0x0012\n"' "$ARTIFACTS_DIR/FLASHLIGHT_PATCHED.txt" \
      && grep -qF 'value = "0x0013\n"' "$ARTIFACTS_DIR/FLASHLIGHT_PATCHED.txt" \
      && grep -qF 'fl_used == "0" ? "1" : "0"' "$ARTIFACTS_DIR/FLASHLIGHT_PATCHED.txt"; then
      flashlight_patch="applied (see FLASHLIGHT_PATCHED.txt)"
    else
      flashlight_patch="missing marker (see FLASHLIGHT_PATCHED.txt)"
    fi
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
  local stage1_overlay="incomplete (run validate job)"
  local stage1_tsupplicant="$REPO_ROOT/recovery/root/vendor/bin/tsupplicant"
  local stage1_gatekeeper_ta="$REPO_ROOT/recovery/root/vendor/firmware/gatekeeper.elf"
  local stage1_rc="$REPO_ROOT/recovery/root/vendor/etc/init/tsupplicant.rc"
  if [ -f "$stage1_tsupplicant" ] \
    && [ -f "$stage1_gatekeeper_ta" ] \
    && [ -f "$stage1_rc" ] \
    && grep -qF 'service vendor.tsupplicant /vendor/bin/tsupplicant odm/firmware odm/firmware/fingerprint vendor/firmware' "$stage1_rc" \
    && grep -Eq '^[[:space:]]*class[[:space:]]+core[[:space:]]*$' "$stage1_rc" \
    && grep -Eq '^[[:space:]]*seclabel[[:space:]]+u:r:recovery:s0[[:space:]]*$' "$stage1_rc"; then
    stage1_overlay="present (validated by ci/validate_static.py)"
  fi
  local stage2_overlay="incomplete (run validate job)"
  local stage2_proxy="$REPO_ROOT/recovery/root/vendor/bin/sprdstorageproxyd"
  local stage2_rc="$REPO_ROOT/recovery/root/vendor/etc/init/storageproxyd_recovery.rc"
  local stage2_helper="$REPO_ROOT/recovery/root/system/bin/rmx3834-prodnv-setup.sh"
  local stage2_board="$REPO_ROOT/recovery/root/init.recovery.ums9230_hulk.rc"
  local stage2_common="$REPO_ROOT/recovery/root/init.recovery.common.rc"
  local stage2_libbase="$REPO_ROOT/recovery/root/system/lib64/prodproxy/libbase.so"
  local stage2_legacy_prodproxy="$REPO_ROOT/recovery/root/vendor/lib64/prodproxy"
  if [ -f "$stage2_proxy" ] \
    && [ -f "$stage2_libbase" ] \
    && [ ! -e "$stage2_legacy_prodproxy" ] \
    && [ ! -L "$stage2_legacy_prodproxy" ] \
    && [ -f "$stage2_rc" ] \
    && [ -f "$stage2_helper" ] \
    && grep -qF 'service vendor.prodproxy /vendor/bin/sprdstorageproxyd -f prodnv -d /dev/trusty-ipc-dev0 -p /mnt/vendor/productinfo/sprd_ss' "$stage2_rc" \
    && grep -qF 'setenv LD_LIBRARY_PATH /system/lib64/prodproxy:/vendor/lib64:/vendor/lib64/hw:/system/lib64' "$stage2_rc" \
    && grep -qF 'service vendor.sprdstorage-setup /system/bin/rmx3834-prodnv-setup.sh' "$stage2_rc" \
    && grep -Eq '^[[:space:]]*disabled[[:space:]]*$' "$stage2_rc" \
    && grep -Eq '^[[:space:]]*oneshot[[:space:]]*$' "$stage2_rc" \
    && grep -Eq '^[[:space:]]*seclabel[[:space:]]+u:r:recovery:s0[[:space:]]*$' "$stage2_rc" \
    && grep -qF 'start vendor.sprdstorage-setup' "$stage2_board" \
    && ! grep -Eq 'mkdir[[:space:]]+/mnt/vendor/productinfo' "$stage2_common"; then
    stage2_overlay="present (validated by ci/validate_static.py)"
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
    echo "torch_flashlight_patch: ${flashlight_patch}"
    echo "torch_protocol: on=0x0012\\n off=0x0013\\n state=of_flash_on (path_two generic LED unchanged)"
    echo "run11_vintf_selinux_ueventd_overlay: ${run11_overlay}"
    echo "run12_linkerconfig_env_selinux_boot_overlay: ${run12_overlay}"
    echo "run14_patchlevel_prop_override: present (validated by ci/validate_static.py)"
    echo "run14_patchlevel_prop_override_verify: ${RUN14_RESULT}"
    echo "run15_boot_hal_overlay: ${run15_overlay}"
    echo "run15_boot_hal_compat_verify: ${RUN15_RESULT}"
    echo "run16_boot_hal_provider: ${run16_overlay}"
    echo "run16_boot_hal_verify: ${RUN16_RESULT}"
    echo "stage1_gatekeeper_tam_closure: ${stage1_overlay}"
    echo "stage1_gatekeeper_tam_verify: ${STAGE1_RESULT}"
    echo "stage1_expected_tsupplicant_logs: fopen (/vendor/firmware/gatekeeper.elf) success!; fize_sizse is 90448; no TIPC err=110"
    echo "stage1_pre_pin_gate: adb -s YOUR_DEVICE_SERIAL shell \"ps -A | grep -iE 'tsupp|storageproxy|gatekeeper|hwservicemanager'\""
    echo "stage2_prodnv_storage_proxy: ${stage2_overlay}"
    echo "stage2_prodnv_storage_proxy_verify: ${STAGE2_RESULT}"
    echo "stage2_pre_pin_gate: two stable ps reads (hwservicemanager, tsupplicant, gatekeeper HAL, vendor.prodproxy unchanged PIDs) + no CANNOT LINK in logcat/linker and stable running vendor.prodproxy + /mnt/vendor real prodNV mount and existing /mnt/vendor/productinfo/sprd_ss + stable vendor.prodproxy /proc/<pid>/maps mapping rootfs /system/lib64/prodproxy/libbase.so with no /vendor/lib64/prodproxy/libbase.so + client.tn or no TA line-330 -13 before one PIN"
    echo "stage2_libbase_maps_gate: require stable vendor.prodproxy PID /proc/<pid>/maps entry for rootfs /system/lib64/prodproxy/libbase.so (no legacy /vendor/lib64/prodproxy/libbase.so); see STAGE2_LIBBASE_MAPS_COMMAND in recovery/OVERLAY_AUDIT.md"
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
  patch_flashlight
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
    ( set -euo pipefail; verify_stage1_tsupplicant_closure )
    STAGE1_STATUS=$?
    set -e
    if [ "$STAGE1_STATUS" -eq 0 ]; then
      STAGE1_RESULT="passed (prepared stock tsupplicant, whole ASTO gatekeeper.elf, exact tsupplicant.rc and closure verified)"
    else
      STAGE1_RESULT="failed (exit ${STAGE1_STATUS})"
      echo "ERROR: Stage 1 tsupplicant/Gatekeeper closure verification failed" >&2
    fi
  else
    STAGE1_STATUS=0
    STAGE1_RESULT="skipped (build failed)"
  fi

  if [ "$BUILD_STATUS" -eq 0 ]; then
    set +e
    ( set -euo pipefail; verify_stage2_prodnv_proxy )
    STAGE2_STATUS=$?
    set -e
    if [ "$STAGE2_STATUS" -eq 0 ]; then
      STAGE2_RESULT="passed (prepared stock sprdstorageproxyd with rootfs system/lib64/prodproxy VNDK33 libbase closure, no legacy vendor prodproxy path, exact prodNV helper/rc gate, unchanged ld.config.txt/global libraries, removed rootfs fallback and board ordering verified)"
    else
      STAGE2_RESULT="failed (exit ${STAGE2_STATUS})"
      echo "ERROR: Stage 2 prodNV storage proxy verification failed" >&2
    fi
  else
    STAGE2_STATUS=0
    STAGE2_RESULT="skipped (build failed)"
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
    || [ "$STAGE1_STATUS" -ne 0 ] \
    || [ "$STAGE2_STATUS" -ne 0 ] \
    || [ "$FINALIZE_STATUS" -ne 0 ]; then
    overall=1
  fi
  if [ "$overall" -eq 0 ]; then
    echo "== Build job succeeded: OrangeFox-RMX3834-fox_12.1-run-${RUN_NUMBER}-${RUN_ATTEMPT} =="
  else
    echo "== Build job failed (build=${BUILD_STATUS}, reference_verify=${VERIFY_REF_STATUS}, diag_verify=${DIAG_STATUS}, run14_verify=${RUN14_STATUS}, run15_verify=${RUN15_STATUS}, run16_verify=${RUN16_STATUS}, stage1_verify=${STAGE1_STATUS}, stage2_verify=${STAGE2_STATUS}, finalize=${FINALIZE_STATUS}) ==" >&2
  fi
  exit "$overall"
}

main "$@"
