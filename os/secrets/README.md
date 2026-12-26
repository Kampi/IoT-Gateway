# Secrets

Local secrets of the GatewayOS build (`GATEWAY_SECRETS_DIR`, default
`os/secrets`). **Git ignores everything in this folder except this README and
the `*.sample` files**, so your own passwords never end up in the repository.

| File | Used by | In git |
| --- | --- | --- |
| `mqtt.conf.sample` | template for `mqtt.conf` | yes |
| `mqtt.conf` | login of the MQTT broker for all services of the gateway (`gateway-mqtt`, `GATEWAY_MQTT_LOGIN_FILE`), installed as `/etc/default/gateway-mqtt` | **no** |
| `zigbee2mqtt/configuration.yaml.sample` | template for `zigbee2mqtt/configuration.yaml` | yes |
| `zigbee2mqtt/configuration.yaml` | optional default configuration of Zigbee2MQTT, instead of the template of the layer | **no** |
| `zigbee2mqtt/coordinator_backup.json` | optional network of an existing coordinator (migration) | **no** |
| `zigbee2mqtt/database.db` | optional devices of that network (migration) | **no** |
| `zigbee2mqtt/external_converters/` | optional own converters (`*.mjs`, `*.js`, `*.cjs`) | **no** |

Everything in `zigbee2mqtt/` (`ZIGBEE2MQTT_DEFAULT_DIR`) is installed into
`/var/lib/zigbee2mqtt/` of the image.

## MQTT login

For a broker that requires a login (Mosquitto `allow_anonymous false`):

```bash
cp os/secrets/mqtt.conf.sample os/secrets/mqtt.conf
chmod 600 os/secrets/mqtt.conf
# set GATEWAY_MQTT_USERNAME and GATEWAY_MQTT_PASSWORD, then build the image
```

Without `mqtt.conf` the image has no login and the services connect
anonymously, as before.

> **The login is part of the image and of every RAUC bundle built with it.**
> Don't publish an image or a bundle that was built with your `mqtt.conf`.
> To keep the login out of the image, build without `mqtt.conf` and set it on
> the gateway (`/etc/default/gateway-mqtt`, see the README of the OS layer,
> "MQTT").

## Zigbee2MQTT

Your own default data of Zigbee2MQTT in `os/secrets/zigbee2mqtt/`, all
optional:

- `configuration.yaml`: e.g. with a fixed network (network key, PAN ID),
  devices, groups or other options. Template: `configuration.yaml.sample`
- `coordinator_backup.json` and `database.db`: move an existing Zigbee
  network, e.g. from a Raspberry Pi with Zigbee2MQTT. Zigbee2MQTT restores the
  backup to the CC2652P of the gateway at the first start, if `advanced:`
  of `configuration.yaml` has the same `channel`, `pan_id`, `ext_pan_id` and
  `network_key` (the build warns otherwise). The devices keep their pairing
- `external_converters/`: own converters, e.g. `beelight.mjs` of
  [BeeLight](https://github.com/Kampi/BeeLight) (`z2m/data/external_converters/`)

```bash
cp os/secrets/zigbee2mqtt/configuration.yaml.sample os/secrets/zigbee2mqtt/configuration.yaml
chmod 600 os/secrets/zigbee2mqtt/configuration.yaml
# adapt it, then build the image
```

Move a network from another Zigbee2MQTT (`<pi>`, data in
`/opt/zigbee2mqtt/data`): stop it first, then copy the files and adapt the
configuration (serial port `/dev/zigbee`, adapter, broker, no MQTT login):

```bash
ssh <pi> sudo systemctl stop zigbee2mqtt
scp <pi>:/opt/zigbee2mqtt/data/{configuration.yaml,coordinator_backup.json,database.db} os/secrets/zigbee2mqtt/
scp <pi>:/opt/zigbee2mqtt/data/external_converters/*.mjs os/secrets/zigbee2mqtt/external_converters/
```

**Never run both:** two coordinators with the same network disturb each
other. Keep the old Zigbee2MQTT stopped once the gateway runs, and copy the
files again right before the build, `database.db` changes at runtime.

The build checks that `serial:` is there (port `/dev/zigbee`), the YAML and
JSON syntax (with the parser of Zigbee2MQTT) and that the backup belongs to
the network of the configuration. `@ZIGBEE2MQTT_MQTT_SERVER@`,
`@ZIGBEE2MQTT_BASE_TOPIC@` and `@GATEWAY_ID@` are replaced as in the template.
Without the file the image gets the template of the layer.

They are only **defaults**: Zigbee2MQTT keeps its data on the DATA
partition and changes them at runtime. A gateway that already has a
configuration keeps it after an OTA update; the files apply to a new flash
(`flash-cm4`) or a gateway whose data were never changed. Like `mqtt.conf`,
the files (with the network key) are part of the image and the bundles.

Keep the secrets of gateways in the field outside the repository and point the
build to them in `local.conf`:

```bitbake
GATEWAY_SECRETS_DIR = "/secure/gateway-secrets"     # same layout as this folder
```
