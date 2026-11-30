# SPDX-FileCopyrightText: © 2024 Tiny Tapeout
# SPDX-License-Identifier: Apache-2.0
#
# tt_um_dram3t through its register interface, against the behavioural macro in
# dram_model.v (every bit has a retention time of 15..45 us).

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, Timer

ROW, BYTE, DATA, CMD, CTRL, TIMING, TCFG = 0, 1, 2, 3, 5, 6, 7
ERRL, ERRH, FROW, FCOL, ID = 8, 9, 10, 11, 15
CMD_READ, CMD_TEST = 0x02, 0x04
REF_EN, CREAD, TRIG_REF = 0x01, 0x02, 0x04
PAT_ONES, PAT_CHECKER, PAT_INVERSE = 0, 2, 3


class Host:
    """Drives the register interface the way the demo board firmware would."""

    def __init__(self, dut):
        self.dut = dut
        self.uio = 0

    def _set_uio(self, addr=None, stb=None):
        if addr is not None:
            self.uio = (self.uio & ~0x0F) | (addr & 0x0F)
        if stb is not None:
            self.uio = (self.uio & ~0x10) | (0x10 if stb else 0)
        self.dut.uio_in.value = self.uio

    async def wreg(self, addr, data):
        # ui_in and the address stay set after the strobe: a DATA write takes ui_in at
        # its write back, the next access changes them
        await FallingEdge(self.dut.clk)
        self.dut.ui_in.value = data
        self._set_uio(addr=addr)
        await ClockCycles(self.dut.clk, 2, rising=False)
        self._set_uio(stb=1)
        await ClockCycles(self.dut.clk, 3, rising=False)
        self._set_uio(stb=0)
        await ClockCycles(self.dut.clk, 3, rising=False)

    async def rreg(self, addr):
        await FallingEdge(self.dut.clk)
        self._set_uio(addr=addr)
        await ClockCycles(self.dut.clk, 4, rising=False)
        return int(self.dut.uo_out.value)

    async def wait_idle(self):
        await ClockCycles(self.dut.clk, 4, rising=False)
        while int(self.dut.uio_out.value) & 0x40:
            await FallingEdge(self.dut.clk)

    async def write_row(self, row, value):
        # four byte writes (read-modify-write of the row); BYTE increments after each
        await self.wreg(ROW, row)
        await self.wreg(BYTE, 0)
        for i in range(4):
            await self.wreg(DATA, (value >> (8 * i)) & 0xFF)
            await self.wait_idle()

    async def read_row(self, row):
        await self.wreg(ROW, row)
        value = 0
        for i in range(4):
            await self.wreg(BYTE, i)
            await self.wreg(CMD, CMD_READ)
            await self.wait_idle()
            value |= await self.rreg(DATA) << (8 * i)
        return value

    async def run_test(self, pause, pattern):
        await self.wreg(TCFG, (pause << 3) | pattern)
        await self.wreg(CMD, CMD_TEST)
        await self.wait_idle()
        return await self.rreg(ERRL) | (await self.rreg(ERRH) << 8)


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, 20, unit="ns").start())   # 50 MHz
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)
    return Host(dut)


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_id(dut):
    host = await start(dut)
    assert await host.rreg(ID) == 0xD3


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_write_read(dut):
    host = await start(dut)
    rows = {3: 0xA5C30FF0, 17: 0xFFFFFFFF, 31: 0x12345678}
    for row, value in rows.items():
        await host.write_row(row, value)
    for row, value in rows.items():
        assert await host.read_row(row) == value, f"row {row}"

    await host.wreg(ROW, 3)
    await host.wreg(BYTE, 2)
    await host.wreg(DATA, 0x77)
    await host.wait_idle()
    assert await host.read_row(3) == 0xA5770FF0, "byte write"

    # refresh is on after reset and holds the data past every cell's retention
    await Timer(100, unit="us")
    assert await host.read_row(17) == 0xFFFFFFFF
    assert await host.read_row(31) == 0x12345678


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_timing(dut):
    host = await start(dut)
    await host.write_row(3, 0xA5C30FF0)
    await host.wreg(TIMING, 0x05)
    assert await host.rreg(TIMING) == 0x05
    assert await host.read_row(3) == 0xA5C30FF0, "read with a longer window"


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_refresh_ticks(dut):
    host = await start(dut)
    await host.wreg(CTRL, REF_EN | TRIG_REF)
    ticks = 0
    for _ in range(1000):                                      # 20 us
        await FallingEdge(dut.clk)
        ticks += (int(dut.uio_out.value) >> 7) & 1
    # one row every 16 clocks at k=0, less the clocks a refresh waits behind another access
    assert 55 <= ticks <= 70, f"{ticks} refresh ticks in 20 us, expected ~62"


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_refresh_under_load(dut):
    host = await start(dut)
    await host.wreg(CTRL, REF_EN | TRIG_REF)
    await host.wreg(TCFG, PAT_CHECKER)
    await host.wreg(CMD, CMD_TEST)
    ticks, clocks = 0, 0
    await FallingEdge(dut.clk)
    while int(dut.uio_out.value) & 0x40:
        await FallingEdge(dut.clk)
        clocks += 1
        ticks += (int(dut.uio_out.value) >> 7) & 1
    # the test engine accesses the array back to back: refresh keeps its rate
    # (one row per 16 clocks at k=0) instead of losing ticks behind it
    dut._log.info(f"{ticks} refreshes in {clocks} clocks of test engine traffic")
    assert ticks >= clocks // 16 - 2, f"{ticks} refreshes, expected {clocks // 16}"


