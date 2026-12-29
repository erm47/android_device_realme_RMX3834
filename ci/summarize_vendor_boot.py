#!/usr/bin/env python3
"""Write vendor_boot_header_summary.txt for built RMX3834 images.

Inspects out/target/product/RMX3834/vendor_boot.img and any OrangeFox*.img
files, printing header, cmdline, ignore_loglevel and v4 fragment table data to
stdout and to <artifacts>/vendor_boot_header_summary.txt.
"""

from __future__ import annotations

import argparse
import glob
import os
import struct
import sys
from typing import Optional, Sequence


def summarize(out_dir: str, artifacts_dir: str) -> str:
    os.makedirs(artifacts_dir, exist_ok=True)
    candidates = [os.path.join(out_dir, "vendor_boot.img")]
    candidates.extend(sorted(glob.glob(os.path.join(out_dir, "OrangeFox*.img"))))
    paths = []
    for candidate in candidates:
        if os.path.isfile(candidate) and candidate not in paths:
            paths.append(candidate)

    type_names = {0: "NONE", 1: "PLATFORM", 2: "RECOVERY", 3: "DLKM"}
    lines = []
    if not paths:
        lines.append("No vendor_boot.img or OrangeFox*.img found under %s" % out_dir)
    for path in paths:
        lines.append("== %s (%d bytes) ==" % (os.path.basename(path), os.path.getsize(path)))
        try:
            with open(path, "rb") as fh:
                head = fh.read(2128)
            if len(head) < 28 or head[:8] != b"VNDRBOOT":
                lines.append("  not a VNDRBOOT image (too short or bad magic)")
                continue
            version, page_size, _kaddr, _raddr, vramdisk_size = struct.unpack_from(
                "<5I", head, 8
            )
            lines.append(
                "  header_version=%d page_size=%d vendor_ramdisk_size=%d"
                % (version, page_size, vramdisk_size)
            )
            raw_cmdline = head[28:2076]
            cmdline = raw_cmdline.split(b"\0", 1)[0].decode("utf-8", "replace")
            has_ignore_loglevel = "ignore_loglevel" in cmdline.split()
            lines.append("  cmdline=%r" % cmdline)
            lines.append(
                "  ignore_loglevel=%s"
                % ("present" if has_ignore_loglevel else "absent")
            )
            if version <= 3:
                lines.append("  legacy vendor_boot header (no v4 fragment table)")
                continue
            if len(head) < 2128 or page_size < 2048:
                lines.append("  truncated or invalid v4 header")
                continue
            header_size, dtb_size = struct.unpack_from("<II", head, 2096)
            table_size, count, entry_size, bootconfig_size = struct.unpack_from(
                "<4I", head, 2112
            )
            lines.append(
                "  header_size=%d dtb_size=%d vendor_ramdisk_table_size=%d "
                "entries=%d entry_size=%d bootconfig_size=%d"
                % (
                    header_size,
                    dtb_size,
                    table_size,
                    count,
                    entry_size,
                    bootconfig_size,
                )
            )
            if entry_size < 108 or count > 64:
                lines.append("  invalid fragment table geometry")
                continue

            def pages(n: int) -> int:
                return (n + page_size - 1) // page_size

            table_offset = page_size * (
                pages(header_size) + pages(vramdisk_size) + pages(dtb_size)
            )
            with open(path, "rb") as fh:
                fh.seek(table_offset)
                for idx in range(count):
                    raw = fh.read(entry_size)
                    if len(raw) != entry_size:
                        lines.append("  fragment[%d]: truncated table entry" % idx)
                        break
                    fsize, foff, ftype = struct.unpack_from("<III", raw, 0)
                    name = raw[12:44].split(b"\0", 1)[0].decode("utf-8", "replace")
                    lines.append(
                        "  fragment[%d]: type=%s(%d) size=%d offset=%d name=%r"
                        % (
                            idx,
                            type_names.get(ftype, "UNKNOWN"),
                            ftype,
                            fsize,
                            foff,
                            name,
                        )
                    )
        except Exception as exc:
            lines.append("  parse error: %s" % exc)

    text = "\n".join(lines)
    print(text)
    with open(
        os.path.join(artifacts_dir, "vendor_boot_header_summary.txt"),
        "w",
        encoding="utf-8",
    ) as fh:
        fh.write(text + "\n")
    return text


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Summarize RMX3834 vendor_boot.img headers and fragments."
    )
    parser.add_argument("out_dir", help="product output directory")
    parser.add_argument("artifacts_dir", help="artifacts output directory")
    args = parser.parse_args(argv)
    summarize(args.out_dir, args.artifacts_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
