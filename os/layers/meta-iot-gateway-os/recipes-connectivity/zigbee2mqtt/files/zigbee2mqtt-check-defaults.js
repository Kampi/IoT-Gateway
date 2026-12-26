// SPDX-License-Identifier: MIT
// Copyright (c) 2026 Daniel Kampert

// Build-time check of the optional default data of Zigbee2MQTT
// (ZIGBEE2MQTT_DEFAULT_DIR, os/secrets/README.md), run by do_install with the
// native Node.js and the js-yaml of Zigbee2MQTT itself.
//
//   node zigbee2mqtt-check-defaults.js <js-yaml> <configuration.yaml> <data dir>
//
// Errors (exit 1): invalid YAML or JSON. Warnings (stdout "WARNING: ..."):
// the coordinator backup belongs to another network than the configuration,
// Zigbee2MQTT would then not restore it to the coordinator.

const fs = require("fs");
const path = require("path");

const [yamlModule, configPath, dataDir] = process.argv.slice(2);
const yaml = require(yamlModule);

function fail(message) {
    console.error(message);
    process.exit(1);
}

let config;
try {
    config = yaml.load(fs.readFileSync(configPath, "utf8").replace(/@GATEWAY_ID@/g, "iot-gateway-00000000"));
} catch (err) {
    fail(`configuration.yaml: invalid YAML: ${err.message}`);
}

const dbPath = path.join(dataDir, "database.db");
if (fs.existsSync(dbPath)) {
    // One JSON object per line (device or group)
    fs.readFileSync(dbPath, "utf8")
        .split("\n")
        .forEach((line, index) => {
            if (line.trim() === "") {
                return;
            }
            try {
                JSON.parse(line);
            } catch (err) {
                fail(`database.db: line ${index + 1} is no JSON: ${err.message}`);
            }
        });
}

const backupPath = path.join(dataDir, "coordinator_backup.json");
if (fs.existsSync(backupPath)) {
    let backup;
    try {
        backup = JSON.parse(fs.readFileSync(backupPath, "utf8"));
    } catch (err) {
        fail(`coordinator_backup.json: invalid JSON: ${err.message}`);
    }
    const advanced = (config && config.advanced) || {};
    const hex = (bytes) => bytes.map((b) => Number(b).toString(16).padStart(2, "0")).join("");
    const checks = [
        ["channel", advanced.channel, backup.channel, (a, b) => Number(a) === Number(b)],
        ["pan_id", advanced.pan_id, backup.pan_id, (a, b) => Number(a) === parseInt(b, 16)],
        ["ext_pan_id", advanced.ext_pan_id, backup.extended_pan_id, (a, b) => Array.isArray(a) && hex(a) === b],
        ["network_key", advanced.network_key, backup.network_key && backup.network_key.key, (a, b) => Array.isArray(a) && hex(a) === b],
    ];
    for (const [name, fromConfig, fromBackup, same] of checks) {
        if (fromConfig === undefined || fromConfig === "GENERATE") {
            console.log(`WARNING: advanced.${name} is not set, the coordinator backup is only restored if it matches`);
        } else if (!same(fromConfig, fromBackup)) {
            console.log(`WARNING: advanced.${name} of configuration.yaml does not match coordinator_backup.json, the backup is not restored`);
        }
    }
}
