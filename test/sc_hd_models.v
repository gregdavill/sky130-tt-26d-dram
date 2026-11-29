`default_nettype none
// Behavioural models of the sky130_fd_sc_hd cells that src/tt_um_dram3t.v instantiates,
// so the RTL test runs without a PDK. The gate level test uses the PDK cell models.
module sky130_fd_sc_hd__and2_2 (input wire A, input wire B, output wire X);
    assign X = A & B;
endmodule
