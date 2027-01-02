/* One pin toggled by a loop whose cycles are known, one by hand-made pulses of single cycles. */
#include <avr/io.h>
#include <util/delay.h>

int main(void)
{
    DDRB = _BV(5) | _BV(0);
    for (;;) {
        PORTB |= _BV(5);
        _delay_us(100);
        PORTB &= ~_BV(5);
        _delay_us(50);
        PINB = _BV(0);              /* a one written to PIN toggles */
    }
}
