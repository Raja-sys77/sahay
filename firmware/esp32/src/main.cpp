/*
 * SAHAY Stage 3 ESP32 Peripheral Hub Firmware (v1.0.0)
 *
 * Pin map (Spec Section 15.3):
 *   GPIO  4 : IR LED TX via 1 kOhm + 2N2222 NPN + 47 Ohm (5 V supply)
 *   GPIO 34 : 38 kHz IR Receiver OUT (3.3 V, input-only)
 *   GPIO 21 : I2C SDA (BME280, 3.3 V)
 *   GPIO 22 : I2C SCL (BME280, 3.3 V)
 *   GPIO 18 : WS2812B 12-LED ring DIN via 330 Ohm (5 V, 30% max brightness)
 *   GPIO 26 : 12 V lamp low-side N-MOSFET gate via 100 Ohm + 10 kOhm pull-down
 *   GPIO 27 : Physical STOP override push button to GND (INPUT_PULLUP, 30 ms debounce)
 *   GPIO  2 : Onboard status LED (blinks on each serial command)
 *
 * Third-party library licenses:
 *   - IRremoteESP8266 : LGPL-2.1 (referenced via PlatformIO lib_deps)
 *   - Adafruit BME280 / Unified Sensor : BSD-3-Clause
 *   - FastLED : MIT
 *   - ArduinoJson : MIT
 *   - LittleFS : Apache-2.0 / BSD (ESP32 Arduino core)
 */

#include <Arduino.h>
#include <Wire.h>
#include <LittleFS.h>
#include <ArduinoJson.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BME280.h>
#include <FastLED.h>
#include <IRremoteESP8266.h>
#include <IRrecv.h>
#include <IRsend.h>
#include <IRutils.h>
#include <esp_timer.h>
#include <soc/gpio_reg.h>

static constexpr const char* FW_VERSION = "1.0.0";

// Pin definitions (Section 15.3)
static constexpr uint8_t PIN_IR_TX = 4;
static constexpr uint8_t PIN_IR_RX = 34;
static constexpr uint8_t PIN_I2C_SDA = 21;
static constexpr uint8_t PIN_I2C_SCL = 22;
static constexpr uint8_t PIN_RING_DATA = 18;
static constexpr uint8_t PIN_LAMP_GATE = 26;
static constexpr uint8_t PIN_OVERRIDE_BTN = 27;
static constexpr uint8_t PIN_STATUS_LED = 2;

// Ring constants (Section 15.7)
static constexpr uint16_t NUM_RING_LEDS = 12;
static constexpr uint8_t RING_MAX_BRIGHTNESS = 76;  // 30% of 255

// IR capture constants (Section 15.6)
static constexpr uint16_t IR_CAPTURE_BUF_SIZE = 1024;
static constexpr uint8_t IR_TIMEOUT_MS = 50;
static constexpr uint16_t IR_FREQ_KHZ = 38;

// Timing constants (Section 15.4)
static constexpr uint32_t DEBOUNCE_MS = 30;
static constexpr uint32_t HOST_TIMEOUT_MS = 5000;
static constexpr uint32_t TEMP_INTERVAL_MS = 5000;
static constexpr uint32_t RING_UPDATE_MS = 20;
static constexpr uint32_t IR_LEARN_TIMEOUT_MS = 10000;
static constexpr uint32_t STATUS_BLINK_MS = 40;
static constexpr uint16_t I2C_TIMEOUT_MS = 20;
static constexpr size_t SERIAL_LINE_MAX = 4096;

enum class RingState : uint8_t {
    IDLE = 0,
    LISTENING,
    ASKING,
    CONFIRMED,
    CANCELLED,
    SAFE_IDLE,
    OVERRIDE_SOLID
};

// Hardware objects
static CRGB ring_leds[NUM_RING_LEDS];
static Adafruit_BME280 bme;
static bool bme_ready = false;
static uint8_t bme_addr = 0;
static IRsend ir_tx(PIN_IR_TX);
static IRrecv ir_rx(PIN_IR_RX, IR_CAPTURE_BUF_SIZE, IR_TIMEOUT_MS, true);
static decode_results ir_results;

// Serial input buffer
static char serial_buf[SERIAL_LINE_MAX];
static size_t serial_pos = 0;

// Runtime state
static bool lamp_on = false;
static bool override_active = false;
static bool host_timed_out = false;
static uint32_t last_host_rx_ms = 0;
static uint32_t last_temp_ms = 0;
static uint32_t last_ring_ms = 0;

