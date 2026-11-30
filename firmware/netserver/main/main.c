#include "beam.h"
#include "network.h"
#include "reporter.h"

void app_main(void)
{
    ESP_ERROR_CHECK(reporter_init());
    network_start();
    // The main FreeRTOS task reads the sensor and reporting runs in its own task
    beam_monitor();
}
