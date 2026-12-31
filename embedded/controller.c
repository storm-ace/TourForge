/* TourForge virtual board. No JBL addresses, radio, charger or flash drivers. */
#include <stdint.h>

struct policy {
    uint8_t target[4];
    uint16_t revision;
    uint16_t anc_delay;
    uint32_t retry[3];
};

struct mailbox {
    uint32_t request, now_ms, flags, actions, reply;
};

#define POLICY ((const volatile struct policy *)0xf000u)
#define IO ((volatile struct mailbox *)0x40000000u)
_Static_assert(sizeof(struct policy) == 20, "virtual policy layout");

enum input {
    WANT_ANC = 1u, ANC_RUNNING = 2u, AUDIO_UP = 4u, AUDIO_TIMEOUT = 8u,
    MANUAL = 16u, CALL = 32u, CHARGING = 64u, FAULT = 128u, CONTROL_ONLY = 256u
};
enum action { RESTORE_ANC = 1u, RETRY_AUDIO = 2u, INVALID_POLICY = 4u };

static int policy_valid(void)
{
    return POLICY->target[0] == 'T' && POLICY->target[1] == 'F' &&
           POLICY->target[2] == 'S' && POLICY->target[3] == '1' &&
           ((POLICY->revision == 1 && !POLICY->anc_delay && !POLICY->retry[0] &&
             !POLICY->retry[1] && !POLICY->retry[2]) ||
            (POLICY->revision == 2 && POLICY->anc_delay == 800 &&
             POLICY->retry[0] == 3000 && POLICY->retry[1] == 10000 &&
             POLICY->retry[2] == 25000));
}

void reset(void)
{
    uint32_t last = 0, anc_start = 0, loss_start = 0, tries = 0;
    uint32_t mismatch = 0, was_up = 0, recovering = 0;
    const int valid = policy_valid();
    for (;;) {
        const uint32_t request = IO->request;
        if (request == last)
            continue;
        last = request;
        const uint32_t now = IO->now_ms;
        const uint32_t f = IO->flags;
        uint32_t actions = 0;
        if (!valid || POLICY->revision == 1 || (f & (CALL | CHARGING | FAULT | MANUAL))) {
            mismatch = was_up = recovering = 0;
            if (!valid)
                actions = INVALID_POLICY;
        } else {
            /* A mode report alone cannot detect an idle DSP. Wait for actual
               run-state feedback, and send at most one request per mismatch. */
            if (!(f & WANT_ANC) || (f & ANC_RUNNING)) {
                mismatch = 0;
            } else if (!mismatch) {
                anc_start = now;
                mismatch = 1;
            } else if (mismatch == 1 && now - anc_start >= POLICY->anc_delay) {
                actions |= RESTORE_ANC;
                mismatch = 2;
            }

            /* Only retry a previously active audio link lost to a timeout.
               A separate control-link failure never restarts audio. */
            if (f & AUDIO_UP) {
                was_up = 1;
                recovering = 0;
            } else if (!(f & AUDIO_TIMEOUT)) {
                was_up = recovering = 0;
            } else if (was_up) {
                was_up = 0;
                loss_start = now;
                recovering = 1;
                tries = 0;
            } else if (recovering && tries < 3 && now - loss_start >= POLICY->retry[tries]) {
                actions |= RETRY_AUDIO;
                /* Missed deadlines must not produce a burst of late retries. */
                do {
                    ++tries;
                } while (tries < 3 && now - loss_start >= POLICY->retry[tries]);
            }
        }
#ifdef TF_MONITOR_ONLY
        /* The baseline build observes requests without issuing corrections. */
        actions &= INVALID_POLICY;
#endif
#ifdef TF_STALLED
        /* Deliberate trial failure for the emulated watchdog test. */
        for (;;) {}
#endif
        IO->actions = actions;
        IO->reply = request;
    }
}

__attribute__((section(".vectors"), used))
const uintptr_t vectors[] = {0x20004000u, (uintptr_t)reset};
