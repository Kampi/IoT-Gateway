// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (c) 2026 Daniel Kampert

#include "protocol.h"

/** @brief      Add a byte to a CRC-16/CCITT-FALSE.
 *  @param crc  CRC so far, 0xFFFF at the start
 *  @param byte Next byte
 *  @return     New CRC
 */
static uint16_t crc16(uint16_t crc, uint8_t byte)
{
    crc ^= (uint16_t)(byte << 8);

    for(int i = 0; i < 8; i++)
    {
        crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x1021) : (uint16_t)(crc << 1);
    }

    return crc;
}

size_t proto_encode(uint8_t type, uint8_t seq, const uint8_t *body, size_t body_len, uint8_t *out, size_t out_size)
{
    const size_t raw_len = 2 + body_len + 2;

    if(out_size < raw_len + raw_len / 254 + 2)
    {
        return 0;
    }

    uint16_t crc = crc16(crc16(0xFFFF, type), seq);

    for(size_t i = 0; i < body_len; i++)
    {
        crc = crc16(crc, body[i]);
    }

    size_t code_pos = 0;
    size_t pos = 1;
    uint8_t code = 1;

    for(size_t i = 0; i < raw_len; i++)
    {
        uint8_t byte;

        if(i == 0)
        {
            byte = type;
        }
        else if(i == 1)
        {
            byte = seq;
        }
        else if(i < 2 + body_len)
        {
            byte = body[i - 2];
        }
        else
        {
            byte = (i == 2 + body_len) ? (uint8_t)crc : (uint8_t)(crc >> 8);
        }

        if(byte != 0)
        {
            out[pos++] = byte;
            code++;
        }

        if(byte == 0 || code == 0xFF)
        {
            out[code_pos] = code;
            code_pos = pos++;
            code = 1;
        }
    }

    out[code_pos] = code;
    out[pos++] = 0;

    return pos;
}

int proto_decode(uint8_t *buf, size_t len)
{
    size_t in = 0;
    size_t out = 0;

    while(in < len)
    {
        const uint8_t code = buf[in++];

        if(code == 0 || in + code - 1 > len)
        {
            return -1;
        }

        for(uint8_t i = 1; i < code; i++)
        {
            buf[out++] = buf[in++];
        }

        if(code != 0xFF && in < len)
        {
            buf[out++] = 0;
        }
    }

    if(out < 4)
    {
        return -1;
    }

    uint16_t crc = 0xFFFF;

    for(size_t i = 0; i < out - 2; i++)
    {
        crc = crc16(crc, buf[i]);
    }

    if(buf[out - 2] != (uint8_t)crc || buf[out - 1] != (uint8_t)(crc >> 8))
    {
        return -1;
    }

    return (int)(out - 4);
}
