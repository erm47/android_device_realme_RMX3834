#!/usr/bin/env python3
"""Decode LZ4 legacy frames (magic 0x184C2102).

The LZ4 legacy frame format is a 4-byte magic (``02 21 4c 18``) followed by
8 MiB independent LZ4 blocks, each prefixed by a little-endian 32-bit
compressed size.  A zero size word is an optional end marker; legacy files
written by LZ4 may also simply end after the last block.  There is no
checksum in the legacy format.

Two decoders are provided:

* ``ctypes``: uses ``LZ4_decompress_safe`` from ``liblz4.so.1``.  This is
  used by default when the shared library can be found (``LZ4_LEGACY_LIBLZ4``
  environment variable, ``LD_LIBRARY_PATH``, ``ctypes.util.find_library``,
  known Nix store path, and common system library directories).
* ``python``: an optimized pure-Python block decoder with a hard 8 MiB
  per-block bound and linear-time output handling (no repeated full-buffer
  copies).  It is the fallback when liblz4 is unavailable.

Both paths enforce a configurable total output cap (default 256 MiB) before
writing any block, so malformed/malicious streams cannot exhaust disk or
memory.  CLI usage:

    lz4_legacy.py decode <input> <output> [--cap BYTES] [--method auto|ctypes|python]
                         [--check] [--expected-size N] [--expected-sha256 HEX]
    lz4_legacy.py check <input> [--cap BYTES] [--method ...]

This module is Python 3.8+ compatible and has no third-party dependencies.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import glob
import hashlib
import io
import os
import struct
import sys
import tempfile
from dataclasses import dataclass
from typing import BinaryIO, Iterable, Iterator, List, Optional, Tuple

LEGACY_MAGIC = 0x184C2102
LEGACY_MAGIC_BYTES = struct.pack("<I", LEGACY_MAGIC)  # 02 21 4c 18
MAX_BLOCK_UNCOMPRESSED = 8 * 1024 * 1024
# A worst-case incompressible 8 MiB LZ4 block is slightly larger than 8 MiB
# (about 8 MiB + 8 MiB/255 + 16).  Cap absurd sizes before allocating.
MAX_BLOCK_COMPRESSED = 16 * 1024 * 1024
DEFAULT_CAP = 256 * 1024 * 1024

_KNOWN_LIBLZ4_PATHS = (
    "/nix/store/qq88z57sag8mh06fi3b2s12cbw3m3zav-lz4-1.10.0-lib/lib/liblz4.so.1",
)
_COMMON_LIBDIRS = (
    "/usr/lib/x86_64-linux-gnu",
    "/usr/lib/aarch64-linux-gnu",
    "/usr/lib/arm-linux-gnueabihf",
    "/usr/lib64",
    "/usr/lib",
    "/lib/x86_64-linux-gnu",
    "/lib/aarch64-linux-gnu",
    "/lib64",
    "/lib",
)


class Lz4Error(Exception):
    """Base class for LZ4 legacy decoding errors."""


class MalformedFrameError(Lz4Error):
    """The compressed stream is not a valid LZ4 legacy frame."""


class OutputCapError(Lz4Error):
    """Decoded output would exceed the configured cap."""


class DecompressError(Lz4Error):
    """A single LZ4 block failed to decompress."""


class LibraryNotFoundError(Lz4Error):
    """liblz4 was requested explicitly but could not be loaded."""


@dataclass
class DecodeInfo:
    blocks: int
    compressed_size: int
    output_size: int
    sha256: str
    method: str


def parse_size(text: str) -> int:
    """Parse an integer byte count with optional K/M/G (binary) suffix."""
    s = text.strip()
    if not s:
        raise ValueError("empty size")
    suffix = s[-1].lower()
    multiplier = 1
    if suffix in ("k", "m", "g"):
        multiplier = {"k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}[suffix]
        s = s[:-1]
    try:
        value = int(s, 0)
    except ValueError:
        raise ValueError("invalid size: %r" % (text,))
    if value < 0:
        raise ValueError("size must not be negative: %r" % (text,))
    return value * multiplier


_liblz4_cache: object = None  # None = not loaded yet, False = unavailable


def _candidate_liblz4_paths() -> Iterable[str]:
    env_path = os.environ.get("LZ4_LEGACY_LIBLZ4")
    if env_path:
        yield env_path
    for directory in os.environ.get("LD_LIBRARY_PATH", "").split(os.pathsep):
        if directory:
            yield os.path.join(directory, "liblz4.so.1")
            yield os.path.join(directory, "liblz4.so")
    found = ctypes.util.find_library("lz4")
    if found:
        yield found
    for path in _KNOWN_LIBLZ4_PATHS:
        yield path
    # Nix store package paths vary per derivation; find both the prompt's
    # known path and alternate ABI lib outputs (wrong-ABI libraries simply
    # fail CDLL and are skipped by load_liblz4).
    for pattern in (
        "/nix/store/*-lz4-*-lib/lib/liblz4.so.1",
        "/nix/store/*-lz4-*-lib/lib/liblz4.so",
    ):
        for path in sorted(glob.glob(pattern)):
            yield path
    for directory in _COMMON_LIBDIRS:
        yield os.path.join(directory, "liblz4.so.1")
        yield os.path.join(directory, "liblz4.so")


def load_liblz4():
    """Return a ctypes handle to liblz4, or None if unavailable."""
    global _liblz4_cache
    if _liblz4_cache is not None:
        if _liblz4_cache is False:
            return None
        return _liblz4_cache   # type: ignore[return-value]
    seen = set()
    for path in _candidate_liblz4_paths():
        if not path or path in seen:
            continue
        seen.add(path)
        try:
            lib = ctypes.CDLL(path)
            fn = lib.LZ4_decompress_safe
        except (OSError, AttributeError):
            continue
        fn.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        fn.restype = ctypes.c_int
        _liblz4_cache = lib
        return lib
    _liblz4_cache = False
    return None


def _decompress_block_python(src: bytes, max_out: int = MAX_BLOCK_UNCOMPRESSED) -> bytes:
    """Decode one LZ4 block into a fresh buffer with linear work.

    The source is a raw LZ4 block (not a frame).  Offsets are validated
    against output produced *within this block*; legacy blocks are
    independent, so references outside the block are rejected.
    """
    n = len(src)
    i = 0
    out = bytearray()
    out_extend = out.extend
    while i < n:
        token = src[i]
        i += 1
        litlen = token >> 4
        if litlen == 15:
            while True:
                if i >= n:
                    raise DecompressError("truncated literal length")
                b = src[i]
                i += 1
                litlen += b
                if b != 255:
                    break
        if litlen:
            end = i + litlen
            if end > n:
                raise DecompressError("literal run overruns compressed block")
            if len(out) + litlen > max_out:
                raise DecompressError(
                    "decompressed block exceeds %d byte legacy block limit" % max_out
                )
            out_extend(src[i:end])
            i = end
        if i >= n:
            # A block may end immediately after its final literal run.
            break
        if i + 2 > n:
            raise DecompressError("truncated match offset")
        off = src[i] | (src[i + 1] << 8)
        i += 2
        if off == 0:
            raise DecompressError("invalid zero back-reference offset")
        if off > len(out):
            raise DecompressError(
                "back-reference offset %d exceeds current block output %d" % (off, len(out))
            )
        matchlen = (token & 0x0F) + 4
        if (token & 0x0F) == 15:
            while True:
                if i >= n:
                    raise DecompressError("truncated match length")
                b = src[i]
                i += 1
                matchlen += b
                if b != 255:
                    break
        if len(out) + matchlen > max_out:
            raise DecompressError(
                "decompressed block exceeds %d byte legacy block limit" % max_out
            )
        start = len(out) - off
        if off >= matchlen:
            # Non-overlapping: slice is evaluated before extend.
            out_extend(out[start:start + matchlen])
        else:
            # Overlapping copy repeats the trailing `off` byte pattern.
            pattern = bytes(out[start:start + off])
            reps, rem = divmod(matchlen, off)
            out_extend(pattern * reps)
            if rem:
                out_extend(pattern[:rem])
        if i >= n:
            # The LZ4 block format requires the final sequence to contain
            # only literals; liblz4's safe decoder rejects this too.
            raise DecompressError(
                "LZ4 block ends with a match sequence (missing final literals)"
            )
    return bytes(out)


def _read_exact(stream: BinaryIO, size: int, what: str) -> bytes:
    chunks = []
    remaining = size
    while remaining > 0:
        chunk = stream.read(remaining)
        if not chunk:
            got = size - remaining
            raise MalformedFrameError(
                "truncated %s: expected %d bytes, got %d" % (what, size, got)
            )
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks) if len(chunks) != 1 else chunks[0]


def iter_legacy_blocks(stream: BinaryIO) -> Iterator[Tuple[int, bytes]]:
    """Yield ``(block_index, compressed_block)`` from a legacy frame stream."""
    magic = stream.read(4)
    if len(magic) != 4:
        raise MalformedFrameError(
            "truncated LZ4 legacy magic: expected 4 bytes, got %d" % len(magic)
        )
    if magic != LEGACY_MAGIC_BYTES:
        raise MalformedFrameError(
            "not an LZ4 legacy frame: magic %s (expected %s)"
            % (magic.hex(), LEGACY_MAGIC_BYTES.hex())
        )
    index = 0
    while True:
        header = stream.read(4)
        if header == b"":
            # Legacy frames written without an end mark simply end at EOF.
            return
        if len(header) != 4:
            raise MalformedFrameError(
                "truncated block size after block %d: got %d trailing byte(s)"
                % (index, len(header))
            )
        (compressed_size,) = struct.unpack("<I", header)
        if compressed_size == 0:
            trailing = stream.read()
            if trailing and any(trailing):
                raise MalformedFrameError(
                    "non-zero trailing data after zero-size legacy end marker"
                )
            return
        if compressed_size > MAX_BLOCK_COMPRESSED:
            raise MalformedFrameError(
                "block %d compressed size %d exceeds safety limit %d"
                % (index, compressed_size, MAX_BLOCK_COMPRESSED)
            )
        block = _read_exact(stream, compressed_size, "compressed block %d" % index)
        yield index, block
        index += 1


def decode_stream(
    in_stream: BinaryIO,
    out_stream: BinaryIO,
    *,
    cap: int = DEFAULT_CAP,
    method: str = "auto",
) -> DecodeInfo:
    """Decode legacy frame from ``in_stream`` to ``out_stream``.

    ``method`` is ``"auto"``, ``"ctypes"`` or ``"python"``.  Output is written
    block by block and aborts with :class:`OutputCapError` before exceeding
    ``cap`` bytes.
    """
    if cap < 0:
        raise ValueError("cap must be non-negative")
    if method not in ("auto", "ctypes", "python"):
        raise ValueError("unknown method %r" % (method,))
    lib = None
    used_method = "python"
    if method in ("auto", "ctypes"):
        lib = load_liblz4()
        if lib is not None:
            used_method = "ctypes"
        elif method == "ctypes":
            raise LibraryNotFoundError(
                "liblz4.so.1 not found (set LZ4_LEGACY_LIBLZ4 or use --method python)"
            )
    dst_buf = None
    decompress = None
    if lib is not None:
        dst_buf = ctypes.create_string_buffer(MAX_BLOCK_UNCOMPRESSED)
        decompress = lib.LZ4_decompress_safe
        dst_addr = ctypes.addressof(dst_buf)

    total = 0
    blocks = 0
    hasher = hashlib.sha256()
    for index, comp in iter_legacy_blocks(in_stream):
        if lib is not None:
            n = decompress(comp, dst_addr, len(comp), MAX_BLOCK_UNCOMPRESSED)
            if n < 0:
                raise DecompressError(
                    "liblz4 failed to decompress block %d (error %d, %d compressed bytes)"
                    % (index, n, len(comp))
                )
            if n > MAX_BLOCK_UNCOMPRESSED:
                raise DecompressError(
                    "block %d decompressed to %d bytes, exceeding legacy limit %d"
                    % (index, n, MAX_BLOCK_UNCOMPRESSED)
                )
            block = dst_buf.raw[:n]
        else:
            block = _decompress_block_python(comp, MAX_BLOCK_UNCOMPRESSED)
        if total + len(block) > cap:
            raise OutputCapError(
                "decoded output would exceed cap of %d bytes (at block %d: %d + %d)"
                % (cap, index, total, len(block))
            )
        out_stream.write(block)
        hasher.update(block)
        total += len(block)
        blocks += 1
    return DecodeInfo(
        blocks=blocks,
        compressed_size=0,
        output_size=total,
        sha256=hasher.hexdigest(),
        method=used_method,
    )


def decode_legacy(
    data: bytes,
    *,
    cap: int = DEFAULT_CAP,
    method: str = "auto",
) -> bytes:
    """Decode an in-memory LZ4 legacy frame and return the output bytes."""
    out = io.BytesIO()
    decode_stream(io.BytesIO(data), out, cap=cap, method=method)
    return out.getvalue()


def _hash_file(path: str) -> Tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
            size += len(chunk)
    return size, h.hexdigest()


def decode_file(
    input_path: str,
    output_path: str,
    *,
    cap: int = DEFAULT_CAP,
    method: str = "auto",
    expected_size: Optional[int] = None,
    expected_sha256: Optional[str] = None,
    check: bool = False,
) -> DecodeInfo:
    """Decode ``input_path`` to ``output_path`` atomically.

    On any error the temporary output is removed and any pre-existing
    ``output_path`` is left untouched.  Returns decode metadata including
    block count, output size, SHA-256 and method used.
    """
    out_dir = os.path.dirname(os.path.abspath(output_path)) or "."
    # Validate output directory early for a clearer error.
    if not os.path.isdir(out_dir):
        raise FileNotFoundError("output directory does not exist: %s" % out_dir)
    fd, temp_path = tempfile.mkstemp(prefix=".lz4_decode_", dir=out_dir)
    info = None
    try:
        info = None
        compressed_size = os.path.getsize(input_path)
        with open(input_path, "rb") as src, os.fdopen(fd, "wb") as dst:
            fd = -1
            info = decode_stream(src, dst, cap=cap, method=method)
            info.compressed_size = compressed_size
            dst.flush()
            os.fsync(dst.fileno())
        if expected_size is not None and info.output_size != expected_size:
            raise Lz4Error(
                "decoded size mismatch: got %d, expected %d"
                % (info.output_size, expected_size)
            )
        if expected_sha256 is not None:
            want = expected_sha256.strip().lower()
            if info.sha256.lower() != want:
                raise Lz4Error(
                    "decoded SHA-256 mismatch: got %s, expected %s"
                    % (info.sha256, want)
                )
        if check:
            written_size, written_sha = _hash_file(temp_path)
            if written_size != info.output_size or written_sha != info.sha256:
                raise Lz4Error(
                    "output verification failed: wrote %d/%s, expected %d/%s"
                    % (written_size, written_sha, info.output_size, info.sha256)
                )
        os.replace(temp_path, output_path)
        temp_path = None
        return info
    finally:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        if temp_path is not None:
            try:
                os.unlink(temp_path)
            except OSError:
                pass


class _NullWriter:
    def write(self, data) -> int:
        return len(data)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lz4_legacy.py",
        description="Decode/validate LZ4 legacy frames (magic 02 21 4c 18).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p):
        p.add_argument(
            "--cap",
            default=str(DEFAULT_CAP),
            help="maximum decoded bytes (default 256 MiB; K/M/G suffix allowed)",
        )
        p.add_argument(
            "--method",
            choices=("auto", "ctypes", "python"),
            default="auto",
            help="decoder implementation (default: auto)",
        )
        p.add_argument("--quiet", action="store_true", help="suppress summary output")

    p_dec = sub.add_parser("decode", help="decode input frame to output file")
    p_dec.add_argument("input", help="input .lz4 legacy frame")
    p_dec.add_argument("output", help="output decoded file")
    add_common(p_dec)
    p_dec.add_argument(
        "--check",
        action="store_true",
        help="re-read written file and verify size/SHA-256 matches decoded stream",
    )
    p_dec.add_argument("--expected-size", type=parse_size, default=None)
    p_dec.add_argument("--expected-sha256", default=None)

    p_chk = sub.add_parser("check", help="validate frame without writing output")
    p_chk.add_argument("input", help="input .lz4 legacy frame")
    add_common(p_chk)
    p_chk.add_argument("--expected-size", type=parse_size, default=None)
    p_chk.add_argument("--expected-sha256", default=None)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        cap = parse_size(str(args.cap))
        if args.command == "decode":
            info = decode_file(
                args.input,
                args.output,
                cap=cap,
                method=args.method,
                expected_size=args.expected_size,
                expected_sha256=args.expected_sha256,
                check=args.check,
            )
            if not args.quiet:
                print(
                    "decoded %d bytes in %d block(s) sha256=%s method=%s%s"
                    % (
                        info.output_size,
                        info.blocks,
                        info.sha256,
                        info.method,
                        " -> " + args.output,
                    )
                )
                if args.check:
                    print("check: written output verified")
        else:
            expected_sha = args.expected_sha256
            info = None
            with open(args.input, "rb") as src:
                info = decode_stream(src, _NullWriter(), cap=cap, method=args.method)
            info.compressed_size = os.path.getsize(args.input)
            if args.expected_size is not None and info.output_size != args.expected_size:
                raise Lz4Error(
                    "decoded size mismatch: got %d, expected %d"
                    % (info.output_size, args.expected_size)
                )
            if expected_sha is not None and info.sha256.lower() != expected_sha.strip().lower():
                raise Lz4Error(
                    "decoded SHA-256 mismatch: got %s, expected %s"
                    % (info.sha256, expected_sha.strip().lower())
                )
            if not args.quiet:
                print(
                    "ok: %d bytes in %d block(s) from %d compressed bytes sha256=%s method=%s"
                    % (
                        info.output_size,
                        info.blocks,
                        info.compressed_size,
                        info.sha256,
                        info.method,
                    )
                )
        return 0
    except (Lz4Error, OSError, ValueError) as exc:
        print("lz4_legacy: error: %s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
