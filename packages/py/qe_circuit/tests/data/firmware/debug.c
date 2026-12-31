/* For the debugger: a function that is called ten times, globals of several kinds, a structure. */
#include <avr/io.h>
#include <stdint.h>

struct point { int16_t x; uint8_t y; };

volatile uint8_t count;
volatile int16_t total = -5;
volatile struct point here = { 3, 4 };
volatile uint16_t list[4] = { 1, 2, 3, 4 };
volatile float ratio = 0.5f;

__attribute__((noinline)) int16_t add(int16_t a, uint8_t b)
{
    int16_t sum = a + b;
    return sum;
}

int main(void)
{
    for (count = 0; count < 10; count++) {
        total = add(total, count);
        here.x += 2;
        list[count & 3] = total;
    }
    ratio = total;
    DDRB = 0xff;
    PORTB = 0x55;
    for (;;) { }
}
