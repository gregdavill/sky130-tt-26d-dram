/*
 * Tiny Tapeout: 32x32 all-NMOS 3T gain cell DRAM test chip (sky130)
 *
 * Register interface
 *   uio_in[3:0]  register address; uo_out shows the addressed register
 *   ui_in[7:0]   write data
 *   uio_in[4]    write strobe: a rising edge writes ui_in to the addressed register.
 *                Hold uio_in[3:0] and ui_in steady while the strobe is high and for
 *                four clocks after its rising edge (two flop synchroniser + edge
 *                detect); for a DATA write hold ui_in until busy is low again (the
 *                byte is taken at the write back).
 *   uio_out[6]   busy (an access, a refresh or the test engine is running)
 *   uio_out[7]   trigger, high for one clock (source: CTRL[2])
 *
 *   0 ROW     rw  [4:0] row address
 *   1 BYTE    rw  [1:0] byte (columns 8*BYTE+7..8*BYTE) for DATA
 *   2 DATA    w   write byte BYTE of ROW (read-modify-write of the row), then BYTE+1
 *             r   byte of the last read (CMD read or continuous read)
 *   3 CMD     w   [1] read byte BYTE of ROW, [2] start the test engine, [3] clear the
 *                 test results
 *             r   status {busy, test running, test done, fail, 4'b0}
 *   5 CTRL    rw  [0] refresh enable (reset 1), [1] continuous read of ROW/BYTE,
 *                 [2] trigger on refresh ticks (else on access / test done),
 *                 [5:3] refresh interval k: one row every 2^(k+4) clocks
 *   6 TIMING  rw  [3:0] read window: rwl high for N+2 clocks (reset 4: 120 ns at
 *                 50 MHz; cold slow silicon needs N = 10, see docs/signoff.md); a
 *                 write pulses wwl for 4 clocks (the written '1' settles slowly:
 *                 NMOS source follower)
 *   7 TCFG    rw  test engine: [1:0] pattern (0 ones, 1 zeros, 2 checkerboard,
 *                 3 inverse checkerboard), [7:3] pause p: 2^p clocks (0: none,
 *                 max 23: 0.17 s at 50 MHz; slow the clock for longer pauses)
 *   8 ERRL    r   failing bits [7:0]
 *   9 ERRH    r   failing bits [10:8]
 *  10 FROW    r   {valid, 2'b0, first failing row}
 *  11 FCOL    r   {3'b0, first failing column}
 *  15 ID      r   0xD3
 *
 * The test engine writes the pattern to all rows, waits 2^p clocks (refresh runs or
 * not as set by CTRL[0]), then reads every row and counts the bits that differ.
 *
 * Array access: rbl precharged one clock, rwl high for the read window, data sensed at
 * its end (a read is inverting: a '1' discharges rbl). A write drives wbl and pulses
 * wwl, then holds wbl one more clock. Refresh = read a row and write it back; a byte
 * write = read the row, replace the byte, write it back. All timing is in clocks, so
 * the clock frequency scales every window.
 */
