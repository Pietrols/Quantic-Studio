# A level transmitter with a broken wire

One controller, one task, one program: a pump between two levels. Copy the folder into your project root, open it and choose the tab PLC.

The transmitter LT101 sends 4 to 20 mA for 0 to 4 m. The card of this example gives one raw count for each microampere, so 4000 is 0 m and 20000 is 4 m.
Look at the two cards under "1 Controllers": what the channel does is written there.

1. Run "The wire breaks". At 5000 ms the raw value falls to 0. Without the limit "bad below 3000" this would be a level of -1 m, and below the stop level, so
   nobody would see that anything is wrong. With it, `LT101_Good` becomes FALSE, the pump stops, and a message stays until the reset button is pressed.
2. Look at `LT101_Level` after 1000 ms. The level jumps to 3.2 m, but the pump starts only at 2000 ms. That is the price of the filter.
3. Run "No new values arrive". The last value, 3.5 m, looks perfectly good while the sump is nearly empty. After 3000 ms the value counts as stale and the pump stops.
   For these three seconds the pump ran on a level that was not true any more. That is the price of a long stale time.
4. Delete the limits of LT101, run the first study again, and compare.

All numbers are invented for teaching. Take yours from the data sheets of your card and your transmitter. Nothing here is a safety function: a pump that must not run dry needs
a protection that does not depend on this program.

More: `docs/learning/analog-signals-and-quality.md`, `docs/specs/controller-channels.md`.
