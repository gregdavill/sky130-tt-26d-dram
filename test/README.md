# Tests

cocotb tests (`test.py`) of `tt_um_dram3t` through its register interface. `tb.v` wraps
the design and `dram_model.v` stands in for the DRAM macro: every bit gets its own
retention time between 20 and 45 us, so the decay and retention tests finish in
microseconds of simulated time.

The RTL run models the sky130_fd_sc_hd word line driver cells in `sc_hd_models.v`. The
gate level run reads the PDK cell models from `PDK_ROOT`, which the nix shell sets.

    make -B                 # RTL
    make -B GATES=yes       # gate level, on gate_level_netlist.v

For the gate level run, copy the hardened netlist (`tt_submission/tt_um_dram3t.v`) to
`gate_level_netlist.v`. The GDS workflow does this in CI.

View the waveform with `gtkwave tb.fst tb.gtkw` or `surfer tb.fst`.
