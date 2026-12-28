// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (c) 2026 Daniel Kampert

/*
 * Framed protocol between the ESP32-C3 and espnow2mqtt (see README.md).
 *
 * Frame on the wire: COBS(type | seq | body | crc16 LE) 0x00
 * CRC: CRC-16/CCITT-FALSE over type, seq and body. All integers are little endian.
 */
#pragma once

#include <stddef.h>
#include <stdint.h>

/** @brief Version of the protocol, part of PROTO_INFO.
 */
#define PROTO_VERSION 1

/** @brief Maximum payload of an ESP-NOW v2 frame in bytes.
 */
#define PROTO_MAX_DATA 1470

/** @brief Largest frame body in bytes (PROTO_RX).
 */
#define PROTO_MAX_BODY (6 + 6 + 1 + 1 + PROTO_MAX_DATA)

/** @brief Largest frame before the COBS encoding in bytes.
 */
#define PROTO_MAX_RAW (2 + PROTO_MAX_BODY + 2)

/** @brief Largest frame on the wire in bytes, including the delimiter.
 */
#define PROTO_MAX_ENCODED (PROTO_MAX_RAW + PROTO_MAX_RAW / 254 + 2)

/** @brief Frame types. Types from 0x80 are commands of the gateway.
 */
typedef enum
{
    PROTO_INFO = 0x01,        /**< version u8, channel u8, mac[6], uptime (s) u32, dropped u32, firmware string */
    PROTO_RX = 0x02,          /**< src[6], dst[6], rssi i8, channel u8, data */
    PROTO_RESULT = 0x03,      /**< command u8, esp_err_t i32 (seq = seq of the command) */
    PROTO_GET_INFO = 0x81,    /**< no body, answered with PROTO_INFO */
    PROTO_SET_CHANNEL = 0x82, /**< channel u8 */
    PROTO_ADD_PEER = 0x83,    /**< mac[6] */
    PROTO_DEL_PEER = 0x84,    /**< mac[6] */
    PROTO_SEND = 0x85,        /**< mac[6], data */
} proto_type_t;

/** @brief          Encode a frame.
 *  @param type     Frame type
 *  @param seq      Sequence number
 *  @param body     Frame body
 *  @param body_len Length of the body in bytes
 *  @param out      Output buffer
 *  @param out_size Size of the output buffer in bytes
 *  @return         Length including the 0x00 delimiter, 0 when the output buffer is too small
 */
size_t proto_encode(uint8_t type, uint8_t seq, const uint8_t *body, size_t body_len, uint8_t *out, size_t out_size);

/** @brief     Decode a frame in place. Afterwards the buffer contains type, seq and body.
 *  @param buf Received frame without the delimiter
 *  @param len Length of the frame in bytes
 *  @return    Length of the body in bytes, -1 for an invalid frame
 */
int proto_decode(uint8_t *buf, size_t len);
