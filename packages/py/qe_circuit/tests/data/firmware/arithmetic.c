/* Calculates without end: whole numbers, products and a floating point sum. For the speed measurement. */
#include <avr/io.h>

volatile uint16_t out;

int main(void)
{
    uint16_t x = 1;
    float sum = 0;

    for (;;) {
        for (uint8_t k = 0; k < 100; k++)
            x = x * 25173u + 13849u;
        sum = sum * 0.5f + x;
        out = (uint16_t)sum;
    }
}
