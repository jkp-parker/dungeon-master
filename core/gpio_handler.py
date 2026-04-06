# gpio_handler.py — Push-to-Talk button handler for the AI Dungeon Master
#
# In DEV_MODE (Windows): Uses the keyboard library to detect SPACEBAR press/release
# In production (Jetson): Uses Jetson.GPIO for the physical arcade button on pin 18
#
# The GPIO handler exposes two callbacks:
#   on_ptt_press  — called when the button is pressed (start recording)
#   on_ptt_release — called when the button is released (stop recording, trigger STT)
#
# Usage:
#   from core.gpio_handler import PTTHandler
#   ptt = PTTHandler(on_press=start_recording, on_release=stop_recording)
#   ptt.start()    # begins listening for button events
#   ptt.cleanup()  # release resources on shutdown

import logging
import threading

from config import DEV_MODE, PTT_PIN, LED_PIN

logger = logging.getLogger(__name__)


class PTTHandler:
    """
    Push-to-Talk button handler with platform abstraction.

    On Windows (DEV_MODE=True): Listens for SPACEBAR hold/release.
    On Jetson (DEV_MODE=False): Listens for GPIO pin 18 going LOW (active low
    with 10k pull-up resistor).
    """

    def __init__(self, on_press=None, on_release=None):
        """
        Initialize the PTT handler.

        Args:
            on_press: Callback function called when PTT button is pressed.
                      Used to start audio recording and update UI.
            on_release: Callback function called when PTT button is released.
                        Used to stop recording and trigger the STT pipeline.
        """
        self.on_press = on_press
        self.on_release = on_release
        self._pressed = False  # Track current button state to avoid repeat events
        self._running = False
        self._suppress_until = 0  # Timestamp to suppress rapid key events

    def start(self):
        """
        Start listening for PTT button events.

        In DEV_MODE, this hooks the keyboard library to watch for SPACE.
        In production, this sets up Jetson.GPIO interrupts.
        """
        self._running = True

        if DEV_MODE:
            self._start_keyboard()
        else:
            self._start_gpio()

    def _start_keyboard(self):
        """
        DEV_MODE: Use the keyboard library to mock PTT with SPACEBAR.

        The keyboard library works on Windows without root. We listen for
        the space key being pressed and released.
        """
        try:
            import keyboard
        except ImportError:
            logger.error(
                "keyboard library not installed. "
                "Install it with: pip install keyboard"
            )
            return

        logger.info("PTT: Using SPACEBAR as push-to-talk (DEV_MODE)")

        def on_key_event(event):
            if event.name != "space":
                return

            import time
            now = time.time()

            # Suppress rapid-fire events (Windows key repeat can flood us)
            if now < self._suppress_until:
                return

            if event.event_type == "down" and not self._pressed:
                # Space pressed — start recording
                self._pressed = True
                logger.debug("PTT: SPACE pressed (recording starts)")
                if self.on_press:
                    self.on_press()

            elif event.event_type == "up" and self._pressed:
                # Space released — stop recording
                self._pressed = False
                # Suppress events for 300ms to avoid key-repeat bouncing
                self._suppress_until = now + 0.3
                logger.debug("PTT: SPACE released (recording stops)")
                if self.on_release:
                    self.on_release()

        keyboard.hook(on_key_event)

    def _start_gpio(self):
        """
        PRODUCTION: Use Jetson.GPIO for the physical arcade button.

        Pin 18 is configured as input with a 10k external pull-up resistor.
        The button pulls the pin LOW when pressed (active low).
        Pin 24 is configured as output to control the button LED.

        This runs GPIO event detection in a background thread so it doesn't
        block the main pygame loop.
        """
        try:
            import Jetson.GPIO as GPIO
        except ImportError:
            logger.error(
                "Jetson.GPIO not available. Are you running on a Jetson? "
                "Install with: pip install Jetson.GPIO"
            )
            return

        logger.info("PTT: Using GPIO pin %d for push-to-talk", PTT_PIN)

        # Set up GPIO pins
        GPIO.setmode(GPIO.BCM)
        GPIO.setup(PTT_PIN, GPIO.IN, pull_up_down=GPIO.PUD_UP)  # Input with pull-up
        GPIO.setup(LED_PIN, GPIO.OUT, initial=GPIO.LOW)          # LED off initially

        def gpio_callback(channel):
            """Called on both rising and falling edges of the PTT pin."""
            if GPIO.input(PTT_PIN) == GPIO.LOW:
                # Button pressed (active low)
                if not self._pressed:
                    self._pressed = True
                    GPIO.output(LED_PIN, GPIO.HIGH)  # LED on while listening
                    logger.debug("PTT: Button pressed (recording starts)")
                    if self.on_press:
                        self.on_press()
            else:
                # Button released
                if self._pressed:
                    self._pressed = False
                    GPIO.output(LED_PIN, GPIO.LOW)  # LED off
                    logger.debug("PTT: Button released (recording stops)")
                    if self.on_release:
                        self.on_release()

        # Detect both edges so we catch press and release
        GPIO.add_event_detect(
            PTT_PIN,
            GPIO.BOTH,
            callback=gpio_callback,
            bouncetime=50,  # 50ms debounce for physical button
        )

    def set_led(self, on: bool):
        """
        Set the button LED state (production only).

        In DEV_MODE this does nothing. On Jetson it controls the LED
        on GPIO pin 24.

        Args:
            on: True to turn LED on, False to turn it off.
        """
        if DEV_MODE:
            return

        try:
            import Jetson.GPIO as GPIO
            GPIO.output(LED_PIN, GPIO.HIGH if on else GPIO.LOW)
        except Exception as e:
            logger.warning("Failed to set LED: %s", e)

    def cleanup(self):
        """
        Release all resources on shutdown.

        In DEV_MODE: unhooks keyboard events.
        In production: cleans up GPIO pins.
        """
        self._running = False

        if DEV_MODE:
            try:
                import keyboard
                keyboard.unhook_all()
                logger.info("PTT: Keyboard hooks removed.")
            except Exception:
                pass
        else:
            try:
                import Jetson.GPIO as GPIO
                GPIO.output(LED_PIN, GPIO.LOW)  # Make sure LED is off
                GPIO.cleanup()
                logger.info("PTT: GPIO cleaned up.")
            except Exception:
                pass
