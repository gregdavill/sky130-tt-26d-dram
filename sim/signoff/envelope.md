* Read window by temperature, at 50 MHz: TIMING 1 (60 ns) at 85 °C, 4 (120 ns, reset)
  at 27 °C, 10 (240 ns) at -40 °C. One window cannot cover both ends: a weak cold '1'
  needs a long window, and the low Vt storage device of a selected '0' cell pulls the
  bit line down when hot. With these windows all 45 nominal PVT points pass
  (5 corners x -40/27/85 °C x 1.62/1.8/1.98 V), including fs -40 °C 1.62 V, which
  failed in v1.
* Mismatch: clean at 85 °C on all corners at 1.62 V and at 1.98 V (worst '0' bit line
  0.84 V at sf, 85 °C, 1.98 V) and at -40 °C on tt/ff/sf/ss at 1.62 V and on ss/fs at
  1.8 V (slowest read 12 ns against 118 ns in v1).
* Not covered: fs (weak NMOS, fast PMOS) at -40 °C and 1.62 V with mismatch. 64 of
  3840 read bits fail (about 3% of the stored '1's), against 1544 in v1. The written
  '1' of those cells is below what even the low Vt storage device turns on with.
* Post-layout: the C-only extraction passes every point, and at sf 1.98 V as well:
  worst '0' bit line 1.03 V at 85 °C with TIMING 1 (1.19 V with TIMING 0, 40 ns),
  1.24 V at 27 °C with TIMING 4. TIMING 0 gives the most hot margin; reads there take
  under 1 ns.
  The R+C extraction passes every point too (19 of 19, slowest read 9.2 ns at ss -40 °C
  1.62 V); it lumps coupling capacitance, so the C-only run sets the hot '0' droop
  limit (worst 1.14 V at sf, 85 °C, 1.8 V, 60 ns window).
* Refresh: keep k=0 at 50 MHz. Worst retention is 19.5 µs (sf, 85 °C, mismatch)
  against a 10.24 µs sweep; a clock below 27 MHz stretches the sweep past it. With
  TIMING >= 6 a refresh is longer than its 16 clock slot at k=0 and refresh runs at
  its maximum rate; the controller still lets the test engine and the continuous read
  through.
* Design options for a next revision: a self-timed read window (a replica column) to
  replace the TIMING setting by temperature, a lower mismatch write device for the
  cold weak NMOS corner, and an rbl keeper for hot reads.
