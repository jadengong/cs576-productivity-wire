#pragma once

/*
    Monitor the active-low GPIO27 receiver from a task. Does not return.
    A stable clear-to-broken transition queues one trigger, clearing rearms it.
    Booting with a blocked beam and breaks while reporting is unready are not replayed.
*/

void beam_monitor(void);

