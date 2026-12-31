"""One Linux process per PDF. Only trusted integer options appear in argv."""

import codecs
import ctypes
import errno
import io
import json
import logging
import resource
import sys


def isolate(library):
    # Load trusted Python modules/codecs before sealing. No path, socket,
    # process creation or execution syscall is allowed while handling input.
    sec = ctypes.CDLL(library)
    sec.seccomp_init.restype = ctypes.c_void_p
    sec.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    sec.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    sec.seccomp_load.argtypes = [ctypes.c_void_p]
    ctx = sec.seccomp_init(0x00050000 | errno.EPERM)  # SCMP_ACT_ERRNO
    if not ctx:
        raise RuntimeError
    for name in (
        b"read write close exit exit_group brk mmap munmap mprotect mremap madvise "
        b"futex clock_gettime getrandom getpid gettid rt_sigaction rt_sigreturn rt_sigprocmask"
    ).split():
        nr = sec.seccomp_syscall_resolve_name(name)
        if nr < 0 or sec.seccomp_rule_add(ctx, 0x7fff0000, nr, 0):  # SCMP_ACT_ALLOW
            raise RuntimeError
    if sec.seccomp_load(ctx):
        raise RuntimeError


def extract(reader, budget, selection):
    if reader.is_encrypted:
        return "encrypted"
    count = len(reader.pages)
    if count > 200:
        return "pages"
    if not count:
        return "invalid"
    pages = selection or list(range(1, min(3, count) + 1))
    if max(pages) > count:
        return {"available": count}
    # Reserve room for JSON keys. Divide fairly so a long first page
    # cannot suppress evidence on later pages. Limit encoded bytes, not glyphs.
    share = (budget - 1024) // len(pages)
    excerpts = []
    for number in pages:
        text = reader.pages[number - 1].extract_text().strip()
        head = text[:share]
        while len(json.dumps(head, ensure_ascii=False).encode()) > share:
            head = head[:max(1, len(head) * 9 // 10)]
        excerpts.append(dict(page=number, text=head, truncated=len(head) < len(text)))
    return dict(total=count, pages=excerpts)


def main():
    try:
        for key, limit in ((resource.RLIMIT_AS, 256 << 20), (resource.RLIMIT_CPU, 4),
                           (resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 0)):
            resource.setrlimit(key, (limit, limit))
        logging.disable(logging.CRITICAL)
        from pypdf import PdfReader
        import pypdf.filters

        for name in ("utf-16-be", "utf-16-le", "utf-16", "cp1252", "mac_roman",
                     "latin-1", "ascii", "utf-8", "utf-32-be", "charmap"):
            codecs.lookup(name)
        library, budget, *selection = sys.argv[1:]
        isolate(library)
    except Exception:
        return "isolation"
    try:
        data = sys.stdin.buffer.read((4 << 20) + 1)
        if len(data) > 4 << 20 or not data.startswith(b"%PDF-"):
            return "invalid"
        reader = PdfReader(io.BytesIO(data), strict=True)
        return extract(reader, int(budget), list(map(int, selection)))
    except (MemoryError, RecursionError):
        return "limit"
    except Exception as error:
        from pypdf.errors import DependencyError, FileNotDecryptedError
        if isinstance(error, (DependencyError, FileNotDecryptedError)):
            return "encrypted"
        return "invalid"


if __name__ == "__main__":
    sys.stdout.buffer.write(json.dumps(main(), ensure_ascii=False).encode())