`default_nettype none

module tt_um_dram3t (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
    localparam ROWS = 32, COLS = 32, AW = 5;

    // ---------------- register interface
    reg [2:0] stb_sync;
    always @(posedge clk or negedge rst_n)
        if (!rst_n) stb_sync <= 3'b0;
        else stb_sync <= {stb_sync[1:0], uio_in[4]};
    wire wr_stb = stb_sync[1] & ~stb_sync[2];
    wire [3:0] ra = uio_in[3:0];

    reg [AW-1:0] r_row;
    reg [1:0]    r_byte;
    reg [7:0]    rbyte;
    reg          ref_en, cread, trig_sel;
    reg [2:0]    ref_k;
    reg [3:0]    rwin;
    reg [1:0]    t_pat;
    reg [4:0]    t_pause;

    // ---------------- timebase: refresh interval and test pause
    reg [10:0] tb;
    wire ref_due = &(tb[10:0] | ~((11'd16 << ref_k) - 11'd1));

    // ---------------- access engine
    localparam OP_RD = 2'd0, OP_WR = 2'd1, OP_REF = 2'd2, OP_RMW = 2'd3;
    localparam S_IDLE = 3'd0, S_PRE = 3'd1, S_RWL = 3'd2, S_SENSE = 3'd3,
               S_WR = 3'd4, S_WHOLD = 3'd5;
    localparam W_USER = 2'd0, W_TEST = 2'd1, W_REF = 2'd2, W_CREAD = 2'd3;
    reg [2:0] state;
    reg [3:0] cnt;
    reg [1:0] op, who;
    reg [AW-1:0] row;
    reg [1:0] bsel;          // byte of a user access
    reg [COLS-1:0] wdata;    // drives wbl
    wire [7:0] wbyte;        // byte of the held row: the read byte or the byte under test
    reg rb_ld;               // load rbyte from the held row
    reg pre, rwl_on, wwl_on;
    wire [COLS-1:0] rdata;   // sensed: ~rbl
    reg done_user, done_test, tick;
    reg [1:0] ref_debt;      // refresh ticks not yet served (saturates at 3)
    reg u_wr_pend, u_rd_pend;
    reg [AW-1:0] ref_row;

    // test engine request
    localparam T_IDLE = 3'd0, T_FILL = 3'd1, T_FWAIT = 3'd2, T_PAUSE = 3'd3,
               T_READ = 3'd4, T_RWAIT = 3'd5, T_CMP = 3'd6;
    reg [2:0] tstate;
    reg t_req;
    wire t_req_wr = (tstate == T_FWAIT);   // t_req is only pending in T_FWAIT (fill) or T_RWAIT (read)
    // CMD register: the write strobe decoded, one clock earlier than a registered pulse
    wire cmd_wr   = wr_stb && ra == 4'd2;
    wire cmd_rd   = wr_stb && ra == 4'd3 && ui_in[1];
    wire cmd_test = wr_stb && ra == 4'd3 && ui_in[2] && tstate == T_IDLE;
    wire cmd_clr  = wr_stb && ra == 4'd3 && ui_in[3];
    reg [AW-1:0] trow;
    wire t_hold;             // the test engine compares wdata: no access may start

    // the pattern has one value for the even columns and one for the odd columns
    wire pat_x = trow[0] ^ t_pat[0];
    wire [1:0] pat_eo = t_pat[1] ? {~pat_x, pat_x} : {2{~t_pat[0]}};   // {odd, even}
    wire [COLS-1:0] pat_row = {(COLS/2){pat_eo}};

    // row data written back after a refresh or a byte write
    reg [COLS-1:0] wb;

    // arbitration in S_IDLE: user write, user read, refresh, test, continuous read.
    // Refresh goes ahead of the test engine and continuous read, which access the
    // array back to back; user accesses are paced by the host strobe. A refresh takes
    // rwin+10 clocks, so with a long window (rwin >= 6 at k=0) refresh alone fills the
    // array: after a refresh that started with the debt saturated, one test or
    // continuous read access goes first (fair).
    reg  fair;
    wire ref_pend  = |ref_debt;
    wire other     = t_req | cread;
    wire take_uwr  = u_wr_pend;
    wire take_urd  = !take_uwr && u_rd_pend;
    wire take_ref  = !take_uwr && !u_rd_pend && ref_pend && !(fair && other);
    wire take_test = !take_uwr && !u_rd_pend && (!ref_pend || fair) && t_req;
    wire take_cr   = !take_uwr && !u_rd_pend && (!ref_pend || fair) && !t_req && cread;
    wire ref_go    = state == S_IDLE && !t_hold && take_ref;

    wire fill = state == S_IDLE && !t_hold && take_test && t_req_wr;
    wire [7:0] ubyte = fill ? {4{pat_eo}} : ui_in;   // pattern byte or host byte
    wire [3:0] lane = ({4{op == OP_RMW}} & (4'b1 << bsel)) | {4{fill}};
    always @(*) begin
        wb = rdata;
        if (lane[0]) wb[7:0]   = ubyte;
        if (lane[1]) wb[15:8]  = ubyte;
        if (lane[2]) wb[23:16] = ubyte;
        if (lane[3]) wb[31:24] = ubyte;
    end
    always @(posedge clk)
        if (fill || state == S_SENSE) wdata <= wb;   // every sensed row is held: written back, compared or read out

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= S_IDLE;
            pre <= 1'b0; rwl_on <= 1'b0; wwl_on <= 1'b0;
            done_user <= 1'b0; done_test <= 1'b0; tick <= 1'b0;
            ref_debt <= 2'd0; ref_row <= 0; u_wr_pend <= 1'b0; u_rd_pend <= 1'b0; fair <= 1'b0;
            rbyte <= 8'd0; rb_ld <= 1'b0;
        end else begin
            done_user <= 1'b0; done_test <= 1'b0; tick <= 1'b0; rb_ld <= 1'b0;
            if (rb_ld) rbyte <= wbyte;
            if (cmd_wr) u_wr_pend <= 1'b1;
            if (cmd_rd) u_rd_pend <= 1'b1;
            if (!ref_en) ref_debt <= 2'd0;
            else if (ref_due && !ref_go && ref_debt != 2'd3) ref_debt <= ref_debt + 2'd1;
            else if (!ref_due && ref_go) ref_debt <= ref_debt - 2'd1;

            case (state)
            S_IDLE: if (!t_hold) begin
                if (take_uwr) begin
                    u_wr_pend <= 1'b0;
                    pre <= 1'b1; state <= S_PRE;
                end else if (take_urd || take_cr) begin
                    if (take_cr) fair <= 1'b0;
                    u_rd_pend <= 1'b0;
                    pre <= 1'b1; state <= S_PRE;
                end else if (take_ref) begin
                    fair <= (ref_debt == 2'd3);
                    ref_row <= ref_row + 1'b1; pre <= 1'b1; state <= S_PRE;
                end else if (take_test) begin
                    fair <= 1'b0;
                    if (t_req_wr) state <= S_WR;
                    else begin pre <= 1'b1; state <= S_PRE; end
                end
            end
            S_PRE: begin
                pre <= 1'b0; rwl_on <= 1'b1; state <= S_RWL;
            end
            S_RWL: begin
                if (cnt == rwin) state <= S_SENSE;
            end
            S_SENSE: begin
                rwl_on <= 1'b0;
                if (op == OP_REF || op == OP_RMW) begin
                    state <= S_WR;
                    if (op == OP_REF) tick <= 1'b1;
                end else begin
                    if (who == W_USER || who == W_CREAD) rb_ld <= 1'b1;
                    if (who == W_USER) done_user <= 1'b1;
                    if (who == W_TEST) done_test <= 1'b1;
                    state <= S_IDLE;
                end
            end
            S_WR: begin
                wwl_on <= 1'b1;
                if (cnt == 4'd4) begin wwl_on <= 1'b0; state <= S_WHOLD; end
            end
            S_WHOLD: begin
                if (who == W_USER) done_user <= 1'b1;
                if (who == W_TEST) done_test <= 1'b1;
                state <= S_IDLE;
            end
            default: state <= S_IDLE;
            endcase
        end
    end

    // ---------------- test engine: fill, pause, check
    // The check compares the sensed row (held in wdata) one byte per clock: the failing
    // bits are counted and the lowest failing column is kept for the first failure.
    // No access starts during the compare (at most 5 clocks).
    reg [1:0] tbyte;
    reg [12:0] errs;         // cleared by a test start (no reset needed); counts the pause timer's upper bits during T_PAUSE
    reg f_valid, t_done;
    reg [AW-1:0] f_row;
    reg [4:0] f_col;
    wire [4:0] t_p = (t_pause > 5'd23) ? 5'd23 : t_pause;
    assign t_hold = (tstate == T_CMP) || (tstate == T_RWAIT && done_test);
    wire [7:0] t_exp8 = {4{pat_eo}};      // every byte of the pattern is the same
    assign wbyte = wdata[((tstate == T_CMP) ? tbyte : bsel)*8 +: 8];
    wire [7:0] t_diff = wbyte ^ t_exp8;

    function [3:0] popcount8(input [7:0] v);
        integer i;
        begin
            popcount8 = 4'd0;
            for (i = 0; i < 8; i = i + 1) popcount8 = popcount8 + v[i];
        end
    endfunction
    function [2:0] lowest8(input [7:0] v);
        integer i;
        begin
            lowest8 = 3'd0;
            for (i = 7; i >= 0; i = i - 1) if (v[i]) lowest8 = i;
        end
    endfunction

    wire pause_end = (t_pause == 5'd0) || (t_p < 5'd11 ? tb[t_p[3:0]] : errs[t_p - 5'd11]);
    wire pause_start = (tstate == T_FWAIT) && done_test && (trow == ROWS-1);
    always @(posedge clk)   // free running; restarted for a test pause and by reset
        tb <= (pause_start | ~rst_n) ? 11'd0 : tb + 11'd1;

    always @(posedge clk)
        if (tstate == T_IDLE && cmd_test) errs <= 13'd0;
        else if (cmd_clr || pause_start) errs <= 13'd0;
        else if (tstate == T_PAUSE && pause_end) errs <= 13'd0;
        else if (tstate == T_PAUSE) errs <= errs + {12'd0, &tb};
        else if (tstate == T_CMP) errs <= errs + {9'd0, popcount8(t_diff)};

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            tstate <= T_IDLE; f_valid <= 1'b0; t_done <= 1'b0;
            f_row <= 0; f_col <= 5'd0; t_req <= 1'b0;
        end else begin
            if (cmd_clr) begin f_valid <= 1'b0; t_done <= 1'b0; end
            if (state == S_IDLE && !t_hold && take_test) t_req <= 1'b0;
            case (tstate)
            T_IDLE: if (cmd_test) begin
                f_valid <= 1'b0; t_done <= 1'b0; tstate <= T_FILL;
            end
            T_FILL: begin t_req <= 1'b1; tstate <= T_FWAIT; end
            T_FWAIT: if (done_test) begin
                tstate <= (trow == ROWS-1) ? T_PAUSE : T_FILL;
            end
            T_PAUSE: if (pause_end) tstate <= T_READ;
            T_READ: begin t_req <= 1'b1; tstate <= T_RWAIT; end
            T_RWAIT: if (done_test) begin tstate <= T_CMP; end
            T_CMP: begin
                if (!f_valid && |t_diff) begin
                    f_valid <= 1'b1; f_row <= trow; f_col <= {tbyte, lowest8(t_diff)};
                end
                if (tbyte == 2'd3) begin
                    if (trow == ROWS-1) begin t_done <= 1'b1; tstate <= T_IDLE; end
                    else tstate <= T_READ;
                end
            end
            default: tstate <= T_IDLE;
            endcase
        end
    end
    wire t_run = (tstate != T_IDLE);

    // datapath registers without reset: each is assigned before it is used
    always @(posedge clk) begin
        case (state)
        S_IDLE: if (!t_hold) begin
            cnt <= 4'd0;
            if (take_uwr) begin who <= W_USER; op <= OP_RMW; row <= r_row; bsel <= r_byte; end
            else if (take_urd || take_cr) begin
                who <= take_urd ? W_USER : W_CREAD; op <= OP_RD; row <= r_row; bsel <= r_byte;
            end else if (take_ref) begin who <= W_REF; op <= OP_REF; row <= ref_row; end
            else if (take_test) begin
                who <= W_TEST; row <= trow; op <= t_req_wr ? OP_WR : OP_RD;
            end
        end
        S_RWL:   cnt <= cnt + 4'd1;
        S_SENSE: cnt <= 4'd0;
        S_WR:    cnt <= cnt + 4'd1;
        default: ;
        endcase
        // test engine row and byte counters
        if (tstate == T_IDLE && cmd_test) trow <= 0;
        else if (tstate == T_FWAIT && done_test) trow <= trow + 1'b1;
        else if (tstate == T_CMP && tbyte == 2'd3) trow <= trow + 1'b1;
        if (tstate == T_RWAIT && done_test) tbyte <= 2'd0;
        else if (tstate == T_CMP) tbyte <= tbyte + 2'd1;
    end

    // ---------------- registers
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            r_row <= 0; r_byte <= 2'd0;
            ref_en <= 1'b1; cread <= 1'b0; trig_sel <= 1'b0; ref_k <= 3'd0;
            rwin <= 4'd4; t_pat <= 2'd2; t_pause <= 5'd0;
        end else begin
            if (done_user && op == OP_RMW) r_byte <= r_byte + 2'd1;
            if (wr_stb) case (ra)
                4'd0: r_row <= ui_in[AW-1:0];
                4'd1: r_byte <= ui_in[1:0];
                4'd5: begin
                    ref_en <= ui_in[0]; cread <= ui_in[1]; trig_sel <= ui_in[2]; ref_k <= ui_in[5:3];
                end
                4'd6: rwin <= ui_in[3:0];
                4'd7: begin t_pat <= ui_in[1:0]; t_pause <= ui_in[7:3]; end
                default: ;
            endcase
        end
    end

    wire busy = (state != S_IDLE) | t_run | u_wr_pend | u_rd_pend | rb_ld;
    reg [7:0] rd_mux;
    always @(*) begin
        case (ra)
            4'd0:  rd_mux = {3'b0, r_row};
            4'd1:  rd_mux = {6'b0, r_byte};
            4'd2:  rd_mux = rbyte;
            4'd3:  rd_mux = {busy, t_run, t_done, f_valid, 4'b0};
            4'd5:  rd_mux = {2'b0, ref_k, trig_sel, cread, ref_en};
            4'd6:  rd_mux = {4'b0, rwin};
            4'd7:  rd_mux = {t_pause, 1'b0, t_pat};
            4'd8:  rd_mux = errs[7:0];
            4'd9:  rd_mux = {5'b0, errs[10:8]};
            4'd10: rd_mux = {f_valid, 2'b0, f_row};
            4'd11: rd_mux = {3'b0, f_col};
            4'd15: rd_mux = 8'hD3;
            default: rd_mux = 8'h00;
        endcase
    end
    reg trig_q, t_done_d;
    always @(posedge clk or negedge rst_n)
        if (!rst_n) begin trig_q <= 1'b0; t_done_d <= 1'b0; end
        else begin
            t_done_d <= t_done;
            trig_q <= trig_sel ? tick : (done_user | (t_done & ~t_done_d));
        end

    assign uo_out  = rd_mux;
    assign uio_out = {trig_q, busy, 6'b0};
    assign uio_oe  = 8'b1100_0000;

    // ---------------- array periphery and macro
    dram_periph #(.ROWS(ROWS), .COLS(COLS), .AW(AW)) u_periph (
        .row(row), .wwl_en(wwl_on), .rwl_en(rwl_on), .pre(pre), .wdata(wdata), .rdata(rdata)
    );

    wire _unused = &{ena, uio_in[7:5], 1'b0};
endmodule

// Word line drivers of the DRAM macro (standard cells): predecoded row, an and2 per
// word line. The macro has the column periphery (precharge, sensing, write drivers):
// q = the stored bit (sensed rbl, inverted) once the read window has passed.
module dram_periph #(parameter ROWS = 32, COLS = 32, AW = 5) (
    input  wire [AW-1:0]   row,
    input  wire            wwl_en,
    input  wire            rwl_en,
    input  wire            pre,
    input  wire [COLS-1:0] wdata,
    output wire [COLS-1:0] rdata
);
    wire [ROWS-1:0] wwl, rwl;
    // predecode: pa one-hot of row[1:0] gated by the enables, pb one-hot of row[4:2];
    // a word line driver is an and2 of pa and pb (every predecode net fans out to <= 8)
    wire [3:0] pa   = 4'b1 << row[1:0];
    wire [3:0] pa_w = pa & {4{wwl_en}};
    wire [3:0] pa_r = pa & {4{rwl_en}};
    wire [7:0] pb   = 8'b1 << row[4:2];
    genvar i;
    generate
        for (i = 0; i < ROWS; i = i + 1) begin : g_row
            sky130_fd_sc_hd__and2_2 u_wwl (.A(pa_w[i%4]), .B(pb[i/4]), .X(wwl[i]));
            sky130_fd_sc_hd__and2_2 u_rwl (.A(pa_r[i%4]), .B(pb[i/4]), .X(rwl[i]));
        end
    endgenerate

    // vdd/vss of the macro are tied to VPWR/VGND by the PDN (global connections)
    DRAM3TMacro_32x32 u_dram (.wwl(wwl), .rwl(rwl), .d(wdata), .q(rdata), .pre(pre));
endmodule
