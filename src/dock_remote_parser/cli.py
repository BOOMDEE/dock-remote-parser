from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import stat
import sys
import tempfile
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import fitz

HARD_MAX_INPUT_BYTES = 1024 * 1024 * 1024
HARD_MAX_PAGES = 10_000
HARD_MAX_TEXT_BYTES = 1024 * 1024
HARD_MAX_SECONDS = 600


class ParseError(Exception):
    """A safe, user-facing parser failure with no file content or path attached."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ParserLimits:
    max_input_bytes: int = HARD_MAX_INPUT_BYTES
    max_pages: int = HARD_MAX_PAGES
    max_text_bytes: int = HARD_MAX_TEXT_BYTES
    max_seconds: int = HARD_MAX_SECONDS

    def __post_init__(self) -> None:
        caps = (HARD_MAX_INPUT_BYTES, HARD_MAX_PAGES, HARD_MAX_TEXT_BYTES, HARD_MAX_SECONDS)
        values = (self.max_input_bytes, self.max_pages, self.max_text_bytes, self.max_seconds)
        if any(value <= 0 or value > cap for value, cap in zip(values, caps)):
            raise ValueError("limits must be positive and cannot exceed hard caps")


def _positive_env(name: str, default: int, hard_cap: int) -> int:
    raw = os.environ.get(name, str(default))
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ParseError("invalid_configuration") from exc
    if value <= 0 or value > hard_cap:
        raise ParseError("configuration_exceeds_hard_limit")
    return value


def limits_from_environment() -> ParserLimits:
    return ParserLimits(
        max_input_bytes=_positive_env("DOCK_PARSER_MAX_INPUT_BYTES", HARD_MAX_INPUT_BYTES, HARD_MAX_INPUT_BYTES),
        max_pages=_positive_env("DOCK_PARSER_MAX_PAGES", HARD_MAX_PAGES, HARD_MAX_PAGES),
        max_text_bytes=_positive_env("DOCK_PARSER_MAX_TEXT_BYTES", HARD_MAX_TEXT_BYTES, HARD_MAX_TEXT_BYTES),
        max_seconds=_positive_env("DOCK_PARSER_MAX_SECONDS", HARD_MAX_SECONDS, HARD_MAX_SECONDS),
    )


def _data_root(value: Path | None = None) -> Path:
    raw_root = Path(value or os.environ.get("DOCK_PARSER_DATA_DIR", "/data"))
    if raw_root.is_symlink():
        raise ParseError("data_directory_symlink_not_allowed")
    try:
        return raw_root.resolve(strict=True)
    except OSError as exc:
        raise ParseError("data_directory_unavailable") from exc


def _relative_input_parts(value: str | Path, inbox: Path) -> tuple[str, ...]:
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = inbox / candidate
    try:
        relative = candidate.absolute().relative_to(inbox.absolute())
    except ValueError as exc:
        raise ParseError("input_outside_inbox") from exc
    parts = relative.parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise ParseError("input_outside_inbox")
    if Path(parts[-1]).suffix.lower() != ".pdf":
        raise ParseError("unsupported_input")
    return parts


def _open_safe_input(value: str | Path, inbox: Path) -> tuple[int, os.stat_result]:
    """Open every path component relative to a no-follow directory descriptor."""
    parts = _relative_input_parts(value, inbox)
    directory_flag = getattr(os, "O_DIRECTORY", 0)
    nofollow_flag = getattr(os, "O_NOFOLLOW", 0)
    if not directory_flag or not nofollow_flag or not Path("/proc/self/fd").is_dir():
        raise ParseError("secure_file_open_unavailable")

    open_fds: list[int] = []
    try:
        current_fd = os.open(inbox, os.O_RDONLY | directory_flag | nofollow_flag)
        open_fds.append(current_fd)
        for part in parts[:-1]:
            current_fd = os.open(part, os.O_RDONLY | directory_flag | nofollow_flag, dir_fd=current_fd)
            open_fds.append(current_fd)

        file_flags = os.O_RDONLY | nofollow_flag | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)
        file_fd = os.open(parts[-1], file_flags, dir_fd=current_fd)
        file_stat = os.fstat(file_fd)
        if not stat.S_ISREG(file_stat.st_mode):
            os.close(file_fd)
            raise ParseError("input_not_regular_file")
        return file_fd, file_stat
    except ParseError:
        raise
    except OSError as exc:
        raise ParseError("input_unavailable_or_symlink") from exc
    finally:
        for descriptor in reversed(open_fds):
            os.close(descriptor)


def _sha256_fd(file_fd: int, max_bytes: int) -> tuple[str, int]:
    digest = hashlib.sha256()
    offset = 0
    while True:
        chunk = os.pread(file_fd, min(1024 * 1024, max_bytes - offset + 1), offset)
        if not chunk:
            break
        offset += len(chunk)
        if offset > max_bytes:
            raise ParseError("input_size_limit_exceeded")
        digest.update(chunk)
    return digest.hexdigest(), offset


@contextmanager
def _wall_clock_limit(seconds: int) -> Iterator[None]:
    if threading.current_thread() is not threading.main_thread() or not hasattr(signal, "setitimer"):
        yield
        return

    old_handler = signal.getsignal(signal.SIGALRM)
    old_delay, old_interval = signal.getitimer(signal.ITIMER_REAL)

    def on_alarm(_signum: int, _frame: object) -> None:
        raise ParseError("time_limit_exceeded")

    signal.signal(signal.SIGALRM, on_alarm)
    signal.setitimer(signal.ITIMER_REAL, float(seconds))
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, old_delay, old_interval)
        signal.signal(signal.SIGALRM, old_handler)


def _append_bounded(parts: list[str], text: str, used_bytes: int, max_bytes: int) -> tuple[int, bool]:
    if not text:
        return used_bytes, False
    separator = "\n\n" if parts else ""
    encoded = (separator + text).encode("utf-8", errors="replace")
    remaining = max_bytes - used_bytes
    if len(encoded) <= remaining:
        parts.append(separator + text)
        return used_bytes + len(encoded), False
    if remaining > 0:
        parts.append(encoded[:remaining].decode("utf-8", errors="ignore"))
    return max_bytes, True


def _write_result(outbox: Path, result: dict[str, object]) -> None:
    directory_flag = getattr(os, "O_DIRECTORY", 0)
    nofollow_flag = getattr(os, "O_NOFOLLOW", 0)
    directory_fd: int | None = None
    temporary_name = f".{result['job_id']}.tmp"
    destination_name = f"{result['job_id']}.json"
    try:
        if outbox.is_symlink():
            raise ParseError("result_directory_symlink_not_allowed")
        outbox.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory_fd = os.open(outbox, os.O_RDONLY | directory_flag | nofollow_flag)
        os.fchmod(directory_fd, 0o700)
        payload = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        file_fd = os.open(
            temporary_name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | nofollow_flag | getattr(os, "O_CLOEXEC", 0),
            0o600,
            dir_fd=directory_fd,
        )
        try:
            with os.fdopen(file_fd, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_name, destination_name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
        except Exception:
            try:
                os.unlink(temporary_name, dir_fd=directory_fd)
            except OSError:
                pass
            raise
    except ParseError:
        raise
    except OSError as exc:
        raise ParseError("result_write_failed") from exc
    finally:
        if directory_fd is not None:
            os.close(directory_fd)


def _require_non_root() -> None:
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        raise ParseError("root_runtime_forbidden")


def parse_pdf(input_value: str | Path, data_dir: Path | None = None, limits: ParserLimits | None = None) -> dict[str, object]:
    """Parse one PDF using a stable, no-follow file descriptor and save bounded output."""
    _require_non_root()
    root = _data_root(data_dir)
    inbox = root / "inbox"
    outbox = root / "outbox"
    configured_limits = limits or limits_from_environment()
    file_fd, initial_stat = _open_safe_input(input_value, inbox)
    try:
        initial_size = initial_stat.st_size
        if initial_size <= 0:
            raise ParseError("input_empty")
        if initial_size > configured_limits.max_input_bytes:
            raise ParseError("input_size_limit_exceeded")

        job_id = uuid.uuid4().hex
        with _wall_clock_limit(configured_limits.max_seconds):
            initial_hash, read_bytes = _sha256_fd(file_fd, configured_limits.max_input_bytes)
            if read_bytes != initial_size:
                raise ParseError("input_changed_during_read")

            text_parts: list[str] = []
            text_bytes = 0
            truncated = False
            try:
                with fitz.open(filename=f"/proc/self/fd/{file_fd}") as document:
                    if document.needs_pass or document.is_encrypted:
                        raise ParseError("encrypted_pdf_not_supported")
                    page_count = document.page_count
                    if page_count <= 0:
                        raise ParseError("empty_pdf")
                    if page_count > configured_limits.max_pages:
                        raise ParseError("page_limit_exceeded")

                    for page_index in range(page_count):
                        page_text = document.load_page(page_index).get_text("text")
                        text_bytes, reached_limit = _append_bounded(
                            text_parts,
                            page_text,
                            text_bytes,
                            configured_limits.max_text_bytes,
                        )
                        if reached_limit:
                            truncated = True
                            break
            except ParseError:
                raise
            except Exception as exc:
                raise ParseError("pdf_parse_failed") from exc

            final_stat = os.fstat(file_fd)
            final_hash, final_bytes = _sha256_fd(file_fd, configured_limits.max_input_bytes)
            identity_unchanged = (initial_stat.st_dev, initial_stat.st_ino) == (final_stat.st_dev, final_stat.st_ino)
            metadata_unchanged = (initial_stat.st_size, initial_stat.st_mtime_ns, initial_stat.st_ctime_ns) == (
                final_stat.st_size,
                final_stat.st_mtime_ns,
                final_stat.st_ctime_ns,
            )
            if not identity_unchanged or not metadata_unchanged or final_bytes != initial_size or final_hash != initial_hash:
                raise ParseError("input_changed_during_parse")

            result: dict[str, object] = {
                "format": "dock-remote-parser-result/v1",
                "job_id": job_id,
                "sha256": initial_hash,
                "input_bytes": initial_size,
                "page_count": page_count,
                "text": "".join(text_parts),
                "truncated": truncated,
            }
            _write_result(outbox, result)

        return {"job_id": job_id, "sha256": initial_hash, "input_bytes": initial_size, "page_count": page_count, "truncated": truncated}
    finally:
        os.close(file_fd)


def _local_smoke_test() -> None:
    with tempfile.TemporaryDirectory(prefix="dock-parser-smoke-", dir="/tmp") as temporary_dir:
        root = Path(temporary_dir)
        inbox = root / "inbox"
        outbox = root / "outbox"
        inbox.mkdir(mode=0o700)
        outbox.mkdir(mode=0o700)
        sample = inbox / "sample.pdf"

        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), "Dock Remote Parser local smoke test")
        document.save(sample)
        document.close()

        summary = parse_pdf(sample, root)
        result_path = outbox / f"{summary['job_id']}.json"
        result = json.loads(result_path.read_text(encoding="utf-8"))
        if "Dock Remote Parser local smoke test" not in result.get("text", ""):
            raise ParseError("smoke_test_failed")

    print(json.dumps({"status": "ok", "check": "local_pdf_smoke_test"}))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dock-remote-parser", description="Local-only Dock PDF parser scaffold")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("health", help="emit a generic local runtime status")
    parse_command = subcommands.add_parser("parse", help="parse one PDF placed under data/inbox")
    parse_command.add_argument("--input", required=True, help="absolute path under /data/inbox or a path relative to it")
    subcommands.add_parser("test", help="run a generated local smoke test")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        _require_non_root()
        if args.command == "health":
            print(json.dumps({"status": "ok", "mode": "local-smoke-only"}))
            return 0
        if args.command == "test":
            _local_smoke_test()
            return 0
        summary = parse_pdf(args.input)
        print(json.dumps({"status": "ok", **summary}, ensure_ascii=False))
        return 0
    except ParseError as exc:
        print(json.dumps({"status": "error", "code": exc.code}), file=sys.stderr)
        return 2
    except Exception:
        print(json.dumps({"status": "error", "code": "internal_error"}), file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
