/* A voltage regulator in firmware, for the example firmware-voltage-regulator.json.

   Timer 1 makes pulses on PB1. A resistor and a capacitor turn their mean into a voltage. The ADC measures it on PC0, always at the
   same place of the pulse, so the ripple does not disturb. An integral controller then corrects the pulse width.

   Compile:  avr-gcc -mmcu=atmega328p -DF_CPU=16000000UL -Os -gdwarf-4 -std=gnu99 -Wall voltage-regulator.c -o voltage-regulator.elf
   Insert:   python -m qe_circuit firmware voltage-regulator.elf      gives the lines for the field `program` */
#include <avr/interrupt.h>
#include <avr/io.h>
#include <avr/sleep.h>

#define WANTED 512              /* 2.5 V of 5 V in 1024 steps */
#define SHARE  4                /* the controller adds error / 2^4 to the pulse width after every measurement */

volatile int16_t error;
volatile uint16_t width;
volatile uint16_t count;

ISR(ADC_vect)
{
    static int32_t sum;         /* pulse width times 2^SHARE; the small steps are not lost */

    TIFR1 = _BV(TOV1);          /* so that the next pulse can start the ADC again */
    error = WANTED - (int16_t)ADC;
    sum += error;
    if (sum < 0)
        sum = 0;
    if (sum > (1023L << SHARE))
        sum = 1023L << SHARE;   /* without this limit the sum would run away while the output cannot follow */
    width = sum >> SHARE;
    OCR1A = width;
    if (++count % 8 == 0)      /* now and then one letter: what a serial terminal shows */
        UDR0 = error > 2 ? '<' : error < -2 ? '>' : '=';
}

int main(void)
{
    DDRB = _BV(PB1);
    TCCR1A = _BV(COM1A1) | _BV(WGM11) | _BV(WGM10);             /* fast pulses with 10 bits: 16 MHz / 1024 = 15.6 kHz */
    TCCR1B = _BV(WGM12) | _BV(CS10);
    ADMUX = _BV(REFS0);                                         /* channel 0 against the supply */
    ADCSRB = _BV(ADTS2) | _BV(ADTS1);                           /* started by timer 1 at the beginning of a pulse */
    ADCSRA = _BV(ADEN) | _BV(ADATE) | _BV(ADIE) | _BV(ADPS2) | _BV(ADPS1) | _BV(ADPS0);
                                                                /* 125 kHz: one conversion takes 108 us, so every second pulse is measured */
    UBRR0 = 8;                                                  /* 115200 asked for, 111111 made */
    UCSR0B = _BV(TXEN0);
    sei();
    for (;;)
        sleep_mode();
}