// Debounced button state & ISR latch
static int btn_last_raw = HIGH;
static int btn_stable = HIGH;
static uint32_t btn_last_change_ms = 0;
static portMUX_TYPE override_isr_mux = portMUX_INITIALIZER_UNLOCKED;
static volatile bool override_isr_latched = false;
static volatile uint32_t override_isr_fall_ms = 0;

static void pollOverrideButton(uint32_t now_ms);

static void ARDUINO_ISR_ATTR onOverrideBtnIsr() {
    // Cut the 12 V lamp MOSFET gate LOW immediately in hardware even during
    // IR transmission, I2C reads, or LittleFS writes.
    REG_WRITE(GPIO_OUT_W1TC_REG, (1UL << PIN_LAMP_GATE));
    const uint32_t isr_ms = static_cast<uint32_t>(esp_timer_get_time() / 1000LL);
    portENTER_CRITICAL_ISR(&override_isr_mux);
    if (!override_isr_latched) {
        override_isr_fall_ms = isr_ms;
        override_isr_latched = true;
    }
    portEXIT_CRITICAL_ISR(&override_isr_mux);
}

// Ring animation state
static RingState ring_state = RingState::IDLE;
static uint32_t ring_state_started_ms = 0;

// Status LED non-blocking pulse
static uint32_t status_led_off_ms = 0;

// Non-blocking IR learning state
static bool ir_learning = false;
static char ir_learn_name[48] = {0};
static int32_t ir_learn_cmd_id = 0;
static uint32_t ir_learn_deadline_ms = 0;

static void setLampOutput(bool on) {
    lamp_on = on;
    digitalWrite(PIN_LAMP_GATE, on ? HIGH : LOW);
}

static void setRingState(RingState next_state, uint32_t now_ms) {
    ring_state = next_state;
    ring_state_started_ms = now_ms;
}

static void emitJsonLine(const JsonDocument& doc) {
    serializeJson(doc, Serial);
    Serial.print('\n');
}

static void emitAck(const char* cmd, int32_t id, bool ok, const char* err = nullptr) {
    JsonDocument doc;
    doc["evt"] = "ack";
    doc["cmd"] = cmd;
    doc["id"] = id;
    doc["ok"] = ok;
    if (err != nullptr && err[0] != '\0') {
        doc["err"] = err;
    }
    emitJsonLine(doc);
}

static void emitOverrideEvent(bool pressed) {
    JsonDocument doc;
    doc["evt"] = "override";
    doc["pressed"] = pressed;
    emitJsonLine(doc);
}

static void emitErrorEvent(const char* what) {
    JsonDocument doc;
    doc["evt"] = "error";
    doc["what"] = what;
    emitJsonLine(doc);
}

static void triggerStatusBlink(uint32_t now_ms) {
    digitalWrite(PIN_STATUS_LED, HIGH);
    status_led_off_ms = now_ms + STATUS_BLINK_MS;
}

static bool sanitizeIrName(const char* raw, char* out, size_t out_len) {
    if (raw == nullptr || raw[0] == '\0') {
        return false;
    }
    size_t j = 0;
    for (size_t i = 0; raw[i] != '\0' && j + 1 < out_len; ++i) {
        char c = raw[i];
        if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
            (c >= '0' && c <= '9') || c == '_' || c == '-') {
            out[j++] = c;
        } else {
            return false;
        }
    }
    out[j] = '\0';
    return j > 0;
}

static bool saveIrTimingsToFs(const char* name, const uint16_t* us, size_t len) {
    if (!LittleFS.exists("/ir")) {
        LittleFS.mkdir("/ir");
    }
    char path[64];
    snprintf(path, sizeof(path), "/ir/%s.json", name);
    File f = LittleFS.open(path, FILE_WRITE);
    if (!f) {
        return false;
    }
    JsonDocument doc;
    doc["name"] = name;
    doc["freq_khz"] = IR_FREQ_KHZ;
    JsonArray arr = doc["us"].to<JsonArray>();
    for (size_t i = 0; i < len; ++i) {
        arr.add(us[i]);
    }
    serializeJson(doc, f);
    f.close();
    return true;
}

