/* INT0 on a falling edge counts in port B, a change of PC3 toggles PB7, timer 1 captures edges at PB0 and puts the distance on the serial port as two bytes. */
#include <avr/interrupt.h>
#include <avr/io.h>
#include <avr/sleep.h>

static volatile uint16_t last, width;
static volatile uint8_t fresh;

ISR(INT0_vect) { uint8_t n = ((PORTB >> 1) + 1) & 7; PORTB = (PORTB & 0x81) | n << 1; }
ISR(PCINT1_vect) { PINB = _BV(7); }
ISR(TIMER1_CAPT_vect) { uint16_t now = ICR1; width = now - last; last = now; fresh = 1; }

int main(void)
{
    DDRB = 0x8e;
    PORTD = _BV(2);
    EICRA = _BV(ISC01);
    EIMSK = _BV(INT0);
    PCICR = _BV(PCIE1);
    PCMSK1 = _BV(PCINT11);
    TCCR1B = _BV(ICES1) | _BV(CS10);
    TIMSK1 = _BV(ICIE1);
    UBRR0 = 0;
    UCSR0B = _BV(TXEN0);
    set_sleep_mode(SLEEP_MODE_IDLE);
    sei();
    for (;;) {
        sleep_mode();
        if (fresh) {
            fresh = 0;
            uint16_t w = width;
            UDR0 = w >> 8;
            while (!(UCSR0A & _BV(UDRE0))) { }
            UDR0 = w;
        }
    }
}
