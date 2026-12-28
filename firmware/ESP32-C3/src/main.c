// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (c) 2026 Daniel Kampert

/*
 * ESP-NOW bridge of the IoT-Gateway (ESP32-C3).
 *
 * Every received ESP-NOW frame goes to the CM4 over the USB Serial/JTAG port,
 * commands from the CM4 set the channel, manage peers and send frames
 * (protocol.h). The bridge keeps no settings: espnow2mqtt configures it again
 * after every PROTO_INFO with a new uptime.
 */

#include <string.h>
#include <stdatomic.h>

#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <freertos/semphr.h>
#include <freertos/ringbuf.h>

#include <driver/usb_serial_jtag.h>

#include <esp_app_desc.h>
#include <esp_check.h>
#include <esp_event.h>
#include <esp_log.h>
#include <esp_mac.h>
#include <esp_netif.h>
#include <esp_now.h>
#include <esp_timer.h>
#include <esp_wifi.h>
#include <nvs_flash.h>

#include "protocol.h"

/** @brief Channel after a reset, until the gateway sets another one.
 */
#define BRIDGE_DEFAULT_CHANNEL 1

/** @brief Highest 2.4 GHz channel (EU).
 */
#define BRIDGE_MAX_CHANNEL 13

/** @brief Size of the ring buffer for received ESP-NOW frames in bytes.
 */
#define BRIDGE_RX_BUFFER_SIZE (16 * 1024)

/** @brief Maximum time to wait for the gateway to read the USB port.
 */
#define BRIDGE_USB_WRITE_TIMEOUT pdMS_TO_TICKS(200)

/** @brief Maximum time to wait for the result of a transmission.
 */
#define BRIDGE_SEND_TIMEOUT pdMS_TO_TICKS(1000)

static const char *TAG = "bridge";

/** @brief Bodies of PROTO_RX frames, from the Wi-Fi task to the USB task.
 */
static RingbufHandle_t rx_ring;

/** @brief Serializes the frames of both tasks on the USB port.
 */
static SemaphoreHandle_t usb_lock;

/** @brief Given by the send callback, the result is in send_ok.
 */
static SemaphoreHandle_t send_done;
static volatile bool send_ok;

/** @brief Frames lost because the gateway did not read them in time.
 */
static atomic_uint dropped_frames;

/** @brief          Encode a frame and write it to the USB port.
 *  @param type     Frame type
 *  @param seq      Sequence number
 *  @param body     Frame body
 *  @param body_len Length of the body in bytes
 */
static void usb_send(uint8_t type, uint8_t seq, const uint8_t *body, size_t body_len)
{
    // Starts with a delimiter: ends a cut frame and the boot messages of the ROM
    static uint8_t encoded[1 + PROTO_MAX_ENCODED];

    xSemaphoreTake(usb_lock, portMAX_DELAY);

    const size_t len = 1 + proto_encode(type, seq, body, body_len, &encoded[1], sizeof(encoded) - 1);
    size_t pos = 0;

    while(pos < len)
    {
        const int written = usb_serial_jtag_write_bytes(encoded + pos, len - pos, BRIDGE_USB_WRITE_TIMEOUT);

        if(written <= 0)
        {
            // Nobody reads the port. A cut frame fails the CRC check on the gateway.
            atomic_fetch_add(&dropped_frames, 1);
            break;
        }

        pos += written;
    }

    xSemaphoreGive(usb_lock);
}

/** @brief  Get the current Wi-Fi channel.
 *  @return Channel number
 */
static uint8_t current_channel(void)
{
    uint8_t channel = 0;
    wifi_second_chan_t second;
    esp_wifi_get_channel(&channel, &second);

    return channel;
}

/** @brief     Send a PROTO_INFO frame.
 *  @param seq Sequence number of the request
 */
