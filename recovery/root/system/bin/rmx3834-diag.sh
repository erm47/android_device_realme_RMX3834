#!/system/bin/sh
# RMX3834 Run-8 early persistent recovery diagnostics.
#
# Streams hard-bounded text snapshots directly to the raw misc block device.
# No files are created and /tmp is not required (only tailed if present).
#
# Raw misc layout contract (1 MiB partition; stock data lives only at 0x800
# and 0x8000 and is never written; nothing below 0x20000 is ever touched):
#   slot0 0x20000 (seek  32) 128 KiB  kind=boot      seq=0 fixed, once
#   slot1 0x40000 (seek  64) 128 KiB  kind=heartbeat odd  seq 1,3,5,7,9,11
#   slot2 0x60000 (seek  96) 128 KiB  kind=heartbeat even seq 2,4,6,8,10,12
#   slot3 0x80000 (seek 128) 128 KiB  kind=klog      seq=0 oldest dmesg
#   slot4 0xA0000 (seek 160) 128 KiB  kind=adbd      seq=0 early adbd state
#   slot5 0xC0000 (seek 192) 128 KiB  kind=adbd-late seq=0 ~20 s adbd state
#   slot6 0xE0000 (seek 224) 128 KiB  kind=adbd-late seq=1 ~90 s adbd state
# Every snapshot is piped through "head -c 131072" before
# dd of=$MISC bs=4096 seek=offset/4096 conv=notrunc,fsync, and per-section
# caps sum safely below 131072 so RMX3834_DIAG_END always fits.

PATH=/system/bin:/sbin:/vendor/bin
export PATH

MISC=""
OFFSET_BOOT=131072       # 0x20000
OFFSET_HB1=262144        # 0x40000
OFFSET_HB2=393216        # 0x60000
OFFSET_KLOG=524288       # 0x80000
OFFSET_ADBD=655360       # 0xA0000
OFFSET_ADBD_LATE0=786432 # 0xC0000
OFFSET_ADBD_LATE1=917504 # 0xE0000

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

# Targeted dmesg filter: keep adbd/init-service/USB/functionfs/gadget/UDC/
# configfs and related AVC/denial/fault lines; drop known idle noise, own
# command comms and keystore2 init chatter.
dmesg_target_filter() {
  grep -E 'adbd|ffs|functionfs|musb|gadget|udc|configfs|/dev/usb-ffs|init: |avc: denied.*(adbd|usb|ffs|functionfs|configfs)|panic|oops|BUG|Call trace' |
    grep -E -v 'sm_work: idle state|waiting musb udc start|keystore2|comm="(getprop|find|cat|ls|ps|dmesg|logcat|sh)"|comm=(getprop|find|cat|ls|ps|dmesg|logcat|sh)( |$)'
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
    cap=8192
  else
    cap=1024
  fi
  printf '\n=== getprop selected ===\n'
  getprop 2>&1 | grep -E '^\[(sys\.usb\.|service\.adb\.|ro\.adb\.|ro\.debuggable|ro\.bootmode|persist\.sys\.usb\.|init\.svc|ro\.boot\.slot_suffix|ro\.hardware|ro\.serialno|ro\.build\.fingerprint)' | head -c "$cap"
  printf '\n'
}

show_getprop_full() {
  printf '\n=== getprop full ===\n'
  getprop 2>&1 | head -c 32768
  printf '\n'
}

show_getprop_targeted() {
  printf '\n=== getprop targeted ===\n'
  getprop 2>&1 | grep -E '^\[(sys\.usb\.|service\.adb\.|ro\.adb\.|ro\.debuggable|ro\.bootmode|persist\.sys\.usb\.|init\.svc|ro\.boot\.slot_suffix|ro\.hardware|ro\.serialno|ro\.build\.fingerprint)' | head -c 8192
  printf '\n'
}

show_mounts() {
  if [ "$1" = boot ]; then cap=4096; else cap=300; fi
  printf '\n=== /proc/mounts ===\n'
  cat /proc/mounts 2>&1 | head -c "$cap"
  printf '\n'
}

show_ps() {
  case "$1" in
    boot|adbd) cap=8192 ;;
    *) cap=1024 ;;
  esac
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
  printf 'selected: %s\n' "$MISC"
  ls -l /dev/block/by-name/misc 2>&1 | head -c "$c_misc"
  printf '\n=== /dev/usb-ffs ===\n'
  ls -l /dev/usb-ffs /dev/usb-ffs/adb /dev/usb-ffs/fastboot 2>&1 | head -c "$c_ffs"
  printf '\n'
}