static bool sendIrCodeFromFs(const char* name, bool* aborted_by_override = nullptr) {
    if (aborted_by_override != nullptr) {
        *aborted_by_override = false;
    }
    char path[64];
    snprintf(path, sizeof(path), "/ir/%s.json", name);
    if (!LittleFS.exists(path)) {
        return false;
    }
    File f = LittleFS.open(path, FILE_READ);
    if (!f) {
        return false;
    }
    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, f);
    f.close();
    if (err || !doc["us"].is<JsonArray>()) {
        return false;
    }
    JsonArray arr = doc["us"].as<JsonArray>();
    size_t n = arr.size();
    if (n == 0 || n > IR_CAPTURE_BUF_SIZE) {
        return false;
    }
    static uint16_t raw_buf[IR_CAPTURE_BUF_SIZE];
    for (size_t i = 0; i < n; ++i) {
        raw_buf[i] = static_cast<uint16_t>(arr[i].as<uint32_t>());
    }
    ir_rx.disableIRIn();
    // Send raw frame entry-by-entry so a physical STOP override press aborts
    // long AC frames (often 70-150 ms) immediately between pulses.
    ir_tx.enableIROut(IR_FREQ_KHZ);
    bool aborted = false;
    for (size_t i = 0; i < n; ++i) {
        if (override_isr_latched || digitalRead(PIN_OVERRIDE_BTN) == LOW) {
            aborted = true;
            break;
        }
        if (i & 1U) {
            ir_tx.space(raw_buf[i]);
        } else {
            ir_tx.mark(raw_buf[i]);
        }
    }
    ir_tx.space(0);  // Ensure IR LED is OFF after completion or abort.
    ir_rx.enableIRIn();
    if (aborted && aborted_by_override != nullptr) {
        *aborted_by_override = true;
    }
    return !aborted;
}

static void handleOverridePressed(uint32_t now_ms) {
    override_active = true;
    setLampOutput(false);
    if (ir_learning) {
        ir_learning = false;
        emitAck("ir_learn", ir_learn_cmd_id, false, "override");
    }
    setRingState(RingState::OVERRIDE_SOLID, now_ms);
    fill_solid(ring_leds, NUM_RING_LEDS, CRGB::Red);
    FastLED.show();
    emitOverrideEvent(true);
}

static void handleOverrideReleased(uint32_t now_ms) {
    override_active = false;
    emitOverrideEvent(false);
    setRingState(host_timed_out ? RingState::SAFE_IDLE : RingState::IDLE, now_ms);
}

static void pollOverrideButton(uint32_t now_ms) {
    bool isr_latched = false;
    uint32_t isr_fall_ms = 0;
    portENTER_CRITICAL(&override_isr_mux);
    if (override_isr_latched) {
        isr_latched = true;
        isr_fall_ms = override_isr_fall_ms;
        override_isr_latched = false;
    }
    portEXIT_CRITICAL(&override_isr_mux);

    if (isr_latched) {
        // Keep software state aligned with the hardware lamp shutoff done in ISR.
        setLampOutput(false);
    }

    int raw = digitalRead(PIN_OVERRIDE_BTN);
    if (isr_latched && raw == LOW && btn_last_raw == HIGH) {
        btn_last_raw = LOW;
        btn_last_change_ms = isr_fall_ms;
    } else if (raw != btn_last_raw) {
        btn_last_raw = raw;
        btn_last_change_ms = now_ms;
    }
    if (static_cast<int32_t>(now_ms - btn_last_change_ms) >= static_cast<int32_t>(DEBOUNCE_MS) &&
        raw != btn_stable) {
        btn_stable = raw;
        if (btn_stable == LOW && !override_active) {
            handleOverridePressed(now_ms);
        } else if (btn_stable == HIGH && override_active) {
            handleOverrideReleased(now_ms);
        }
    }
}

