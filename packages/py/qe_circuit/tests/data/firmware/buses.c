/* SPI master in mode 0 sends 0xA5, 0x3C and reads what comes back. TWI master writes 3 bytes into a memory at address 0x50 and reads them back. The results go to the serial port. */
#include <avr/io.h>

static void say(uint8_t c) { while (!(UCSR0A & _BV(UDRE0))) { } UDR0 = c; }
static uint8_t spi(uint8_t v) { SPDR = v; while (!(SPSR & _BV(SPIF))) { } return SPDR; }
static uint8_t twi(uint8_t control) { TWCR = control | _BV(TWINT) | _BV(TWEN); while (!(TWCR & _BV(TWINT))) { } return TWSR & 0xf8; }
static uint8_t send(uint8_t v) { TWDR = v; return twi(0); }

int main(void)
{
    UBRR0 = 0;
    UCSR0B = _BV(TXEN0);
    DDRB = _BV(2) | _BV(3) | _BV(5);
    SPCR = _BV(SPE) | _BV(MSTR) | _BV(SPR0);
    PORTB &= ~_BV(2);
    say(spi(0xa5));
    say(spi(0x3c));
    PORTB |= _BV(2);
    TWBR = 72;                                             /* 100 kHz */
    say(twi(_BV(TWSTA)));
    say(send(0xa0));
    say(send(0x10));
    say(send(11)); say(send(22)); say(send(33));
    TWCR = _BV(TWINT) | _BV(TWEN) | _BV(TWSTO);
    while (TWCR & _BV(TWSTO)) { }
    twi(_BV(TWSTA));
    send(0xa0);
    send(0x10);
    say(twi(_BV(TWSTA)));
    say(send(0xa1));
    say(twi(_BV(TWEA))); say(TWDR);
    twi(_BV(TWEA)); say(TWDR);
    say(twi(0)); say(TWDR);
    TWCR = _BV(TWINT) | _BV(TWEN) | _BV(TWSTO);
    while (TWCR & _BV(TWSTO)) { }
    twi(_BV(TWSTA));
    say(send(0x42));                                       /* nobody lives there */
    TWCR = _BV(TWINT) | _BV(TWEN) | _BV(TWSTO);
    say('.');
    for (;;) { }
}