show_usb() {
  case "$1" in
    boot)
      c_udc_ls=1024
      c_attr=128
      c_gattr=256
      c_ls=1536
      c_ffs=1024
      c_legacy=256
      ;;
    adbd)
      c_udc_ls=512
      c_attr=64
      c_gattr=96
      c_ls=1024
      c_ffs=512
      c_legacy=128
      ;;
    *)
      c_udc_ls=192
      c_attr=48
      c_gattr=64
      c_ls=384
      c_ffs=256
      c_legacy=96
      ;;
  esac
  printf '\n=== /sys/class/udc ===\n'
  ls -l /sys/class/udc 2>&1 | head -c "$c_udc_ls"
  printf '\n'
  for u in /sys/class/udc/*; do
    [ -d "$u" ] || continue
    for attr in state function current_speed; do
      printf '%s/%s: ' "$u" "$attr"
      cat "$u/$attr" 2>&1 | head -c "$c_attr"
      printf '\n'
    done
  done
  printf '\n=== /config/usb_gadget/g1/UDC ===\n'
  if [ -e /config/usb_gadget/g1/UDC ]; then
    cat /config/usb_gadget/g1/UDC 2>&1 | head -c "$c_gattr"
    printf '\n'
  else
    printf 'absent\n'
  fi
  printf '\n=== ls -l /config/usb_gadget/g1 ===\n'
  ls -l /config/usb_gadget/g1 2>&1 | head -c "$c_ls"
  printf '\n'
  printf '\n=== ls -l /config/usb_gadget/g1/functions ===\n'
  ls -l /config/usb_gadget/g1/functions 2>&1 | head -c "$c_ls"
  printf '\n'
  printf '\n=== ls -l /config/usb_gadget/g1/configs/b.1 ===\n'
  ls -l /config/usb_gadget/g1/configs/b.1 2>&1 | head -c "$c_ls"
  printf '\n'
  printf '\n=== /dev/usb-ffs ===\n'
  ls -l /dev/usb-ffs /dev/usb-ffs/adb /dev/usb-ffs/fastboot 2>&1 | head -c "$c_ffs"
  printf '\n'
  if [ -e /sys/class/android_usb/android0/state ]; then
    printf '\n=== /sys/class/android_usb/android0/state ===\n'
    cat /sys/class/android_usb/android0/state 2>&1 | head -c "$c_legacy"
    printf '\n'
  fi
}

show_klog() {
  printf '\n=== dmesg oldest 120000 bytes ===\n'
  dmesg 2>&1 | head -c 120000
  printf '\n'
}

show_dmesg() {
  if [ "$1" = boot ]; then cap=65536; else cap=16384; fi
  printf '\n=== dmesg tail ===\n'
  dmesg 2>&1 | tail -c "$cap"
  printf '\n'
}

show_dmesg_grep() {
  case "$1" in
    boot) cap=6144 ;;
    adbd) cap=16384 ;;
    *) cap=1024 ;;
  esac
  printf '\n=== dmesg targeted grep (%s) ===\n' "$1"
  dmesg 2>&1 | dmesg_target_filter | tail -c "$cap"
  printf '\n'
}

show_logcat() {
  printf '\n=== logcat main threadtime ===\n'
  if command -v logcat >/dev/null 2>&1; then
    timeout 5 logcat -d -v threadtime 2>&1 | head -c 32768
  else
    printf 'logcat unavailable\n'
  fi
  printf '\n'
  printf '\n=== logcat crash threadtime ===\n'
  if command -v logcat >/dev/null 2>&1; then
    timeout 5 logcat -d -b crash -v threadtime 2>&1 | head -c 8192
  else
    printf 'logcat unavailable\n'
  fi
  printf '\n'
}

show_adbd_proc() {
  adbd_svc=$(getprop init.svc.adbd 2>&1 | head -c 128 | tr -d '\r\n')
  adbd_pid_raw=$(getprop init.svc_debug_pid.adbd 2>&1 | head -c 128 | tr -d ' \r\n')
  printf '\n=== adbd process ===\n'
  printf 'init.svc.adbd: %s\n' "$adbd_svc"
  printf 'init.svc_debug_pid.adbd: %s\n' "$adbd_pid_raw"
  case "$adbd_pid_raw" in
    ''|*[!0-9]*) adbd_pid="" ;;
    *) adbd_pid=$adbd_pid_raw ;;
  esac
  if [ -n "$adbd_pid" ] && [ -d "/proc/$adbd_pid" ]; then
    printf 'adbd pid: %s (present)\n' "$adbd_pid"
    printf '\n--- /proc/%s/status ---\n' "$adbd_pid"
    cat "/proc/$adbd_pid/status" 2>&1 | head -c 2048
    printf '\n--- /proc/%s/comm ---\n' "$adbd_pid"
    cat "/proc/$adbd_pid/comm" 2>&1 | head -c 128
    printf '\n--- /proc/%s/wchan ---\n' "$adbd_pid"
    cat "/proc/$adbd_pid/wchan" 2>&1 | head -c 64
    printf '\n--- /proc/%s/cmdline ---\n' "$adbd_pid"
    tr '\000' ' ' < "/proc/$adbd_pid/cmdline" 2>&1 | head -c 256
    printf '\n--- ls -l /proc/%s/fd ---\n' "$adbd_pid"
    ls -l "/proc/$adbd_pid/fd" 2>&1 | head -c 4096
    printf '\n'
  else
    printf 'adbd pid: missing/dead (raw: %s)\n' "$adbd_pid_raw"
  fi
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
  case "$kind" in
    klog)
      emit 120400 show_klog
      ;;
    adbd|adbd-late)
      emit 16512 show_dmesg_grep adbd
      emit 41100 show_logcat
      emit 32900 show_getprop_full
      emit 8300 show_getprop_targeted
      emit 7200 show_adbd_proc
      emit 8240 show_ps adbd
      emit 5632 show_usb adbd
      ;;
    boot)
      emit 6144 show_proc boot
      emit 8300 show_props boot
      emit 4224 show_mounts boot
      emit 8240 show_ps boot
      emit 6272 show_modules boot
      emit 2048 show_nodes boot
      emit 10240 show_usb boot
      emit 65584 show_dmesg boot
      emit 6240 show_dmesg_grep boot
      ;;
    *)
      emit 1536 show_proc heartbeat
      emit 1088 show_props heartbeat
      emit 448 show_mounts heartbeat
      emit 1088 show_ps heartbeat
      emit 512 show_modules heartbeat
      emit 448 show_nodes heartbeat
      emit 2560 show_usb heartbeat
      emit 16464 show_dmesg heartbeat
      emit 1088 show_dmesg_grep heartbeat
      emit 16480 show_recovery_log
      ;;
  esac
  printf 'RMX3834_DIAG_END kind=%s seq=%s uptime=%s\n' "$kind" "$seq" "$uptime"
}

write_snapshot() {
  w_kind=$1
  w_seq=$2
  w_offset=$3
  snapshot "$w_kind" "$w_seq" | head -c 131072 | dd of="$MISC" bs=4096 seek=$((w_offset / 4096)) conv=notrunc,fsync 2>/dev/null
}

# Locate misc (waiting up to ~15 s for ueventd/device nodes during early init).
wait_misc || exit 0

# Slot 3 first: earliest full dmesg ring; then slot 4 early adbd; then slot 0
# fixed boot snapshot. Dedicated slots preserve early evidence.
write_snapshot klog 0 "$OFFSET_KLOG"
write_snapshot adbd 0 "$OFFSET_ADBD"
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

# Slot 5: second adbd snapshot after heartbeat 6 (~20 s).
write_snapshot adbd-late 0 "$OFFSET_ADBD_LATE0"

sleep 10
write_snapshot heartbeat 7 "$OFFSET_HB1"
sleep 15
write_snapshot heartbeat 8 "$OFFSET_HB2"
sleep 15
write_snapshot heartbeat 9 "$OFFSET_HB1"
sleep 30
write_snapshot heartbeat 10 "$OFFSET_HB2"

# Slot 6: third adbd snapshot after heartbeat 10 (~90 s).
write_snapshot adbd-late 1 "$OFFSET_ADBD_LATE1"

sleep 30
write_snapshot heartbeat 11 "$OFFSET_HB1"
sleep 60
write_snapshot heartbeat 12 "$OFFSET_HB2"
exit 0
