#!/system/bin/sh
# RMX3834 recovery fastbootd configfs UDC bind retry helper.
#
# Run as a disabled oneshot service after OrangeFox init.rc's fastboot
# configfs action has set sys.usb.state=fastboot.  The upstream action is the
# only writer of product/config/function-link attributes; this helper only
# retries the final UDC write when that one-shot write failed during early
# musb bring-up.  It never removes links, never unbinds, and never touches a
# gadget that is already bound.
#
# Exit codes:
#   0  UDC already bound, bind succeeded, or mode no longer fastboot
#   1  gadget missing or bounded retry timed out / could not bind
#
# All log lines use tag rmx3834-usb-fastboot.

PATH=${PATH:-/sbin:/system/bin:/vendor/bin}
export PATH

TAG=rmx3834-usb-fastboot
GADGET_DIR=${RMX3834_USB_GADGET_DIR:-/config/usb_gadget/g1}
UDC_PATH=${RMX3834_USB_UDC_PATH:-/config/usb_gadget/g1/UDC}
UDC_CLASS_DIR=${RMX3834_USB_UDC_CLASS_DIR:-/sys/class/udc}
MAX_ATTEMPTS=50
INTERVAL=0.2

log_msg() {
    if command -v log >/dev/null 2>&1; then
        log -t "$TAG" "$*" 2>/dev/null && return 0
    fi
    if [ -w /dev/kmsg ]; then
        printf '%s: %s\n' "$TAG" "$*" > /dev/kmsg 2>/dev/null && return 0
    fi
    return 0
}

mode_is_fastboot() {
    [ "$(getprop sys.usb.state 2>/dev/null)" = "fastboot" ] || return 1
    [ "$(getprop sys.usb.config 2>/dev/null)" = "fastboot" ] || return 1
    [ "$(getprop sys.usb.configfs 2>/dev/null)" = "1" ] || return 1
    [ "$(getprop sys.usb.ffs.ready 2>/dev/null)" = "1" ] || return 1
    return 0
}

read_udc() {
    cat "$UDC_PATH" 2>/dev/null
}

udc_contains() {
    [ -n "$2" ] || return 1
    case "$1" in
        *"$2"*) return 0 ;;
        *) return 1 ;;
    esac
}

write_udc() {
    ( printf '%s' "$1" > "$UDC_PATH" ) 2>/dev/null
}

controller=$(getprop sys.usb.controller 2>/dev/null)

if [ ! -d "$GADGET_DIR" ] || [ ! -e "$UDC_PATH" ]; then
    log_msg "gadget missing: dir=$GADGET_DIR udc=$UDC_PATH"
    exit 1
fi

if udc_contains "$(read_udc)" "$controller"; then
    log_msg "already bound to $controller; no write"
    exit 0
fi

if ! mode_is_fastboot; then
    log_msg "skip: mode changed before bind (state=$(getprop sys.usb.state 2>/dev/null) config=$(getprop sys.usb.config 2>/dev/null) configfs=$(getprop sys.usb.configfs 2>/dev/null) ffs_ready=$(getprop sys.usb.ffs.ready 2>/dev/null))"
    exit 0
fi

attempt=1
while [ "$attempt" -le "$MAX_ATTEMPTS" ]; do
    if ! mode_is_fastboot; then
        log_msg "abort on attempt $attempt/$MAX_ATTEMPTS: mode changed (state=$(getprop sys.usb.state 2>/dev/null) config=$(getprop sys.usb.config 2>/dev/null) configfs=$(getprop sys.usb.configfs 2>/dev/null) ffs_ready=$(getprop sys.usb.ffs.ready 2>/dev/null))"
        exit 0
    fi

    controller=$(getprop sys.usb.controller 2>/dev/null)
    if [ -z "$controller" ]; then
        log_msg "attempt $attempt/$MAX_ATTEMPTS: sys.usb.controller empty; waiting"
    elif udc_contains "$(read_udc)" "$controller"; then
        log_msg "already bound to $controller on attempt $attempt/$MAX_ATTEMPTS; no write"
        exit 0
    elif [ ! -e "$UDC_CLASS_DIR/$controller" ]; then
        log_msg "attempt $attempt/$MAX_ATTEMPTS: controller $controller not present in $UDC_CLASS_DIR; waiting"
    else
        log_msg "attempt $attempt/$MAX_ATTEMPTS: writing $controller to UDC"
        write_udc "$controller"
        udc_now=$(read_udc)
        if udc_contains "$udc_now" "$controller"; then
            log_msg "bind succeeded on attempt $attempt/$MAX_ATTEMPTS: UDC now $controller"
            exit 0
        fi
        log_msg "attempt $attempt/$MAX_ATTEMPTS: bind write failed; UDC content now '$udc_now'"
    fi

    if [ "$attempt" -lt "$MAX_ATTEMPTS" ]; then
        sleep "$INTERVAL" 2>/dev/null || true
    fi
    attempt=$((attempt + 1))
done

log_msg "bind failed: timed out after $MAX_ATTEMPTS attempts (~10s) waiting for controller '${controller}' on $UDC_PATH"
exit 1
