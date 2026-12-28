# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

# Completes the source archives of a release (docs/release-image.md). The
# archiver silently skips a git repository that was fetched as a shallow
# tarball (BB_GIT_SHALLOW, e.g. glibc), its folder then only has the patches.
# Copy the tarball and stop if any other source is missing.
#
# Usage (after the archiver): INHERIT += "archiver gateway-release-sources"

python gateway_release_sources() {
    import os
    import shutil

    if d.getVarFlag('ARCHIVER_MODE', 'src') != "original":
        return

    fetch = bb.fetch2.Fetch(d.getVar('SRC_URI').split(), d)
    for url in fetch.urls:
        if os.path.exists(fetch.localpath(url).rstrip('/')):
            continue
        shallow = getattr(fetch.ud[url], 'fullshallow', None)
        if not shallow or not os.path.isfile(shallow):
            bb.fatal("Source of %s is missing in the release archive: %s" % (d.getVar('PN'), url))
        bb.note('Copying the shallow tarball %s' % shallow)
        shutil.copy(shallow, d.getVar('ARCHIVER_OUTDIR'))
}
do_ar_original[postfuncs] += "gateway_release_sources"
