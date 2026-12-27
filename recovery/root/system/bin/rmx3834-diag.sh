#!/system/bin/sh
# RMX3834 Run-7 early persistent recovery diagnostics.
#
# Streams bounded text snapshots directly to the raw misc block device.  No
# files are created, and /tmp is not required (only tailed if present at
# heartbeat time).
#
# Raw misc layout contract (1 MiB partition; stock data lives only at 0x800
# and 0x8000 and is never touched):
#   slot 0: 0x20000 (128 KiB) fixed boot snapshot, written once
#   slot 1: 0x40000 (128 KiB) heartbeat ring slot (odd heartbeats)
#   slot 2: 0x60000 (128 KiB) heartbeat ring slot (even heartbeats)
# All writes are block-aligned 4 KiB dd writes with conv=notrunc,fsync.

PATH=/system/bin:/sbin:/vendor/bin
export PATH

MISC=""
OFFSET_BOOT=131072   # 0x20000
OFFSET_HB1=262144    # 0x40000
OFFSET_HB2=393216    # 0x60000

find_misc() {
  for dev in /dev/block/by-name/misc \
      /dev/block/platform/*/by-name/misc \
      /dev/block/bootdevice/by-name/misc; do
    if [ -e "$dev" ]; then
      printf '%s\n' "$dev"
      return 0
    fi
  done
  for uevent in /sys/class/block/*/uevent; do
    [ -r "$uevent" ] || continue
    if grep -q '^PARTNAME=misc$' "$uevent" 2>/dev/null; then
      name=${uevent%/uevent}
      name=${name##*/}
      dev="/dev/block/$name"
      if [ -e "$dev" ]; then
        printf '%s\n' "$dev"
        return 0
      fi
    fi
  done
  return 1
}

wait_misc() {
  tries=0
  while [ "$tries" -lt 15 ]; do
    MISC=$(find_misc)
    if [ -n "$MISC" ]; then
      return 0
    fi
    sleep 1
    tries=$((tries + 1))
  done
  MISC=$(find_misc)
  [ -n "$MISC" ]
}

get_uptime() {
  if [ -r /proc/uptime ]; then
    u=$(cut -d' ' -f1 /proc/uptime 2>&1 | head -c 48 | tr -d ' \r\n')
  else
    u=unavailable
  fi
  [ -n "$u" ] || u=unknown
  printf '%s' "$u"
}

get_date() {
  d=$(date 2>&1 | head -c 64 | tr '\n\r' '  ')
  printf '%s' "$d"
}

get_boot_id() {
  if [ -r /proc/sys/kernel/random/boot_id ]; then
    b=$(cat /proc/sys/kernel/random/boot_id 2>&1 | head -c 64 | tr -d ' \r\n')
  else
    b=unavailable
  fi
  [ -n "$b" ] || b=unknown
  printf '%s' "$b"
}

show_proc() {
  if [ "$1" = boot ]; then
    c_cmd=1024
    c_bootconfig=2048
    c_bootargs=1024
    c_version=512
    c_printk=128
    c_load=128
    c_enforce=128
  else
    c_cmd=192
    c_bootconfig=384
    c_bootargs=160
    c_version=96
    c_printk=32
    c_load=32
    c_enforce=32
  fi
  printf '\n=== /proc/cmdline ===\n'
  cat /proc/cmdline 2>&1 | head -c "$c_cmd"
  printf '\n=== /proc/bootconfig ===\n'
  cat /proc/bootconfig 2>&1 | head -c "$c_bootconfig"
  printf '\n=== /proc/device-tree/chosen/bootargs ===\n'
  cat /proc/device-tree/chosen/bootargs 2>&1 | tr -d '\000' | head -c "$c_bootargs"
  printf '\n=== /proc/version ===\n'
  cat /proc/version 2>&1 | head -c "$c_version"
  printf '\n=== /proc/sys/kernel/printk ===\n'
  cat /proc/sys/kernel/printk 2>&1 | head -c "$c_printk"
  printf '\n=== /proc/loadavg ===\n'
  cat /proc/loadavg 2>&1 | head -c "$c_load"
  printf '\n=== getenforce ===\n'
  getenforce 2>&1 | head -c "$c_enforce"
  printf '\n'
}

show_props() {
  if [ "$1" = boot ]; then
    cap=6000
  else
    cap=900
  fi
  printf '\n=== getprop selected ===\n'
  getprop 2>&1 | grep -E '^(sys\.usb\.(config|configfs|state|controller|ffs\.ready)|service\.adb\.root|ro\.adb\.secure|ro\.debuggable|ro\.hardware|ro\.bootmode|ro\.boot\.slot_suffix|ro\.serialno|sys\.boot_completed)=|^(init\.svc\.|ro\.boot\.)|^[^=]*$' 2>&1 | head -c "$cap"
  printf '\n'
}

show_mounts() {
  if [ "$1" = boot ]; then cap=4096; else cap=300; fi
  printf '\n=== /proc/mounts ===\n'
  cat /proc/mounts 2>&1 | head -c "$cap"
  printf '\n'
}

show_ps() {
  if [ "$1" = boot ]; then cap=4096; else cap=300; fi
  printf '\n=== ps -A ===\n'
  ps -A 2>&1 | head -c "$cap"
  printf '\n'
}

show_modules() {
  if [ "$1" = boot ]; then cap=6144; else cap=384; fi
  printf '\n=== lsmod ===\n'
  if command -v lsmod >/dev/null 2>&1; then
    lsmod 2>&1 | head -c "$cap"
  else
    cat /proc/modules 2>&1 | head -c "$cap"
  fi
  printf '\n'
}

show_nodes() {
  if [ "$1" = boot ]; then
    c_misc=512
    c_ffs=1024
  else
    c_misc=96
    c_ffs=128
  fi
  printf '\n=== misc device ===\n'
  printf 'selected=%s\n' "$MISC"
  ls -l /dev/block/by-name/misc 2>&1 | head -c "$c_misc"
  printf '\n=== /dev/usb-ffs ===\n'
  ls -l /dev/usb-ffs /dev/usb-ffs/adb /dev/usb-ffs/fastboot 2>&1 | head -c "$c_ffs"
  printf '\n'
}

show_usb() {
  if [ "$1" = boot ]; then
    c_udc_ls=1024
    c_attr=256
    c_find=6144
    c_gattr=256
    c_legacy=1024
  else
    c_udc_ls=96
    c_attr=64
    c_find=320
    c_gattr=96
    c_legacy=96
  fi
  printf '\n=== /sys/class/udc ===\n'
  ls -l /sys/class/udc 2>&1 | head -c "$c_udc_ls"
  printf '\n'
  for u in /sys/class/udc/*; do
    [ -d "$u" ] || continue
    for attr in state function current_speed soft_connect; do
      printf '%s/%s: ' "$u" "$attr"
      cat "$u/$attr" 2>&1 | head -c "$c_attr"
      printf '\n'
    done
  done
  printf '\n=== /config/usb_gadget/g1 ===\n'
  if [ -d /config/usb_gadget/g1 ]; then
    find /config/usb_gadget/g1 -maxdepth 4 -print 2>&1 | head -c "$c_find"
    printf '\n/config/usb_gadget/g1/UDC: '
    if [ -e /config/usb_gadget/g1/UDC ]; then
      cat /config/usb_gadget/g1/UDC 2>&1 | head -c "$c_gattr"
    else
      printf 'absent'
    fi
    printf '\n/config/usb_gadget/g1/state: '
    if [ -e /config/usb_gadget/g1/state ]; then
      cat /config/usb_gadget/g1/state 2>&1 | head -c "$c_gattr"
    else
      printf 'absent'
    fi
    printf '\n'
  else
    printf '/config/usb_gadget/g1 not present\n'
  fi
  printf '\n=== /sys/class/android_usb ===\n'
  ls -l /sys/class/android_usb 2>&1 | head -c "$c_legacy"
  printf '\n'
}

show_dmesg() {
  if [ "$1" = boot ]; then cap=65536; else cap=16384; fi
  printf '\n=== dmesg tail ===\n'
  dmesg 2>&1 | tail -c "$cap"
  printf '\n'
}

show_dmesg_grep() {
  if [ "$1" = boot ]; then cap=6144; else cap=512; fi
  printf '\n=== dmesg targeted grep tail ===\n'
  dmesg 2>&1 | grep -E 'usb|musb|udc|ffs|configfs|selinux|avc|denied|panic|oops|BUG|Call trace|init' 2>&1 | tail -c "$cap"
  printf '\n'
}

show_recovery_log() {
  printf '\n=== /tmp/recovery.log tail ===\n'
  if [ -r /tmp/recovery.log ]; then
    tail -c 16384 /tmp/recovery.log 2>&1
  else
    printf '/tmp/recovery.log not present or unreadable\n'
  fi
  printf '\n'
}

emit() {
  limit=$1
  shift
  "$@" 2>&1 | head -c "$limit"
  printf '\n'
}

snapshot() {
  kind=$1
  seq=$2
  uptime=$(get_uptime)
  datetime=$(get_date)
  boot_id=$(get_boot_id)
  printf 'RMX3834_DIAG_BEGIN kind=%s seq=%s uptime=%s\n' "$kind" "$seq" "$uptime"
  printf 'kind=%s\nseq=%s\nuptime=%s\ndate=%s\nboot_id=%s\n' \
    "$kind" "$seq" "$uptime" "$datetime" "$boot_id"
  if [ "$kind" = boot ]; then
    emit 6144 show_proc boot
    emit 6400 show_props boot
    emit 4224 show_mounts boot
    emit 4224 show_ps boot
    emit 6272 show_modules boot
    emit 2048 show_nodes boot
    emit 12288 show_usb boot
    emit 65584 show_dmesg boot
    emit 6240 show_dmesg_grep boot
  else
    emit 1536 show_proc heartbeat
    emit 1024 show_props heartbeat
    emit 448 show_mounts heartbeat
    emit 448 show_ps heartbeat
    emit 512 show_modules heartbeat
    emit 448 show_nodes heartbeat
    emit 1792 show_usb heartbeat
    emit 16464 show_dmesg heartbeat
    emit 640 show_dmesg_grep heartbeat
    emit 16480 show_recovery_log
  fi
  printf 'RMX3834_DIAG_END kind=%s seq=%s uptime=%s\n' "$kind" "$seq" "$uptime"
}

write_snapshot() {
  w_kind=$1
  w_seq=$2
  w_offset=$3
  snapshot "$w_kind" "$w_seq" | dd of="$MISC" bs=4096 seek=$((w_offset / 4096)) conv=notrunc,fsync 2>/dev/null
}

# Locate misc (waiting up to ~15 s for ueventd/device nodes during early init).
wait_misc || exit 0

# Slot 0: fixed boot snapshot, written once and never overwritten.
write_snapshot boot 0 "$OFFSET_BOOT"

# Heartbeats at ~1,3,5,10,15,20,30,45,60,90,120,180 s, alternating slots.
sleep 1
write_snapshot heartbeat 1 "$OFFSET_HB1"
sleep 2
write_snapshot heartbeat 2 "$OFFSET_HB2"
sleep 2
write_snapshot heartbeat 3 "$OFFSET_HB1"
sleep 5
write_snapshot heartbeat 4 "$OFFSET_HB2"
sleep 5
write_snapshot heartbeat 5 "$OFFSET_HB1"
sleep 5
write_snapshot heartbeat 6 "$OFFSET_HB2"
sleep 10
write_snapshot heartbeat 7 "$OFFSET_HB1"
sleep 15
write_snapshot heartbeat 8 "$OFFSET_HB2"
sleep 15
write_snapshot heartbeat 9 "$OFFSET_HB1"
sleep 30
write_snapshot heartbeat 10 "$OFFSET_HB2"
sleep 30
write_snapshot heartbeat 11 "$OFFSET_HB1"
sleep 60
write_snapshot heartbeat 12 "$OFFSET_HB2"
exit 0
