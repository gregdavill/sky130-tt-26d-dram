// DRAM3TMacro_32x32: 3T gain cell DRAM macro, 32 rows x 32 bits (black box)
(* blackbox *)
module DRAM3TMacro_32x32 (
`ifdef USE_POWER_PINS
    inout vdd,
    inout vss,
`endif
    input  [31:0] wwl,
    input  [31:0] rwl,
    input  [31:0] d,
    output [31:0] q,
    input  pre
);
endmodule