static void send_info(uint8_t seq)
{
    const char *version = esp_app_get_description()->version;
    const size_t version_len = strnlen(version, 32);
    const uint32_t uptime = (uint32_t)(esp_timer_get_time() / 1000000);
    const uint32_t dropped = atomic_load(&dropped_frames);

    uint8_t body[16 + 32];
    body[0] = PROTO_VERSION;
    body[1] = current_channel();
    esp_wifi_get_mac(WIFI_IF_STA, &body[2]);
    memcpy(&body[8], &uptime, 4);
    memcpy(&body[12], &dropped, 4);
    memcpy(&body[16], version, version_len);
    usb_send(PROTO_INFO, seq, body, 16 + version_len);
}

/** @brief      ESP-NOW receive callback (Wi-Fi task): queue the frame for the USB port.
 *  @param info Addresses and radio information
 *  @param data Received data
 *  @param len  Length of the data in bytes
 */
static void on_receive(const esp_now_recv_info_t *info, const uint8_t *data, int len)
{
    uint8_t *body;

    if(len < 0 || len > PROTO_MAX_DATA)
    {
        return;
    }

    if(xRingbufferSendAcquire(rx_ring, (void **)&body, 14 + len, 0) != pdTRUE)
    {
        atomic_fetch_add(&dropped_frames, 1);

        return;
    }

    memcpy(&body[0], info->src_addr, 6);
    memcpy(&body[6], info->des_addr, 6);
    body[12] = (uint8_t)info->rx_ctrl->rssi;
    body[13] = info->rx_ctrl->channel;
    memcpy(&body[14], data, len);
    xRingbufferSendComplete(rx_ring, body);
}

/** @brief        ESP-NOW send callback (Wi-Fi task).
 *  @param info   Transmission information
 *  @param status Result of the transmission
 */
static void on_sent(const esp_now_send_info_t *info, esp_now_send_status_t status)
{
    (void)info;
    send_ok = status == ESP_NOW_SEND_SUCCESS;
    xSemaphoreGive(send_done);
}

/** @brief     Forward received ESP-NOW frames to the gateway.
 *  @param arg Unused
 */
static void rx_task(void *arg)
{
    (void)arg;
    uint8_t seq = 0;

    while(true)
    {
        size_t len;
        uint8_t *body = xRingbufferReceive(rx_ring, &len, portMAX_DELAY);

        if(body != NULL)
        {
            usb_send(PROTO_RX, seq++, body, len);
            vRingbufferReturnItem(rx_ring, body);
        }
    }
}

/** @brief     Add an unencrypted peer on the current channel.
 *  @param mac MAC address of the peer
 *  @return    ESP_OK when successful or already known
 */
static esp_err_t add_peer(const uint8_t *mac)
{
    if(esp_now_is_peer_exist(mac))
    {
        return ESP_OK;
    }

    esp_now_peer_info_t peer = {
        .channel = 0, // current channel
        .ifidx = WIFI_IF_STA,
        .encrypt = false,
    };
    memcpy(peer.peer_addr, mac, 6);

    return esp_now_add_peer(&peer);
}

/** @brief      Send a frame and wait for the MAC layer ACK. Broadcasts are never acknowledged.
 *  @param mac  Destination, must be a peer
 *  @param data Data to send
 *  @param len  Length of the data in bytes
 *  @return     ESP_OK when acknowledged, ESP_FAIL without an ACK
 */
static esp_err_t send_frame(const uint8_t *mac, const uint8_t *data, size_t len)
{
    xSemaphoreTake(send_done, 0);
    ESP_RETURN_ON_ERROR(esp_now_send(mac, data, len), TAG, "esp_now_send");

    if(xSemaphoreTake(send_done, BRIDGE_SEND_TIMEOUT) != pdTRUE)
    {
        return ESP_ERR_TIMEOUT;
    }

    return send_ok ? ESP_OK : ESP_FAIL;
}

/** @brief      Execute a command of the gateway and send the answer.
 *  @param type Command
 *  @param seq  Sequence number of the command
 *  @param body Body of the command
 *  @param len  Length of the body in bytes
 */
