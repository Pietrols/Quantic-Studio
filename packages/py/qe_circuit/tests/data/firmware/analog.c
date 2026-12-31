/* Reads channel 0 against AVCC over and over and puts the upper 8 bits on port D; PB0 marks every conversion. PB1 is high while the value is above 512. */
#include <avr/io.h>

int main(void)
{
    DDRD = 0xff;
    DDRB = 0x03;
    ADMUX = _BV(REFS0);
    ADCSRA = _BV(ADEN) | _BV(ADPS2) | _BV(ADPS1) | _BV(ADPS0);
    for (;;) {
        ADCSRA |= _BV(ADSC);
        while (ADCSRA & _BV(ADSC)) { }
        uint16_t v = ADC;
        PORTD = v >> 2;
        if (v > 512) PORTB |= _BV(1); else PORTB &= ~_BV(1);
        PINB = _BV(0);
    }
}
