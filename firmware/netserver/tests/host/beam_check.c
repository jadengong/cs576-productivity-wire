#include <assert.h>
#include <setjmp.h>
#include <stddef.h>
#include <stdio.h>

#include "beam.h"
#include "driver/gpio.h"
#include "freertos/task.h"
#include "reporter.h"

typedef struct {
    int level;
    unsigned samples;
    esp_err_t result;
} frame_t;

static const frame_t *frames;
static size_t frame_count, frame_index;
static unsigned remaining, attempts, queued, configurations;
static jmp_buf finished;

esp_err_t gpio_config(const gpio_config_t *config)
{
    assert(config->pin_bit_mask == (1ULL << 27));
    assert(config->mode == GPIO_MODE_INPUT);
    assert(config->pull_up_en == GPIO_PULLUP_ENABLE);
    assert(config->pull_down_en == GPIO_PULLDOWN_DISABLE);
    assert(config->intr_type == GPIO_INTR_DISABLE);
    ++configurations;
    return ESP_OK;
}

int gpio_get_level(int gpio)
{
    assert(gpio == 27 && frame_index < frame_count);
    return frames[frame_index].level;
}

esp_err_t reporter_trigger(void)
{
    ++attempts;
    esp_err_t result = frames[frame_index].result;
    if (result == ESP_OK) {
        ++queued;
    }
    return result;
}

void vTaskDelay(TickType_t ticks)
{
    assert(ticks == pdMS_TO_TICKS(10));
    if (--remaining == 0) {
        if (++frame_index == frame_count) {
            longjmp(finished, 1);
        }
        remaining = frames[frame_index].samples;
    }
}

static void run(const frame_t *input, size_t count, unsigned expected_attempts,
                unsigned expected_queued)
{
    frames = input;
    frame_count = count;
    frame_index = 0;
    remaining = input[0].samples;
    attempts = queued = configurations = 0;
    if (setjmp(finished) == 0) {
        beam_monitor();
        assert(!"beam_monitor unexpectedly returned");
    }
    assert(configurations == 1);
    assert(attempts == expected_attempts);
    assert(queued == expected_queued);
}

#define CHECK(input, attempts, queued) \
    run(input, sizeof(input) / sizeof((input)[0]), attempts, queued)

int main(void)
{
    const frame_t clear[] = {{1, 50, ESP_OK}};
    CHECK(clear, 0, 0);

    /* A blocked sensor at startup must clear before the first event. */
    const frame_t startup_blocked[] = {
        {0, 50, ESP_OK}, {1, 4, ESP_OK}, {0, 4, ESP_OK},
    };
    CHECK(startup_blocked, 1, 1);

    /* A held obstruction emits once; releasing and blocking again emits twice. */
    const frame_t two_passes[] = {
        {1, 5, ESP_OK}, {0, 50, ESP_OK}, {1, 5, ESP_OK}, {0, 50, ESP_OK},
    };
    CHECK(two_passes, 2, 2);

    /* Short pulses do not count as breaks or rearm an existing obstruction. */
    const frame_t noise[] = {
        {1, 4, ESP_OK}, {0, 1, ESP_OK}, {1, 1, ESP_OK}, {0, 2, ESP_OK},
        {1, 4, ESP_OK}, {0, 4, ESP_OK}, {1, 2, ESP_OK}, {0, 20, ESP_OK},
    };
    CHECK(noise, 1, 1);

    /* A server becoming ready during a held break must not replay that break. */
    const frame_t offline[] = {
        {1, 4, ESP_OK}, {0, 4, ESP_ERR_INVALID_STATE}, {0, 20, ESP_OK},
        {1, 4, ESP_OK}, {0, 4, ESP_OK},
    };
    CHECK(offline, 2, 1);

    const frame_t full_queue[] = {
        {1, 4, ESP_OK}, {0, 4, ESP_ERR_TIMEOUT}, {0, 20, ESP_OK},
        {1, 4, ESP_OK}, {0, 4, ESP_OK},
    };
    CHECK(full_queue, 2, 1);

    puts("Beam checks passed: active-low edges, held breaks, startup blocked, "
         "noise, stable rearming, offline breaks, and a full reporter queue.");
    return 0;
}
