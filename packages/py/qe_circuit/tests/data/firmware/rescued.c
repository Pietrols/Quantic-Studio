/* Runs towards an instruction that does not exist, about 190 us after the start. A falling edge at INT0 before that keeps it away for good. */
#include <avr/io.h>
#include <avr/interrupt.h>
#include <util/delay.h>

ISR(INT0_vect)
{
    PORTB = 1;
    for (;;) { }
}

int main(void)
{
    DDRB = 1;
    EICRA = _BV(ISC01);
    EIMSK = _BV(INT0);
    sei();
    _delay_us(190);
    __asm__(".word 0xffff");
}
