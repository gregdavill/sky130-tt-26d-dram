## How it works

A 1 kbit (32 rows x 32 bits) DRAM built from all-NMOS 3T gain cells (write device,
storage device, read access device; 2.1 um^2 per bit), generated with Chips4Makers
c4m-flexmem / PDKMaster. The data is the charge on the gate of the storage device; a
read does not disturb it. The read is inverting: a stored '1' discharges the
precharged read bit line. The column periphery (precharge, sense inverter, write
driver per column) is built from sky130_fd_sc_hd cells inside the DRAM macro.

The controller precharges the read bit lines, raises the read word line for a
programmable window, writes rows back (byte writes are read-modify-write) and
refreshes one row every 2^(k+4) clocks. A test engine writes a pattern to the whole
array, waits 2^p clocks (with or without refresh), reads it back and counts the
failing bits, recording the first failing row and column.

### Register interface

Set the address on `uio[3:0]`, the data on `ui_in`, and pulse `uio[4]` to write. `uo_out`
always shows the addressed register. `uio[6]` is busy, `uio[7]` a one clock trigger.
Hold address and data for three clocks after the strobe; for DATA hold `ui_in` until
busy is low.

| Addr | Name   | Access | Function |
|------|--------|--------|----------|
| 0    | ROW    | rw | [4:0] row |
| 1    | BYTE   | rw | [1:0] byte (columns 8*BYTE+7..8*BYTE) |
| 2    | DATA   | w  | write byte BYTE of ROW, then BYTE+1 |
|      |        | r  | byte of the last read |
| 3    | CMD    | w  | [1] read, [2] start test, [3] clear test results |
|      |        | r  | status {busy, test running, test done, fail, 0000} |
| 5    | CTRL   | rw | [0] refresh enable (reset 1), [1] continuous read of ROW/BYTE, [2] trigger on refresh ticks (else on access / test done), [5:3] refresh interval k |
| 6    | TIMING | rw | [3:0] read window: rwl high for N+2 clocks (reset 4); writes pulse wwl for 4 clocks |
| 7    | TCFG   | rw | [1:0] pattern (ones, zeros, checkerboard, inverse), [7:3] pause p: 2^p clocks (max 23) |
| 8, 9 | ERR    | r  | failing bit count [7:0], [10:8] |
| 10   | FROW   | r  | {valid, 00, first failing row} |
| 11   | FCOL   | r  | {000, first failing column} |
| 15   | ID     | r  | 0xD3 |

## How to test

1. Read register 15: expect 0xD3.
2. Write and read back: ROW=3, BYTE=0, then four DATA writes (bytes 0..3). Set BYTE=0,
   CMD=0x02, wait for busy low, read DATA.
3. Scope demo (bit decay): write 0xFF to a byte, set CTRL=0x02 (refresh off,
   continuous read), trigger on `uio[7]` and watch `uo_out` (address 2) bits fall to 0
   as the cells lose their charge. Expected retention is tens of ms at room temperature
   and much shorter when warm; with CTRL=0x03 (refresh on) the data stays.
4. Retention map: TCFG = {p, 0, pattern}, CMD=0x04, wait for status "test done", read
   ERR, FROW, FCOL. Sweep p with refresh off (CTRL=0x00) to find the retention time
   distribution; slow the clock to extend the pause beyond 0.17 s.
5. Read margin: sweep TIMING (read window) and look for read errors with the test
   engine and no pause.

### Operating notes (from the sign-off simulations, docs/signoff.md)

* The reset timing (50 MHz, TIMING=4: 120 ns read window, 4 clock write, refresh k=0)
  works at all simulated process corners at 1.8 V.
* Cold (below room temperature): set TIMING=10 (240 ns read window). The written '1' is
  VDD minus the write transistor threshold, so slow silicon reads slowly when cold.
* Hot: keep TIMING at 4 or below (a long window lets leakage pull a stored '0' bit line
  down) and keep refresh at k=0: retention can be as short as ~20 µs at 85 °C.
* Retention at room temperature is tens of ms (11 ms worst cell in simulation), so the
  decay demo works with a 50 MHz clock.

## External hardware

An oscilloscope or logic analyser on `uo_out` and `uio[7]`; a microcontroller (for
example the Tiny Tapeout demo board RP2040) to drive the register interface.
