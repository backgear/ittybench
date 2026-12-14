#pragma once
#include <cstdint>
namespace Motate {
extern uint32_t host_ms;
inline void delay(uint32_t) {}
inline struct HostSysTickTimer { uint32_t getValue() const { return host_ms; } } SysTickTimer;
struct Timeout {
    uint32_t end = 0; bool active = false;
    void set(uint32_t ms) { end = host_ms + ms; active = true; }
    void clear() { active = false; }
    bool isPast() const { return active && int32_t(host_ms-end) >= 0; }
    bool isSet() const { return active; }
};
}
