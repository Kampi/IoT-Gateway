// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (c) 2026 Daniel Kampert

/*
 * ESP-NOW temperature sensor simulator for the IoT-Gateway.
 *
 * Broadcasts random temperature/humidity values as JSON every 10 s. The
 * ESP32-C3 of the gateway receives them and espnow2mqtt publishes them on
 * espnow/<MAC of this device>/rx.
 *
 * Messages to this device (espnow/<MAC of this device>/tx) are printed on the
 * console, the text "read" sends new values at once.
 */

#include <cstdio>
#include <cstring>

#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include <esp_event.h>
#include <esp_log.h>
#include <esp_mac.h>
#include <esp_netif.h>
#include <esp_now.h>
#include <esp_random.h>
#include <esp_wifi.h>
#include <nvs_flash.h>

static const char *TAG = "main";

/** @brief Wi-Fi channel, must be the channel of the gateway (ESPNOW_CHANNEL).
 */
static constexpr uint8_t CHANNEL = 1;

/** @brief Interval between two transmissions in milliseconds.
 */
static constexpr uint32_t UPDATE_INTERVAL_MS = 10000;

/** @brief Broadcast address: no need to know the MAC address of the gateway.
 */
static constexpr uint8_t BROADCAST[ESP_NOW_ETH_ALEN] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};

/** @brief Task that sends the values, notified to send at once.
 */
static TaskHandle_t _SensorTask;

/** @brief       Random step, so the values look like a real sensor.
 *  @param Value Current value
 *  @param Step  Maximum change
 *  @param Min   Lower limit
 *  @param Max   Upper limit
 *  @return      New value
 */
static float RandomWalk(float Value, float Step, float Min, float Max)
{
    Value += (static_cast<float>(esp_random() % 2001) / 1000.0f - 1.0f) * Step;

    return (Value < Min) ? Min : ((Value > Max) ? Max : Value);
}

/** @brief        ESP-NOW receive callback (Wi-Fi task).
 *  @param p_Info Addresses and radio information
 *  @param p_Data Received data
 *  @param Length Length of the data in bytes
 */
static void OnReceive(const esp_now_recv_info_t *p_Info, const uint8_t *p_Data, int Length)
{
    static constexpr char Command[] = "read";

    // Ignore the broadcasts of other sensors
    if(memcmp(p_Info->des_addr, BROADCAST, sizeof(BROADCAST)) == 0)
    {
        return;
    }

    ESP_LOGI(TAG, "Message from " MACSTR " (%d dBm): %.*s", MAC2STR(p_Info->src_addr), p_Info->rx_ctrl->rssi, Length,
             reinterpret_cast<const char *>(p_Data));

    if((Length == strlen(Command)) && (memcmp(p_Data, Command, Length) == 0))
    {
        xTaskNotifyGive(_SensorTask);
    }
}

/** @brief             Generate new values and send them to the gateway.
 *  @param p_Parameter Unused
 */
static void SensorTask(void *p_Parameter)
{
    float Temperature = 22.0f;
    float Humidity = 50.0f;
    uint32_t Counter = 0;
    char Message[96];

    while(true)
    {
        Temperature = RandomWalk(Temperature, 0.3f, 15.0f, 30.0f);
        Humidity = RandomWalk(Humidity, 1.0f, 30.0f, 70.0f);

        const int Length = snprintf(Message, sizeof(Message), "{\"id\":%lu,\"temperature\":%.2f,\"humidity\":%.2f}",
                                    static_cast<unsigned long>(Counter++), Temperature, Humidity);
        const esp_err_t Error = esp_now_send(BROADCAST, reinterpret_cast<const uint8_t *>(Message), Length);

        if(Error == ESP_OK)
        {
            ESP_LOGI(TAG, "Sent: %s", Message);
        }
        else
        {
            ESP_LOGE(TAG, "Cannot send the values! Error: %s", esp_err_to_name(Error));
        }

        // Wait for the next interval or a "read" message
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(UPDATE_INTERVAL_MS));
    }
}

/** @brief Start the radio on the ESP-NOW channel, without a Wi-Fi connection.
 */
static void StartWiFi(void)
{
    const wifi_init_config_t Config = WIFI_INIT_CONFIG_DEFAULT();

    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    ESP_ERROR_CHECK(esp_wifi_init(&Config));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_start());

    // The receiver stays on for messages from the gateway
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));
    ESP_ERROR_CHECK(esp_wifi_set_channel(CHANNEL, WIFI_SECOND_CHAN_NONE));
}

extern "C" void app_main(void)
{
    ESP_LOGI(TAG, "Starting ESP-NOW sensor simulator...");

    // NVS is required by the Wi-Fi driver (PHY calibration data)
    esp_err_t Error = nvs_flash_init();

    if((Error == ESP_ERR_NVS_NO_FREE_PAGES) || (Error == ESP_ERR_NVS_NEW_VERSION_FOUND))
    {
        ESP_ERROR_CHECK(nvs_flash_erase());
        Error = nvs_flash_init();
    }

    ESP_ERROR_CHECK(Error);

    StartWiFi();

    // Every destination needs an entry in the peer list, the broadcast address too
    esp_now_peer_info_t Peer = {};
    memcpy(Peer.peer_addr, BROADCAST, sizeof(BROADCAST));
    Peer.ifidx = WIFI_IF_STA;

    ESP_ERROR_CHECK(esp_now_init());
    ESP_ERROR_CHECK(esp_now_add_peer(&Peer));

    uint8_t Address[ESP_NOW_ETH_ALEN];
    ESP_ERROR_CHECK(esp_wifi_get_mac(WIFI_IF_STA, Address));
    ESP_LOGI(TAG, "MAC address: %02x%02x%02x%02x%02x%02x, channel %u", Address[0], Address[1], Address[2], Address[3],
             Address[4], Address[5], CHANNEL);

    if(xTaskCreate(SensorTask, "sensorTask", 4096, NULL, 5, &_SensorTask) != pdPASS)
    {
        ESP_LOGE(TAG, "Cannot create the sensor task!");

        return;
    }

    ESP_ERROR_CHECK(esp_now_register_recv_cb(OnReceive));
}
