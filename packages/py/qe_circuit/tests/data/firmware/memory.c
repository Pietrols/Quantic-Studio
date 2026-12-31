/* Counts its starts in the EEPROM and says the count and the reason of the start. The watchdog ends every life after 16 ms, until the third one, which sleeps. */
#include <avr/eeprom.h>
#include <avr/interrupt.h>
#include <avr/io.h>
#include <avr/sleep.h>
#include <avr/wdt.h>

ISR(WDT_vect) { PINB = _BV(0); }

static void say(uint8_t c) { while (!(UCSR0A & _BV(UDRE0))) { } UDR0 = c; }

int main(void)
{
    uint8_t why = MCUSR;
    MCUSR = 0;
    wdt_disable();
    DDRB = 1;
    UBRR0 = 0;
    UCSR0B = _BV(TXEN0);
    uint8_t n = eeprom_read_byte((uint8_t *)5) + 1;
    eeprom_write_byte((uint8_t *)5, n);
    eeprom_busy_wait();
    say(n);
    say(why);
    if (n < 3) { wdt_enable(WDTO_15MS); for (;;) { } }
    cli();
    WDTCSR = _BV(WDCE) | _BV(WDE);
    WDTCSR = _BV(WDIE);                                    /* only an interrupt, every 16 ms */
    sei();
    set_sleep_mode(SLEEP_MODE_PWR_DOWN);
    for (;;) sleep_mode();
}
