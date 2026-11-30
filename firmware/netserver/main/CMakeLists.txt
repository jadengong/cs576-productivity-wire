idf_component_register(SRCS "main.c" "network.c" "reporter.c" "beam.c"
                       INCLUDE_DIRS "."
                       PRIV_REQUIRES esp_driver_gpio esp_event esp_http_client esp_netif esp_wifi nvs_flash)