static void handle_command(uint8_t type, uint8_t seq, const uint8_t *body, size_t len)
{
    esp_err_t err = ESP_ERR_INVALID_SIZE;

    switch(type)
    {
        case PROTO_GET_INFO:
            send_info(seq);

            return;
        case PROTO_SET_CHANNEL:
            if(len == 1)
            {
                err = (body[0] >= 1 && body[0] <= BRIDGE_MAX_CHANNEL)
                          ? esp_wifi_set_channel(body[0], WIFI_SECOND_CHAN_NONE)
                          : ESP_ERR_INVALID_ARG;
            }
            break;
        case PROTO_ADD_PEER:
            if(len == 6)
            {
                err = add_peer(body);
            }
            break;
        case PROTO_DEL_PEER:
            if(len == 6)
            {
                err = esp_now_del_peer(body);
            }
            break;
        case PROTO_SEND:
            if(len > 6 && len <= 6 + PROTO_MAX_DATA)
            {
                err = send_frame(body, body + 6, len - 6);
            }
            break;
        default:
            err = ESP_ERR_NOT_SUPPORTED;
            break;
    }

    uint8_t result[5] = {type};
    const int32_t code = err;
    memcpy(&result[1], &code, 4);
    usb_send(PROTO_RESULT, seq, result, sizeof(result));
}

/** @brief     Receive commands from the gateway.
 *  @param arg Unused
 */
static void command_task(void *arg)
{
    (void)arg;
    static uint8_t frame[PROTO_MAX_ENCODED];
    uint8_t chunk[64];
    size_t len = 0;
    bool overflow = false;

    while(true)
    {
        const int count = usb_serial_jtag_read_bytes(chunk, sizeof(chunk), portMAX_DELAY);

        for(int i = 0; i < count; i++)
        {
            if(chunk[i] != 0)
            {
                if(len < sizeof(frame))
                {
                    frame[len++] = chunk[i];
                }
                else
                {
                    overflow = true;
                }

                continue;
            }

            if(len > 0 && !overflow)
            {
                const int body_len = proto_decode(frame, len);

                if(body_len >= 0)
                {
                    handle_command(frame[0], frame[1], &frame[2], body_len);
                }
                else
                {
                    ESP_LOGW(TAG, "invalid frame (%u bytes)", (unsigned)len);
                }
            }

            len = 0;
            overflow = false;
        }
    }
}

/** @brief Start the radio in station mode without a connection.
 */
static void wifi_start(void)
{
    esp_err_t err = nvs_flash_init();

    if(err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND)
    {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }

    ESP_ERROR_CHECK(err);
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());

    const wifi_init_config_t config = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&config));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    // EU: channels 1 to 13. Never connected to an access point, so the channel stays as set.
    ESP_ERROR_CHECK(esp_wifi_set_country_code("DE", false));
    ESP_ERROR_CHECK(esp_wifi_start());
    // The receiver must be on all the time
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));
    ESP_ERROR_CHECK(esp_wifi_set_channel(BRIDGE_DEFAULT_CHANNEL, WIFI_SECOND_CHAN_NONE));
}

void app_main(void)
{
    usb_lock = xSemaphoreCreateMutex();
    send_done = xSemaphoreCreateBinary();
    rx_ring = xRingbufferCreate(BRIDGE_RX_BUFFER_SIZE, RINGBUF_TYPE_NOSPLIT);
    configASSERT(usb_lock && send_done && rx_ring);

    usb_serial_jtag_driver_config_t usb_config = {
        .tx_buffer_size = 4096,
        .rx_buffer_size = 4096,
    };
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&usb_config));

    wifi_start();
    ESP_ERROR_CHECK(esp_now_init());
    ESP_ERROR_CHECK(esp_now_register_recv_cb(on_receive));
    ESP_ERROR_CHECK(esp_now_register_send_cb(on_sent));

    configASSERT(xTaskCreate(rx_task, "rx", 4096, NULL, 6, NULL) == pdPASS);
    configASSERT(xTaskCreate(command_task, "command", 4096, NULL, 5, NULL) == pdPASS);

    send_info(0);
    ESP_LOGI(TAG, "ready on channel %u", current_channel());
}
