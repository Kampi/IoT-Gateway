# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert

# /etc/os-release: VERSION_ID = DISTRO_VERSION (GatewayOS version), BUILD_ID =
# git revision of meta-iot-gateway-os ("<describe>" or "<hash>-dirty"), shown
# by gateway-telemetry as "GatewayOS Layer" in Home Assistant.
GATEWAY_LAYER_DIR := "${@os.path.abspath(os.path.join(d.getVar('THISDIR'), '..', '..'))}"

def gateway_layer_revision(d):
    import subprocess
    try:
        return subprocess.check_output(
            ['git', '-C', d.getVar('GATEWAY_LAYER_DIR'), 'describe', '--always', '--dirty', '--abbrev=10'],
            stderr=subprocess.DEVNULL, text=True).strip()
    except Exception:
        return 'unknown'

BUILD_ID = "${@gateway_layer_revision(d)}"
# The task signature has to contain the revision itself, not the expression:
# otherwise a new commit keeps the signature and do_compile comes from sstate
# with the revision of an old build.
BUILD_ID[vardepvalue] = "${BUILD_ID}"
# BUILD_ID is evaluated at parse time: without this the parse cache keeps the
# revision of the first parse until a file of this recipe changes.
BB_DONT_CACHE = "1"
OS_RELEASE_FIELDS:append = " BUILD_ID"