static void updateRingAnimation(uint32_t now_ms) {
    if ((now_ms - last_ring_ms) < RING_UPDATE_MS) {
        return;
    }
    last_ring_ms = now_ms;
    uint32_t elapsed = now_ms - ring_state_started_ms;

    switch (ring_state) {
        case RingState::IDLE:
            fill_solid(ring_leds, NUM_RING_LEDS, CRGB::Black);
            break;

        case RingState::LISTENING:
            if (elapsed < 250) {
                fill_solid(ring_leds, NUM_RING_LEDS, CRGB::White);
            } else {
                setRingState(RingState::IDLE, now_ms);
                fill_solid(ring_leds, NUM_RING_LEDS, CRGB::Black);
            }
            break;

        case RingState::ASKING: {
            // 1 Hz amber slow pulse (period = 1000 ms)
            uint32_t phase = elapsed % 1000;
            uint8_t level = (phase < 500)
                ? static_cast<uint8_t>((phase * 255UL) / 500UL)
                : static_cast<uint8_t>(((1000 - phase) * 255UL) / 500UL);
            CRGB c = CRGB(255, 160, 0);
            c.nscale8_video(level);
            fill_solid(ring_leds, NUM_RING_LEDS, c);
            break;
        }

        case RingState::CONFIRMED:
            if (elapsed < 3000) {
                fill_solid(ring_leds, NUM_RING_LEDS, CRGB::Green);
            } else {
                setRingState(RingState::IDLE, now_ms);
                fill_solid(ring_leds, NUM_RING_LEDS, CRGB::Black);
            }
            break;

        case RingState::CANCELLED:
            if (elapsed < 350) {
                CRGB c = CRGB::White;
                c.nscale8_video(64);
                fill_solid(ring_leds, NUM_RING_LEDS, c);
            } else {
                setRingState(RingState::IDLE, now_ms);
                fill_solid(ring_leds, NUM_RING_LEDS, CRGB::Black);
            }
            break;

        case RingState::SAFE_IDLE: {
            // 0.5 Hz red slow pulse (period = 2000 ms)
            uint32_t phase = elapsed % 2000;
            uint8_t level = (phase < 1000)
                ? static_cast<uint8_t>((phase * 255UL) / 1000UL)
                : static_cast<uint8_t>(((2000 - phase) * 255UL) / 1000UL);
            CRGB c = CRGB::Red;
            c.nscale8_video(level);
            fill_solid(ring_leds, NUM_RING_LEDS, c);
            break;
        }

        case RingState::OVERRIDE_SOLID:
            fill_solid(ring_leds, NUM_RING_LEDS, CRGB::Red);
            break;
    }

    FastLED.show();
}

