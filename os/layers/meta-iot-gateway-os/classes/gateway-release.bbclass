# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Daniel Kampert
#
# Checks the rootfs of an image that is published (GATEWAY_RELEASE = "1",
# scripts/build-release.sh, README "Release image"): the build stops if it
# contains a login, a key, data of an own network or an address of the LAN of
# the person who builds it.

GATEWAY_DEBUG_KEYS_DIR ?= "${TOPDIR}/../keys"

def gateway_release_problems(rootfs, debug_keys):
    import glob, os, re

    def read(path):
        try:
            with open(os.path.join(rootfs, path.lstrip('/')), errors='replace') as f:
                return f.read()
        except OSError:
            return ''

    def value(path, key):
        match = re.search(r'^%s="?([^"\n]*)' % key, read(path), re.M)
        return match.group(1).strip() if match else ''

    problems = []

    # Logins. "*", "!" = no login with a password
    shadow = read('/etc/shadow')
    if not shadow:
        problems.append('/etc/shadow is missing')
    for line in shadow.splitlines():
        user, password = line.split(':')[:2]
        if password[:1] not in ('*', '!'):
            problems.append('/etc/shadow: %s has %s password (debug-tweaks?)' % (user, 'a' if password else 'an empty'))
    if value('/etc/default/gateway-mqtt', 'GATEWAY_MQTT_USERNAME') or value('/etc/default/gateway-mqtt', 'GATEWAY_MQTT_PASSWORD'):
        problems.append('/etc/default/gateway-mqtt contains an MQTT login')

    # Files that belong to one gateway
    for pattern in ('root/.ssh/*', 'home/*/.ssh/*', 'etc/ssh/ssh_host_*', 'etc/gateway-config/*', 'etc/gateway-backup/id_*',
                    'etc/NetworkManager/system-connections/wifi-client*', 'var/lib/thread/*',
                    'var/lib/zigbee2mqtt/coordinator_backup.json', 'var/lib/zigbee2mqtt/database.db*',
                    'var/lib/zigbee2mqtt/external_converters/*'):
        problems += ['/%s must not be in the image' % os.path.relpath(p, rootfs) for p in glob.glob(os.path.join(rootfs, pattern))]
    if re.search(r'^\s*(network_key|pan_id|ext_pan_id):\s*(\[|\d|0x|$)', read('/var/lib/zigbee2mqtt/configuration.yaml'), re.M):
        problems.append('/var/lib/zigbee2mqtt/configuration.yaml contains an own Zigbee network')

    # Public debug keys of the repository
    keyring = read('/etc/rauc/ca.cert.pem')
    with open(os.path.join(debug_keys, 'rauc', 'ca.cert.pem')) as f:
        debug = f.read()
    body = lambda text: re.findall(r'-----BEGIN CERTIFICATE-----(.*?)-----END', text.replace('\n', ''))
    if not body(keyring):
        problems.append('/etc/rauc/ca.cert.pem is missing')
    elif set(body(keyring)) & set(body(debug)):
        problems.append('/etc/rauc/ca.cert.pem is the public debug CA')

    # Addresses of the own LAN: everything is set on the gateway. Allowed: the
    # fixed address of eth0 and the network of the access point
    private = re.compile(r'(?<![\d.])(?:10\.\d+|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d+\.\d+(?![\d.])')
    for base in ('etc', 'var/lib'):
        for folder, _, names in os.walk(os.path.join(rootfs, base)):
            for name in names:
                path = os.path.join(folder, name)
                if os.path.islink(path) or os.path.getsize(path) > 1024 * 1024:
                    continue
                with open(path, 'rb') as f:
                    data = f.read()
                relative = '/' + os.path.relpath(path, rootfs)
                if b'PRIVATE KEY-----' in data:
                    problems.append('%s contains a private key' % relative)
                if b'\0' in data:
                    continue
                for line in data.decode(errors='replace').splitlines():
                    if line.lstrip().startswith(('#', ';', '//')):
                        continue
                    for address in private.findall(line):
                        if address != '192.168.0.2' and not address.startswith('192.168.4.'):
                            problems.append('%s contains the address %s' % (relative, address))
    return problems

python gateway_release_check() {
    problems = gateway_release_problems(d.getVar('IMAGE_ROOTFS'), d.getVar('GATEWAY_DEBUG_KEYS_DIR'))
    if problems:
        bb.fatal('This image must not be published:\n  - ' + '\n  - '.join(problems))
    bb.note('Release check passed')
}
gateway_release_check[vardeps] += "GATEWAY_RELEASE"
# Also rejects a sample user or key that another hook adds
ROOTFS_POSTPROCESS_COMMAND:append = " gateway_release_check"
do_rootfs[file-checksums] += "${GATEWAY_DEBUG_KEYS_DIR}/rauc/ca.cert.pem:True"
