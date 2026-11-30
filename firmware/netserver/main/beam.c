#include "beam.h"
#include "reporter.h"

#include "driver/gpio.h"
#include "esp_err.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define SENSOR_GPIO GPIO_NUM_27
#define STABLE_SAMPLES 3

static const char *TAG = "beam";

void beam_monitor(void) {
    const gpio_config_t input = {
        .pin_bit_mask = 1ULL << SENSOR_GPIO, // 1ULL is an unsigned long long integer, shifting it left by 27 sets bit 27 in the pin mask
        .mode = GPIO_MODE_INPUT, // makes the pin an input, so ESP32 reads the sensor
        .pull_up_en = GPIO_PULLUP_ENABLE, // enable internal weak pull-up, and disable the pull-down
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE, // stop on a failed GPIO configuration instead of silently continuing
    };
    ESP_ERROR_CHECK(gpio_config(&input));
    ESP_LOGI(TAG, "Reading GPIO27: HIGH=clear, LOW=broken. Pull-up must go to 3V3.");

    int candidate = -1; // latest proposed level
    int reported = -1; // last accepted stable level (-1 means unknown)
    unsigned stable_samples = 0;
    TickType_t interval = pdMS_TO_TICKS(10); // converts milliseconds into scheduler ticks
    if (interval == 0) {
        interval = 1; // prevents zero delay loop, which would starve other tasks
    }

    for (;;) {
        // matching reads advance the counter to three
        const int level = gpio_get_level(SENSOR_GPIO);
        if (level != candidate) {
            candidate = level;
            stable_samples = 1;
        } else if (stable_samples < STABLE_SAMPLES) {
            ++stable_samples;
        }

        // only report a change after three matching reads, level != reported ensures that we don't report the same level repeatedly
        if (stable_samples == STABLE_SAMPLES && level != reported) {
            const bool was_clear = reported == 1;
            reported = level;
            ESP_LOGI(TAG, "GPIO27=%d (%s)", level, level ? "CLEAR" : "BROKEN");
            
            // trigger when the beam is broken, but only if it was previously clear. If the beam is already broken when the program starts, don't trigger until it clears and breaks again.
            if (level == 0 && was_clear) {
                const esp_err_t err = reporter_trigger();
                if (err == ESP_OK) {
                    ESP_LOGI(TAG, "Beam break queued; waiting for beam to clear");
                } else {
                    ESP_LOGW(TAG, "Beam break not queued: %s; clear beam before retrying",
                        esp_err_to_name(err));
                }
            } else if (level == 0) {
                ESP_LOGI(TAG, "Beam starts blocked; waiting for beam to clear");
            }
        }

        // wait for the next sample, allowing other tasks to run
        vTaskDelay(interval);
    }
}