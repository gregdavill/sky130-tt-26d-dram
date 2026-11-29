// Behavioural model of the DRAM macro (DRAM3TMacro_<ROWS>x<COLS>) for RTL simulation.
// Every bit has its own retention time, RET_MIN..RET_MAX (seeded pseudo-random): a
// stored '1' reads as '0' once that time has passed since its last write. Reads never
// disturb a cell. pre precharges rbl and a read of a '1' pulls it down. decayed_reads
// counts the '1's that read as '0'. RET_MIN is the sign-off worst case (20.8 us, sf
// mismatch at 85 C); the controller sweeps the array in 10.24 us when idle and in
// ~15.4 us while the test engine runs (refresh ticks that find one pending are lost).
`timescale 1ns/1ps
module DRAM3TMacro_32x32 #(parameter ROWS = 32, COLS = 32,
                           parameter real RET_MIN = 20000.0, RET_MAX = 45000.0) (
`ifdef USE_POWER_PINS
    inout             vdd,
    inout             vss,
`endif
    input  [ROWS-1:0] wwl,
    input  [ROWS-1:0] rwl,
    input  [COLS-1:0] d,
    output [COLS-1:0] q,
    input             pre
);
    wire [COLS-1:0] wbl = d;      // write drivers
    wire [COLS-1:0] rbl;
    reg [COLS-1:0] bits [0:ROWS-1];
    real t_wr [0:ROWS*COLS-1];
    real ret  [0:ROWS*COLS-1];
    integer decayed_reads = 0;
    integer r, c, seed;
    initial begin
        seed = 1;
        for (r = 0; r < ROWS; r = r + 1) begin
            bits[r] = 0;
            for (c = 0; c < COLS; c = c + 1) begin
                t_wr[r*COLS + c] = 0.0;
                ret[r*COLS + c] = RET_MIN + (RET_MAX - RET_MIN)*($unsigned($random(seed)) % 1000)/1000.0;
            end
        end
    end
    always @(wwl or wbl)
        for (r = 0; r < ROWS; r = r + 1)
            if (wwl[r]) begin
                bits[r] = wbl;
                for (c = 0; c < COLS; c = c + 1) t_wr[r*COLS + c] = $realtime;
            end
    function stored(input integer rr, input integer cc);
        stored = bits[rr][cc] && (($realtime - t_wr[rr*COLS + cc]) < ret[rr*COLS + cc]);
    endfunction
    reg [COLS-1:0] pull;
    always @(*) begin
        pull = 0;
        for (r = 0; r < ROWS; r = r + 1)
            if (rwl[r])
                for (c = 0; c < COLS; c = c + 1) if (stored(r, c)) pull[c] = 1'b1;
    end
    // count decayed '1's at the start of every read
    always @(posedge |rwl)
        for (r = 0; r < ROWS; r = r + 1)
            if (rwl[r])
                for (c = 0; c < COLS; c = c + 1)
                    if (bits[r][c] && !stored(r, c)) decayed_reads = decayed_reads + 1;
    // rbl: precharged high by pre, pulled low by a read of a '1', else it keeps its
    // charge; q = ~rbl (sense inverter)
    reg [COLS-1:0] rbl_q = {COLS{1'b1}};
    always @(*) begin
        if (pre) rbl_q = {COLS{1'b1}};
        else rbl_q = rbl_q & ~pull;
    end
    assign rbl = rbl_q;
    assign q = ~rbl_q;
endmodule