static void handleCommandLine(const char* line, uint32_t now_ms) {
    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, line);
    if (err || !doc["cmd"].is<const char*>()) {
        emitErrorEvent("bad_json");
        return;
    }

    const char* cmd = doc["cmd"];
    int32_t cmd_id = doc["id"] | 0;

    // Any valid JSON line from the Jetson refreshes the host link timer
    last_host_rx_ms = now_ms;
    triggerStatusBlink(now_ms);

    if (strcmp(cmd, "ping") == 0) {
        if (host_timed_out) {
            host_timed_out = false;
            if (!override_active && ring_state == RingState::SAFE_IDLE) {
                setRingState(RingState::IDLE, now_ms);
            }
        }
        JsonDocument pong;
        pong["evt"] = "pong";
        pong["id"] = cmd_id;
        emitJsonLine(pong);
        return;
    }

    if (strcmp(cmd, "ir_list") == 0) {
        JsonDocument resp;
        resp["evt"] = "ir_codes";
        JsonArray names = resp["names"].to<JsonArray>();
        File root = LittleFS.open("/ir");
        if (root && root.isDirectory()) {
            File file = root.openNextFile();
            while (file) {
                String fname = String(file.name());
                int slash = fname.lastIndexOf('/');
                if (slash >= 0) {
                    fname = fname.substring(slash + 1);
                }
                if (fname.endsWith(".json")) {
                    fname.remove(fname.length() - 5);
                    names.add(fname);
                }
                file = root.openNextFile();
            }
        }
        emitJsonLine(resp);
        emitAck(cmd, cmd_id, true);
        return;
    }

    // Physical STOP override rejects all actuation and state-changing commands
    if (override_active) {
        emitAck(cmd, cmd_id, false, "override");
        return;
    }

    if (strcmp(cmd, "lamp") == 0) {
        if (!doc["on"].is<bool>()) {
            emitAck(cmd, cmd_id, false, "missing_on");
            return;
        }
        bool target_on = doc["on"].as<bool>();
        setLampOutput(target_on);
        emitAck(cmd, cmd_id, true);
        return;
    }

    if (strcmp(cmd, "ring") == 0) {
        const char* state = doc["state"] | "";
        if (strcmp(state, "idle") == 0) {
            setRingState(RingState::IDLE, now_ms);
        } else if (strcmp(state, "listening") == 0) {
            setRingState(RingState::LISTENING, now_ms);
        } else if (strcmp(state, "asking") == 0) {
            setRingState(RingState::ASKING, now_ms);
        } else if (strcmp(state, "confirmed") == 0) {
            setRingState(RingState::CONFIRMED, now_ms);
        } else if (strcmp(state, "cancelled") == 0) {
            setRingState(RingState::CANCELLED, now_ms);
        } else if (strcmp(state, "safe_idle") == 0) {
            setRingState(RingState::SAFE_IDLE, now_ms);
        } else {
            emitAck(cmd, cmd_id, false, "unknown_state");
            return;
        }
        emitAck(cmd, cmd_id, true);
        return;
    }

    if (strcmp(cmd, "ir_send") == 0) {
        char safe_name[48];
        if (!sanitizeIrName(doc["code"] | "", safe_name, sizeof(safe_name))) {
            emitAck(cmd, cmd_id, false, "invalid_code");
            return;
        }
        bool aborted = false;
        if (!sendIrCodeFromFs(safe_name, &aborted)) {
            if (aborted) {
                pollOverrideButton(millis());
                emitAck(cmd, cmd_id, false, "override");
            } else {
                emitAck(cmd, cmd_id, false, "unknown_code");
            }
            return;
        }
        emitAck(cmd, cmd_id, true);
        return;
    }

    if (strcmp(cmd, "ir_store") == 0) {
        char safe_name[48];
        if (!sanitizeIrName(doc["name"] | "", safe_name, sizeof(safe_name)) ||
            !doc["us"].is<JsonArray>()) {
            emitAck(cmd, cmd_id, false, "invalid_args");
            return;
        }
        JsonArray arr = doc["us"].as<JsonArray>();
        size_t n = arr.size();
        if (n == 0 || n > IR_CAPTURE_BUF_SIZE) {
            emitAck(cmd, cmd_id, false, "invalid_len");
            return;
        }
        static uint16_t store_buf[IR_CAPTURE_BUF_SIZE];
        for (size_t i = 0; i < n; ++i) {
            store_buf[i] = static_cast<uint16_t>(arr[i].as<uint32_t>());
        }
        bool saved = saveIrTimingsToFs(safe_name, store_buf, n);
        emitAck(cmd, cmd_id, saved, saved ? nullptr : "fs_write_failed");
        return;
    }

    if (strcmp(cmd, "ir_learn") == 0) {
        char safe_name[48];
        if (!sanitizeIrName(doc["name"] | "", safe_name, sizeof(safe_name))) {
            emitAck(cmd, cmd_id, false, "invalid_name");
            return;
        }
        ir_learning = true;
        strncpy(ir_learn_name, safe_name, sizeof(ir_learn_name) - 1);
        ir_learn_name[sizeof(ir_learn_name) - 1] = '\0';
        ir_learn_cmd_id = cmd_id;
        ir_learn_deadline_ms = now_ms + IR_LEARN_TIMEOUT_MS;
        ir_rx.resume();
        return;
    }

    emitAck(cmd, cmd_id, false, "unknown_cmd");
}

static void pollSerial(uint32_t now_ms) {
    while (Serial.available() > 0) {
        int ch = Serial.read();
        if (ch < 0) {
            break;
        }
        if (ch == '\r') {
            continue;
        }
        if (ch == '\n') {
            serial_buf[serial_pos] = '\0';
            if (serial_pos > 0) {
                handleCommandLine(serial_buf, now_ms);
                pollOverrideButton(millis());
            }
            serial_pos = 0;
        } else if (serial_pos + 1 < SERIAL_LINE_MAX) {
            serial_buf[serial_pos++] = static_cast<char>(ch);
        } else {
            serial_pos = 0;
            emitErrorEvent("line_too_long");
        }
    }
}

static void pollIrLearn(uint32_t now_ms) {
    if (!ir_learning) {
        return;
    }
    if (ir_rx.decode(&ir_results)) {
        uint16_t* raw_ptr = resultToRawArray(&ir_results);
        uint16_t raw_len = getCorrectedRawLength(&ir_results);
        if (raw_ptr != nullptr && raw_len > 0) {
            bool saved = saveIrTimingsToFs(ir_learn_name, raw_ptr, raw_len);
            JsonDocument evt;
            evt["evt"] = "ir_learned";
            evt["name"] = ir_learn_name;
            evt["len"] = raw_len;
            JsonArray arr = evt["us"].to<JsonArray>();
            for (uint16_t i = 0; i < raw_len; ++i) {
                arr.add(raw_ptr[i]);
            }
            emitJsonLine(evt);
            emitAck("ir_learn", ir_learn_cmd_id, saved, saved ? nullptr : "fs_write_failed");
            delete[] raw_ptr;
            ir_learning = false;
            ir_rx.resume();
            return;
        }
        if (raw_ptr != nullptr) {
            delete[] raw_ptr;
        }
        ir_rx.resume();
    }
    if (static_cast<int32_t>(now_ms - ir_learn_deadline_ms) >= 0) {
        ir_learning = false;
        JsonDocument evt;
        evt["evt"] = "ir_learn_timeout";
        evt["name"] = ir_learn_name;
        emitJsonLine(evt);
        emitAck("ir_learn", ir_learn_cmd_id, false, "timeout");
    }
}

