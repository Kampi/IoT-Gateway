idf_component_register(
    SRCS main.c protocol.c
    INCLUDE_DIRS .
    REQUIRES esp_wifi esp_netif esp_event nvs_flash esp_timer esp_driver_usb_serial_jtag esp_hw_support)
