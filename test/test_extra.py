# Model-based random host sequences and deterministic test engine results, checked
# against the register map in docs/info.md.
import random
import cocotb
from cocotb.triggers import ClockCycles, FallingEdge, Timer
from test import (Host, start, ROW, BYTE, DATA, CMD, CTRL, TIMING, TCFG, ERRL, ERRH, FROW, FCOL,
                  CMD_READ, CMD_TEST, REF_EN, CREAD, PAT_ONES, PAT_CHECKER, PAT_INVERSE)

def expect(pat, row):
    r0 = row & 1
    p = 0x55555555 if r0 else 0xAAAAAAAA
    return {0: 0xFFFFFFFF, 1: 0, 2: p, 3: p ^ 0xFFFFFFFF}[pat]

@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_model_random(dut):
    host = await start(dut)
    rnd = random.Random(7)
    model = {}
    for step in range(60):
        await ClockCycles(dut.clk, 300)      # a host is slower than back-to-back accesses (refresh needs the slots)
        row = rnd.randrange(32)
        if rnd.random() < 0.3:
            await host.wreg(TIMING, rnd.choice([1, 2, 4, 6, 10]))
        if rnd.random() < 0.6:
            val = rnd.getrandbits(32)
            await host.write_row(row, val)
            model[row] = val
        elif rnd.random() < 0.5:
            byte = rnd.randrange(4); b = rnd.getrandbits(8)
            await host.wreg(ROW, row); await host.wreg(BYTE, byte); await host.wreg(DATA, b)
            await host.wait_idle()
            assert await host.rreg(BYTE) == (byte + 1) & 3, "BYTE increments after a DATA write"
            old = model.get(row, 0)
            model[row] = (old & ~(0xFF << (8 * byte))) | (b << (8 * byte))
        if row in model:
            got = await host.read_row(row)
            assert got == model[row], f"step {step} row {row}: {got:08x} != {model[row]:08x}"
    for row, val in model.items():
        assert await host.read_row(row) == val

@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_patterns(dut):
    host = await start(dut)
    for pat in range(4):
        assert await host.run_test(0, pat) == 0, f"pattern {pat}"
        for row in (0, 1, 2, 17, 30, 31):
            assert await host.read_row(row) == expect(pat, row), f"pattern {pat} row {row}"

@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_fail_map(dut):
    host = await start(dut)
    await host.wreg(CTRL, 0)                        # refresh off, 4096 clocks pause: every '1' decays
    for pat, nerr, fcol in ((PAT_ONES, 1024, 0), (PAT_CHECKER, 512, 1), (PAT_INVERSE, 512, 0)):
        errs = await host.run_test(12, pat)
        assert errs == nerr, f"pattern {pat}: {errs} failing bits, expected {nerr}"
        assert await host.rreg(FROW) == 0x80, "first failing row 0, valid"
        assert await host.rreg(FCOL) == fcol, f"pattern {pat} first failing column"
    await host.wreg(CMD, 0x08)                      # clear
    assert await host.rreg(ERRL) | (await host.rreg(ERRH) << 8) == 0
    assert await host.rreg(FROW) == 0

@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_data_when_not_busy(dut):
    # DATA is valid the first clock busy is low
    host = await start(dut)
    await host.write_row(9, 0x44332211)
    await host.wreg(ROW, 9)
    for byte, exp in enumerate((0x11, 0x22, 0x33, 0x44)):
        await host.wreg(BYTE, byte)
        await host.rreg(DATA)                       # address stays on DATA
        await host.wreg(CMD, CMD_READ)
        await host.wreg(DATA & 0, 0) if False else None
        dut.uio_in.value = (int(dut.uio_in.value) & ~0x0F) | DATA
        await ClockCycles(dut.clk, 4, rising=False)
        while int(dut.uio_out.value) & 0x40:
            await FallingEdge(dut.clk)
        assert int(dut.uo_out.value) == exp, f"byte {byte}: {int(dut.uo_out.value):02x} right when busy fell"

@cocotb.test(timeout_time=20, timeout_unit="ms")
async def test_refresh_all_rows(dut):
    # refresh walks every row: data written once survives 5x the worst retention
    host = await start(dut)
    vals = {r: (0x9E3779B9 * (r + 1)) & 0xFFFFFFFF for r in range(32)}
    for r, v in vals.items():
        await host.write_row(r, v)
    await Timer(150, unit="us")
    for r, v in vals.items():
        assert await host.read_row(r) == v, f"row {r} after refresh"
