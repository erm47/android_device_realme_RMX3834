#!/usr/bin/env python3
"""Verify that a requested reference vendor_boot was actually repacked.

GitLab CI runs this after the OrangeFox build when REFERENCE_VENDOR_BOOT_URL
was supplied.  It parses the built vendor_boot.img v4 header and vendor
ramdisk fragment table and writes one of these audit markers into the
artifacts directory:

  * REFERENCE_MERGE_VERIFIED.txt   non-empty PLATFORM and RECOVERY fragments
  * REFERENCE_MERGE_UNVERIFIED.txt image missing, unreadable or malformed
  * DO_NOT_FLASH_WHOLE.txt         empty PLATFORM or missing/empty RECOVERY

Exit status is non-zero for unverified or unsafe images; the caller still
collects the artifacts before failing the job.
"""

from __future__ import annotations

import argparse
import os
import struct
import sys
from typing import Optional, Sequence

MARKERS = (
    "REFERENCE_MERGE_VERIFIED.txt",
    "REFERENCE_MERGE_UNVERIFIED.txt",
    "DO_NOT_FLASH_WHOLE.txt",
)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify a requested reference vendor_boot merge in vendor_boot.img."
    )
    parser.add_argument("vendor_boot", help="path to built vendor_boot.img")
    parser.add_argument("artifacts", help="artifacts output directory")
    parser.add_argument(
        "--build-outcome",
        choices=("success", "failure"),
        default="failure",
        help="outcome of the OrangeFox build step",
    )
    args = parser.parse_args(argv)

    img_path = args.vendor_boot
    artifacts = args.artifacts
    os.makedirs(artifacts, exist_ok=True)
    type_names = {0: "NONE", 1: "PLATFORM", 2: "RECOVERY", 3: "DLKM"}

    def write_artifact(name: str, message: str) -> None:
        path = os.path.join(artifacts, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(message if message.endswith("\n") else message + "\n")

    def fail_unverified(message: str) -> None:
        write_artifact("REFERENCE_MERGE_UNVERIFIED.txt", message)
        print("ERROR: " + message)
        sys.exit(1)

    def fail_unsafe(message: str) -> None:
        write_artifact("DO_NOT_FLASH_WHOLE.txt", message)
        print("ERROR: " + message)
        sys.exit(1)

    for name in MARKERS:
        try:
            os.remove(os.path.join(artifacts, name))
        except FileNotFoundError:
            pass

    if not os.path.isfile(img_path):
        write_artifact(
            "DO_NOT_FLASH_WHOLE.txt",
            "No built vendor_boot.img was produced to verify; do not flash anything whole.",
        )
        if args.build_outcome == "success":
            print(
                "ERROR: Build step reported success, but vendor_boot.img was not "
                "produced; nothing is verified for flashing"
            )
            return 1
        print(
            "WARNING: Reference vendor_boot was supplied, but the build did not "
            "produce vendor_boot.img (build outcome: failure); see build.log"
        )
        return 0

    try:
        file_size = os.path.getsize(img_path)
        with open(img_path, "rb") as fh:
            header = fh.read(2128)
    except OSError as exc:
        fail_unverified("Could not read built vendor_boot.img: %s" % exc)

    if len(header) < 28 or header[:8] != b"VNDRBOOT":
        fail_unverified(
            "Built vendor_boot.img does not have VNDRBOOT magic; reference merge "
            "cannot be verified"
        )

    header_version, page_size, _kaddr, _raddr, vendor_ramdisk_size = (
        struct.unpack_from("<5I", header, 8)
    )
    if (
        page_size < 2048
        or page_size > 131072
        or (page_size & (page_size - 1)) != 0
    ):
        fail_unverified("Built vendor_boot.img has invalid page_size=%d" % page_size)

    entries = []
    if header_version <= 3:
        if vendor_ramdisk_size:
            entries.append(
                {"type": 1, "size": vendor_ramdisk_size, "name": "vendor_ramdisk"}
            )
    else:
        if len(header) < 2128:
            fail_unverified("Built vendor_boot.img has a truncated v4 header")
        header_size, dtb_size = struct.unpack_from("<II", header, 2096)
        table_size, entry_num, entry_size, _bootconfig_size = struct.unpack_from(
            "<4I", header, 2112
        )
        if header_size < 2128 or entry_num == 0 or entry_num > 64 or entry_size < 108:
            fail_unverified(
                "Built vendor_boot.img has invalid v4 header/table geometry"
            )
        if table_size < entry_num * entry_size:
            fail_unverified(
                "Built vendor_boot.img vendor ramdisk table size is inconsistent"
            )
        pages = lambda n: (n + page_size - 1) // page_size
        table_offset = page_size * (
            pages(header_size) + pages(vendor_ramdisk_size) + pages(dtb_size)
        )
        if table_offset + entry_num * entry_size > file_size:
            fail_unverified(
                "Built vendor_boot.img vendor ramdisk table extends past end of file"
            )
        try:
            with open(img_path, "rb") as fh:
                fh.seek(table_offset)
                for _idx in range(entry_num):
                    raw = fh.read(entry_size)
                    if len(raw) != entry_size:
                        fail_unverified(
                            "Built vendor_boot.img vendor ramdisk table entry is truncated"
                        )
                    ramdisk_size, ramdisk_offset, ramdisk_type = struct.unpack_from(
                        "<III", raw, 0
                    )
                    if ramdisk_offset + ramdisk_size > vendor_ramdisk_size:
                        fail_unverified(
                            "Built vendor_boot.img vendor ramdisk fragment exceeds "
                            "total ramdisk size"
                        )
                    name = raw[12:44].split(b"\0", 1)[0].decode("utf-8", "replace")
                    entries.append(
                        {
                            "type": ramdisk_type,
                            "size": ramdisk_size,
                            "offset": ramdisk_offset,
                            "name": name,
                        }
                    )
        except OSError as exc:
            fail_unverified(
                "Could not read built vendor_boot.img fragment table: %s" % exc
            )

    if not entries:
        fail_unverified(
            "Could not parse any vendor ramdisk fragments from vendor_boot.img"
        )

    summary = [
        "header_version=%s page_size=%s vendor_ramdisk_size=%s"
        % (header_version, page_size, vendor_ramdisk_size)
    ]
    for idx, entry in enumerate(entries):
        summary.append(
            "fragment[%d] type=%s(%d) size=%d offset=%d name=%r"
            % (
                idx,
                type_names.get(entry["type"], "UNKNOWN"),
                entry["type"],
                entry["size"],
                entry.get("offset", 0),
                entry["name"],
            )
        )
    print("Parsed vendor_boot.img: " + "; ".join(summary))

    platform_sizes = [e["size"] for e in entries if e["type"] == 1]
    recovery_sizes = [e["size"] for e in entries if e["type"] == 2]
    if not platform_sizes:
        fail_unsafe(
            "Built vendor_boot.img has no PLATFORM vendor ramdisk fragment "
            "(entries: %s); do not flash whole." % "; ".join(summary[1:])
        )
    if max(platform_sizes) <= 4:
        fail_unsafe(
            "Reference vendor_boot was requested, but vendor_boot.img still has "
            "an empty PLATFORM fragment (max size=%d bytes). "
            "OrangeFox process_reference_vendor_boot_image() only replaces an "
            "existing recovery cpio and silently skips repacking when the stock "
            "reference has no recovery fragment (stock RMX3834 vendor_boot_a/b "
            "have only PLATFORM). The resulting image is NOT safe to flash whole. "
            "See README.md." % max(platform_sizes)
        )
    if not recovery_sizes or max(recovery_sizes) <= 4:
        fail_unsafe(
            "Built vendor_boot.img has no non-empty RECOVERY vendor ramdisk "
            "fragment (recovery sizes=%r); do not flash whole."
            % (recovery_sizes,)
        )

    message = (
        "Reference merge check passed: PLATFORM ramdisk size=%d bytes, "
        "RECOVERY ramdisk size=%d bytes"
        % (max(platform_sizes), max(recovery_sizes))
    )
    write_artifact("REFERENCE_MERGE_VERIFIED.txt", message)
    print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
