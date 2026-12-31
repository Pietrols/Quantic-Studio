/* Timer 0: fast PWM on OC0A and OC0B. Timer 1: phase correct PWM with ICR1 as top on OC1A, inverted on OC1B. Timer 2: CTC, OC2A toggles.
   Overflows of timer 0 are counted in an interrupt that moves PC0. */
#include <avr/interrupt.h>
#include <avr/io.h>

ISR(TIMER0_OVF_vect) { PINC = _BV(0); }

int main(void)
{
    DDRB = 0x0e;
    DDRC = 0x01;
    DDRD = 0x60;
    OCR0A = 63;
    OCR0B = 191;
    TCCR0A = _BV(COM0A1) | _BV(COM0B1) | _BV(WGM01) | _BV(WGM00);
    TCCR0B = _BV(CS01);                                   /* 16 MHz / 8 / 256 */
    TIMSK0 = _BV(TOIE0);
    TCCR1A = _BV(COM1A1) | _BV(COM1B1) | _BV(COM1B0) | _BV(WGM11);
    TCCR1B = _BV(WGM13);                                  /* first the mode: before that ICR1 cannot be written */
    ICR1 = 1000;
    OCR1A = 250;
    OCR1B = 250;
    TCCR1B |= _BV(CS10);                                  /* 16 MHz / 2000 */
    OCR2A = 99;
    TCCR2A = _BV(COM2A0) | _BV(WGM21);
    TCCR2B = _BV(CS21);                                   /* 16 MHz / 8 / 200 */
    sei();
    for (;;) { }
}
