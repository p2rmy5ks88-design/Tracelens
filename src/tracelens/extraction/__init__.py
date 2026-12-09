# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only access to mobile extractions (ZIP, UFDR, TAR, folders) and iPhone photo libraries."""


def open_all(c, workdir, audit=None, ios=None):
    """Open and link every Photos library in an extraction. A library that fails while being read or linked
    is reported as damaged with the reason; the other libraries are still returned."""
    from . import link
    from .locate import find_libraries
    from .photos_db import open_library
    out = []
    for ref in find_libraries(c):
        lib = open_library(c, ref, workdir, audit, ios=ios)
        rep = None
        if lib.status == "ok" and ref.media_root:
            try:
                rep = link.link_library(c, lib, ref)
            except Exception as e:  # damaged database pages, unreadable members
                lib.status, lib.message = "damaged", f"The library could not be linked to its media ({e})."
                if audit:
                    audit.write("library_damaged", library=ref.name, error=str(e))
        out.append((ref, lib, rep))
    return out