static void pollBme280(uint32_t now_ms) {
    if ((now_ms - last_temp_ms) < TEMP_INTERVAL_MS) {
        return;
    }
    last_temp_ms = now_ms;
    if (!bme_ready || bme_addr == 0) {
        emitErrorEvent("bme280_missing");
        return;
    }
    // Probe bus presence first (bounded by Wire.setTimeOut(I2C_TIMEOUT_MS))
    // so a disconnected sensor fails in <= 20 ms instead of multiple timeouts.
    Wire.beginTransmission(bme_addr);
    if (Wire.endTransmission() != 0) {
        emitErrorEvent("bme280_missing");
        return;
    }
    float temp_c = bme.readTemperature();
    pollOverrideButton(millis());
    if (isnan(temp_c)) {
        emitErrorEvent("bme280_missing");
        return;
    }
    float hum = bme.readHumidity();
    pollOverrideButton(millis());
    if (isnan(hum)) {
        emitErrorEvent("bme280_missing");
        return;
    }
    JsonDocument doc;
    doc["evt"] = "temp";
    doc["c"] = serialized(String(temp_c, 1));
    doc["h"] = serialized(String(hum, 1));
    emitJsonLine(doc);
}

static void checkHostTimeout(uint32_t now_ms) {
    if (!host_timed_out && (now_ms - last_host_rx_ms) >= HOST_TIMEOUT_MS) {
        host_timed_out = true;
        setLampOutput(false);
        if (!override_active) {
            setRingState(RingState::SAFE_IDLE, now_ms);
        }
    }
}

void setup() {
    pinMode(PIN_LAMP_GATE, OUTPUT);
    setLampOutput(false);

    pinMode(PIN_STATUS_LED, OUTPUT);
    digitalWrite(PIN_STATUS_LED, LOW);

    pinMode(PIN_OVERRIDE_BTN, INPUT_PULLUP);
    btn_last_raw = digitalRead(PIN_OVERRIDE_BTN);
    btn_stable = btn_last_raw;
    attachInterrupt(digitalPinToInterrupt(PIN_OVERRIDE_BTN), onOverrideBtnIsr, FALLING);

    Serial.begin(115200);

    FastLED.addLeds<WS2812B, PIN_RING_DATA, GRB>(ring_leds, NUM_RING_LEDS);
    FastLED.setBrightness(RING_MAX_BRIGHTNESS);
    fill_solid(ring_leds, NUM_RING_LEDS, CRGB::Black);
    FastLED.show();

    LittleFS.begin(true);

    Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
    Wire.setTimeOut(I2C_TIMEOUT_MS);
    if (bme.begin(0x76, &Wire)) {
        bme_addr = 0x76;
        bme_ready = true;
    } else if (bme.begin(0x77, &Wire)) {
        bme_addr = 0x77;
        bme_ready = true;
    } else {
        bme_ready = false;
        emitErrorEvent("bme280_missing");
    }

    ir_tx.begin();
    ir_rx.enableIRIn();

    uint32_t now_ms = millis();
    last_host_rx_ms = now_ms;
    last_temp_ms = now_ms;
    last_ring_ms = now_ms;

    if (btn_stable == LOW) {
        handleOverridePressed(now_ms);
    }

    JsonDocument boot_evt;
    boot_evt["evt"] = "boot";
    boot_evt["fw"] = FW_VERSION;
    emitJsonLine(boot_evt);
}

void loop() {
    uint32_t now_ms = millis();

    pollOverrideButton(now_ms);
    pollSerial(now_ms);
    pollIrLearn(now_ms);
    pollBme280(now_ms);
    checkHostTimeout(now_ms);
    updateRingAnimation(now_ms);

    if (status_led_off_ms != 0 && static_cast<int32_t>(now_ms - status_led_off_ms) >= 0) {
        digitalWrite(PIN_STATUS_LED, LOW);
        status_led_off_ms = 0;
    }
}
