#!/system/bin/sh
# RMX3834 recovery prodNV gate for the stock Trusty storage proxy.
#
# Runs as the disabled root oneshot service vendor.sprdstorage-setup after
# the core/hal/early_hal classes have started.  It mounts the real prodNV
# partition (/dev/block/by-name/prodnv -> /dev/block/mmcblk0p1, ext4) at
# /mnt/vendor, verifies the existing /mnt/vendor/productinfo/sprd_ss
# directory on that mount, waits for /dev/trusty-ipc-dev0, and starts only
# vendor.prodproxy.  It never creates productinfo/sprd_ss or any fallback
# directory, and it never starts or stops tsupplicant or gatekeeper.
#
# Exit codes:
#   0  real prodNV verified and vendor.prodproxy start requested
#   1  mount or prodNV content verification failed; proxy not started

PATH=${PATH:-/sbin:/system/bin:/vendor/bin}
export PATH

TAG=rmx3834-prodnv-setup
MOUNT_POINT=/mnt/vendor
BLOCK_DEV=/dev/block/by-name/prodnv
EXPECTED_REAL=/dev/block/mmcblk0p1
MOUNT_OPTS=noatime,nosuid,nodev,nomblk_io_submit,noauto_da_alloc
PRODUCTINFO_DIR=/mnt/vendor/productinfo
SS_DIR=/mnt/vendor/productinfo/sprd_ss
TRUSTY_DEV=/dev/trusty-ipc-dev0
MOUNT_ATTEMPTS=10
TRUSTY_WAIT_SECONDS=15

say() {
    printf '%s: %s\n' "$TAG" "$*"
    if command -v log >/dev/null 2>&1; then
        log -t "$TAG" "$*" 2>/dev/null || true
    fi
}

fail() {
    say "ERROR: $*"
    exit 1
}

wait_for_path() {
    path=$1
    timeout=$2
    elapsed=0
    while [ ! -e "$path" ]; do
        [ "$elapsed" -lt "$timeout" ] || return 1
        sleep 1
        elapsed=$((elapsed + 1))
    done
    return 0
}

read_mount() {
    mount_source=
    mount_fstype=
    while read -r src dst fstype rest; do
        if [ "$dst" = "$MOUNT_POINT" ]; then
            mount_source=$src
            mount_fstype=$fstype
        fi
    done < /proc/mounts
}

verify_mount() {
    read_mount
    [ -n "$mount_source" ] || return 1
    [ "$mount_fstype" = "ext4" ] || return 1
    mount_real=$(realpath "$mount_source" 2>/dev/null) || return 1
    [ "$mount_real" = "$EXPECTED_REAL" ] || return 1
    mountpoint -q "$MOUNT_POINT" || return 1
    return 0
}

mkdir -p "$MOUNT_POINT" || fail "cannot create mount point $MOUNT_POINT"
wait_for_path "$BLOCK_DEV" 15 || fail "missing block device $BLOCK_DEV"
block_real=$(realpath "$BLOCK_DEV" 2>/dev/null) || fail "cannot resolve $BLOCK_DEV"
[ "$block_real" = "$EXPECTED_REAL" ] || fail "unexpected $BLOCK_DEV target $block_real (expected $EXPECTED_REAL)"

read_mount
if [ -n "$mount_source" ]; then
    verify_mount || fail "$MOUNT_POINT already mounted with unexpected source/fstype (source=${mount_source} fstype=${mount_fstype})"
    say "prodNV already mounted at $MOUNT_POINT ($EXPECTED_REAL, ext4)"
else
    attempt=1
    mounted=0
    while [ "$attempt" -le "$MOUNT_ATTEMPTS" ]; do
        if mount -t ext4 -o "$MOUNT_OPTS" "$BLOCK_DEV" "$MOUNT_POINT"; then
            mounted=1
            break
        fi
        say "mount attempt $attempt/$MOUNT_ATTEMPTS failed; retrying"
        sleep 1
        read_mount
        if [ -n "$mount_source" ]; then
            mounted=1
            break
        fi
        attempt=$((attempt + 1))
    done
    [ "$mounted" -eq 1 ] || fail "failed to mount $BLOCK_DEV at $MOUNT_POINT"
    verify_mount || fail "$MOUNT_POINT mount verification failed after mount (source=${mount_source} fstype=${mount_fstype})"
    say "mounted prodNV at $MOUNT_POINT ($EXPECTED_REAL, ext4, $MOUNT_OPTS)"
fi

# Never create productinfo or sprd_ss: they must already exist on real prodNV.
if [ ! -d "$PRODUCTINFO_DIR" ] || [ ! -d "$SS_DIR" ]; then
    say "prodNV contents at $MOUNT_POINT:"
    ls -la "$MOUNT_POINT" 2>&1 | while IFS= read -r line; do
        say "  $line"
    done
    if [ -d "$PRODUCTINFO_DIR" ]; then
        ls -la "$PRODUCTINFO_DIR" 2>&1 | while IFS= read -r line; do
            say "  $line"
        done
    fi
    fail "missing $SS_DIR on mounted prodNV; refusing empty directory fallback"
fi
say "verified existing $SS_DIR on real prodNV"

wait_for_path "$TRUSTY_DEV" "$TRUSTY_WAIT_SECONDS" || fail "missing Trusty IPC device $TRUSTY_DEV"

start vendor.prodproxy || fail "init start vendor.prodproxy failed"
say "started only vendor.prodproxy"
exit 0
