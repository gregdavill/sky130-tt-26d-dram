## How it works

A 1 kbit (32 rows x 32 bits) DRAM built from all-NMOS 3T gain cells (write device,
storage device, read access device; 2.2 um^2 per bit), generated with Chips4Makers
c4m-flexmem / PDKMaster. The data is the charge on the gate of the storage device; a
read does not disturb it. The storage device is low Vt, so it reads the reduced '1'
that an NMOS write device passes (VDD minus its threshold); the write and access
devices are standard Vt to keep the leakage low. The read is inverting: a stored '1' discharges the
precharged read bit line. The column periphery (precharge, sense inverter, write
driver per column) is built from sky130_fd_sc_hd cells inside the DRAM macro.

The controller precharges the read bit lines, raises the read word line for a
programmable window, writes rows back (byte writes are read-modify-write) and
refreshes one row every 2^(k+4) clocks. Refresh goes ahead of the test engine and the
continuous read, so it keeps its rate under any load except back-to-back user accesses.
A test engine writes a pattern to the whole
array, waits 2^p clocks (with or without refresh), reads it back and counts the
failing bits, recording the first failing row and column.

### Register interface

Set the address on `uio[3:0]`, the data on `ui_in`, and pulse `uio[4]` to write. `uo_out`
always shows the addressed register. `uio[6]` is busy, `uio[7]` a one clock trigger.
The strobe goes through a two flop synchroniser, so the controller samples address and
data up to four clocks after the strobe rising edge: hold them that long, and for DATA
hold `ui_in` until busy is low. busy rises up to four clocks after the strobe, so wait
six clocks before polling it. Do not write ROW, BYTE or TIMING while busy is high: an
access takes them when it starts, which can be after a refresh.

| Addr | Name   | Access | Function |
|------|--------|--------|----------|
| 0    | ROW    | rw | [4:0] row |
| 1    | BYTE   | rw | [1:0] byte (columns 8*BYTE+7..8*BYTE) |
| 2    | DATA   | w  | write byte BYTE of ROW, then BYTE+1 |
|      |        | r  | byte of the last read |
| 3    | CMD    | w  | [1] read, [2] start test, [3] clear test results |
|      |        | r  | status {busy, test running, test done, fail, 0000} |
| 5    | CTRL   | rw | [0] refresh enable (reset 1), [1] continuous read of ROW/BYTE, [2] trigger on refresh ticks (else on access / test done), [5:3] refresh interval k |
| 6    | TIMING | rw | [3:0] read window: rwl high for N+2 clocks (reset 4; set it by temperature, see the operating notes); writes pulse wwl for 4 clocks |
| 7    | TCFG   | rw | [1:0] pattern (ones, zeros, checkerboard, inverse), [7:3] pause p: 2^p clocks (max 23) |
| 8, 9 | ERR    | r  | failing bit count [7:0], [10:8] (undefined after reset until a test start or a CMD clear; counts the pause timer during a pause with p >= 11) |
| 10   | FROW   | r  | {valid, 00, first failing row} |
| 11   | FCOL   | r  | {000, first failing column} |
| 15   | ID     | r  | 0xD3 |

## How to test

1. Read register 15: expect 0xD3.
2. Write and read back: ROW=3, BYTE=0, then four DATA writes (bytes 0..3). Set BYTE=0,
   CMD=0x02, wait for busy low, read DATA.
3. Scope demo (bit decay): write 0xFF to a byte, set CTRL=0x02 (refresh off,
   continuous read), trigger on `uio[7]` and watch `uo_out` (address 2) bits fall to 0
   as the cells lose their charge. Expected retention at room temperature is tens of ms
   on typical silicon and can be under a millisecond on fast NMOS silicon; it is much
   shorter when warm. With CTRL=0x03 (refresh on) the data stays.
4. Retention map: TCFG = {p, 0, pattern}, CMD=0x04, wait for status "test done", read
   ERR, FROW, FCOL. Sweep p with refresh off (CTRL=0x00) to find the retention time
   distribution; slow the clock to extend the pause beyond 0.17 s. A row's age at its
   read is the pause plus the time to fill the rows after it and read the rows before
   it, a few µs at 50 MHz, which matters for short pauses.
5. Read margin: sweep TIMING (read window) and look for read errors with the test
   engine and no pause.

### Operating notes (from the sign-off simulations, docs/signoff.md)

The read window depends on temperature. Cold silicon reads a weak '1' slowly, so it
needs a long window; hot silicon leaks a precharged '0' bit line down, so it needs a
short one. At 50 MHz:

| Temperature | TIMING | Read window |
|-------------|--------|-------------|
| 70 °C and above | 1 (0 for more margin) | 60 ns (40 ns) |
| 0 to 70 °C | 4 (reset) | 120 ns |
| below 0 °C | 10 | 240 ns |

The sign-off simulations ran these windows at 85, 27 and -40 °C; the boundaries
between them are not simulated. Change TIMING with refresh off and busy low, then turn
refresh back on: an access that is running when TIMING drops below its window count
keeps the read word line on for up to 16 more clocks.

* Keep refresh at k=0 at 50 MHz: hot retention is tens of µs (19.5 µs worst cell at
  85 °C, fast NMOS with mismatch) against a 10.24 µs refresh sweep (512 clocks). A
  slower clock stretches the sweep: hot operation needs at least 27 MHz.
* Retention at room temperature: 12.6 ms worst cell on typical silicon, 0.36 ms on
  fast NMOS silicon (simulation, mismatch). The decay demo works with a 50 MHz clock.

## External hardware

An oscilloscope or logic analyser on `uo_out` and `uio[7]`; a microcontroller (for
example the Tiny Tapeout demo board RP2040) to drive the register interface.
