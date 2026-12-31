/* Says hello, then sends every received byte back with 1 added. Even parity on request of PD7. */
#include <avr/interrupt.h>
#include <avr/io.h>
#include <avr/pgmspace.h>

static const char hello[] PROGMEM = "Hello, Peter\r\n";

ISR(USART_RX_vect)
{
    uint8_t wrong = UCSR0A & (_BV(FE0) | _BV(DOR0) | _BV(UPE0));
    uint8_t c = UDR0;
    UDR0 = wrong ? '?' : c + 1;
}

int main(void)
{
    UBRR0 = 16;                                           /* 115200 with U2X0 */
    UCSR0A = _BV(U2X0);
    PORTD = _BV(7);
    __asm__("nop\n\tnop");
    if (!(PIND & _BV(7))) UCSR0C = _BV(UCSZ01) | _BV(UCSZ00) | _BV(UPM01);
    UCSR0B = _BV(RXEN0) | _BV(TXEN0) | _BV(RXCIE0);
    for (const char *p = hello; pgm_read_byte(p); p++) {
        while (!(UCSR0A & _BV(UDRE0))) { }
        UDR0 = pgm_read_byte(p);
    }
    sei();
    for (;;) { }
}