async def test_run_clocks(host, dut, ctrl, timing, limit=60000):
    await host.wreg(CTRL, ctrl)
    await host.wreg(TIMING, timing)
    await host.wreg(TCFG, PAT_CHECKER)
    await host.wreg(CMD, CMD_TEST)
    await ClockCycles(dut.clk, 6, rising=False)
    for n in range(limit):
        if not int(dut.uio_out.value) & 0x40:
            return n
        await FallingEdge(dut.clk)
    return None


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_engine_long_window(dut):
    # cold setting TIMING=10: a refresh takes rwin+10 = 20 clocks, longer than the
    # 16 clock refresh period at k=0; the test engine still gets every other slot
    host = await start(dut)
    for k in (0, 1):
        n = await test_run_clocks(host, dut, REF_EN | (k << 3), 10)
        assert n is not None, f"test engine did not finish at TIMING=10, k={k}"
        dut._log.info(f"TIMING=10 k={k}: test done in {n} clocks")
        assert await host.rreg(ERRL) | (await host.rreg(ERRH) << 8) == 0


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_cread_long_window(dut):
    # continuous read keeps following the array at TIMING=10, k=0
    host = await start(dut)
    await host.write_row(5, 0x00AB0000)
    await host.wreg(TIMING, 10)
    await host.wreg(ROW, 5)
    await host.wreg(BYTE, 2)
    await host.wreg(CTRL, REF_EN | CREAD)
    await Timer(5, unit="us")
    assert await host.rreg(DATA) == 0xAB
    await host.wreg(CTRL, REF_EN)
    await host.wait_idle()
    await host.write_row(5, 0x00CD0000)
    await host.wreg(BYTE, 2)
    await host.wreg(CTRL, REF_EN | CREAD)
    await Timer(5, unit="us")
    assert await host.rreg(DATA) == 0xCD, "continuous read stopped updating"


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_decay(dut):
    host = await start(dut)
    await host.wreg(CTRL, 0)
    await host.write_row(17, 0xFFFFFFFF)
    await Timer(50, unit="us")
    assert await host.read_row(17) == 0, "refresh off: all '1's decay"


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_engine(dut):
    host = await start(dut)
    assert await host.run_test(0, PAT_CHECKER) == 0
    assert await host.run_test(0, PAT_INVERSE) == 0

    # refresh off, a 2^10 clock (20.5 us) pause: some bits fail, and the engine counts
    # the same bits the model saw decay
    await host.wreg(CTRL, 0)
    seen = int(dut.dram_decayed.value)
    errors = await host.run_test(10, PAT_ONES)
    decayed = int(dut.dram_decayed.value) - seen
    dut._log.info(f"pause 2^10, refresh off: {errors} failing bits, model {decayed}")
    assert 0 < errors < 1024
    assert errors == decayed
    frow = await host.rreg(FROW)
    fcol = await host.rreg(FCOL)
    dut._log.info(f"first failure: row {frow & 0x1F}, column {fcol & 0x1F}")
    assert frow & 0x80, "first failure recorded"

    await host.wreg(CTRL, REF_EN)
    assert await host.run_test(10, PAT_ONES) == 0, "refresh during the pause"


@cocotb.test(timeout_time=5, timeout_unit="ms")
async def test_continuous_read(dut):
    host = await start(dut)
    await host.write_row(5, 0xDEADBEEF)
    await host.wreg(ROW, 5)
    await host.wreg(BYTE, 2)
    await host.wreg(CTRL, CREAD)
    await Timer(1, unit="us")
    assert await host.rreg(DATA) == 0xAD
    await Timer(50, unit="us")
    assert await host.rreg(DATA) == 0x00, "continuous read follows the decay"
