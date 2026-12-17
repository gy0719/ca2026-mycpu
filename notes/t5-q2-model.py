#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""T5 Q2 prediction model: notes/t5-q1-model.py with the instruction master's limit.

T5 fetches through an `Axi4LiteMaster`, which has one transaction outstanding: it takes a new
request only while none is outstanding or in the cycle the outstanding one is answered
(`free = !busy || answered`). With the RAM answering one cycle after AR (Q1) that never limits the
fetch unit, so the Q1 model did not need it. With `RAM_WAIT=w` the RAM answers 1 + w cycles after
AR, and the fetch unit, which could keep up to `depth` requests in flight on T4, gets one word
every 1 + w cycles: the master is the bottleneck. To the core, T5 with `RAM_WAIT=w` is then T4
with `I_WAIT = D_WAIT = 1 + w` and this one-outstanding rule on the fetch side (`one_out`).

Usage: t5-q2-model.py <retire log> <variant> <i_wait> <d_wait> [region] [div_latency] [fetch_depth] [one_out]

one_out: 1 (default) for the master's limit, 0 for the T4 fetch unit alone.

What follows is the Q1 model's description.

T5 Q1 prediction model: notes/t4-q1-model.py with the divider and a choice of region.

T5 puts T4's core behind the bus: a fetch is answered one cycle after its AR (the RAM's
instruction port, read synchronously), and a load or store to the RAM holds MEM one cycle more
(R or B one cycle after AR, or after AW and W). To the core that is T4 with I_WAIT=1 and
D_WAIT=1, so the T5 prediction is this model's change from (0, 0) to (1, 1) added to T4's row.

Usage: t5-q1-model.py <retire log> <variant> <i_wait> <d_wait> [region] [div_latency] [fetch_depth]

region: which of the program's hpm regions to count, from 1 (qrcode: 1 L, 2 M, 3 Q, 4 H).
div_latency: the cycles a division holds EX before it is done (34 by default): each one that
passes with MEM free sends a divider-busy bubble (event 1) into MEM.

What follows is the T4 model's description.

The retire log gives the instructions in program order: pc, word, next pc and the data access.
The model follows the core's rules (4-pipeline/src/main/scala/mycpu/pipeline):
  - Fetch: one request per cycle while requested-and-not-handed-to-ID < depth; a response
    I_WAIT cycles after the request goes into the queue and reaches ID one cycle later; a
    redirect empties the queue and drops the responses of the requests still in flight.
  - ID: the interlock of HazardUnit for the variant; a branch or jump redirects the fetch unit
    when it leaves ID (EarlyBranch) or when it leaves EX (Stall, Forward, which also flush ID).
  - MEM: a RAM access stays 1 + D_WAIT cycles; device accesses answer at once.
  - Every cycle without a commit is charged to MEM's content: a waiting access is a D-side wait
    (7), a bubble its own event (4 load-use, 5 flush, 6 I-side wait, 8 other).
It ignores what the region does not have: divisions, traps, serializing instructions inside it.
"""

import sys

RAM_BASE, RAM_END = 0x80000000, 0x90000000
DIVBUSY, LOADUSE, FLUSH, IWAIT, OTHER = 1, 4, 5, 6, 8


def decode(word):
    op = word & 0x7F
    rd = (word >> 7) & 0x1F
    rs1 = (word >> 15) & 0x1F
    rs2 = (word >> 20) & 0x1F
    f3 = (word >> 12) & 7
    d = dict(rd=0, rs1=None, rs2=None, late=False, branch=False, jal=False, jalr=False, serial=False, div=False)
    if op in (0x37, 0x17):
        d["rd"] = rd
    elif op == 0x6F:
        d.update(rd=rd, jal=True)
    elif op == 0x67:
        d.update(rd=rd, rs1=rs1, jalr=True)
    elif op == 0x63:
        d.update(rs1=rs1, rs2=rs2, branch=True)
    elif op == 0x03:
        d.update(rd=rd, rs1=rs1, late=True)
    elif op == 0x23:
        d.update(rs1=rs1, rs2=rs2)
    elif op == 0x13:
        d.update(rd=rd, rs1=rs1)
    elif op == 0x33:
        d.update(rd=rd, rs1=rs1, rs2=rs2, div=(word >> 25) == 1 and f3 >= 4)
    elif op == 0x73:
        d.update(serial=True)
        if f3 != 0:
            d.update(rd=rd, late=True, rs1=None if f3 & 4 else rs1)
    elif op == 0x0F:
        d.update(serial=(f3 == 1))
    return d


def load(path):
    trace = []
    with open(path) as f:
        for line in f:
            if not line.startswith("pc="):
                continue
            fields = dict(kv.split("=", 1) for kv in line.split())
            pc, word, nxt = int(fields["pc"], 16), int(fields["inst"], 16), int(fields["next"], 16)
            d = decode(word)
            d.update(pc=pc, next=nxt, ram=False, csr=fields["csr"])
            if fields["mem"] != "-":
                addr = int(fields["mem"].split(":")[1], 16)
                d["ram"] = RAM_BASE <= addr < RAM_END
            d["redirect"] = d["jal"] or d["jalr"] or (d["branch"] and nxt != pc + 4)
            trace.append(d)
    return trace


def run(trace, variant, i_wait, d_wait, region=1, div_latency=34, depth=4, one_out=True):
    early_variant = variant == "EarlyBranch"
    n = len(trace)
    # region: from the commit of the start marker (csrw mcountinhibit, zero) to the stop marker
    starts = [i for i, d in enumerate(trace) if d["csr"] == "320:00000000"]
    start = starts[region - 1]
    stop = next(i for i, d in enumerate(trace) if i > start and d["csr"].startswith("320:") and d["csr"] != "320:00000000")

    # fetch unit
    pc_i = 0          # index of the next instruction to request (program order of the trace)
    expected_i = 0    # index of the next response kept
    outstanding, dropping, queue, inflight = 0, 0, [], []  # inflight: (answer cycle, index or None)
    gap = OTHER
    # pipeline: slots are ("i", index) or ("b", event)
    ex, mem = ("b", OTHER), ("b", OTHER)
    mem_left = 0      # cycles MEM's instruction still waits
    events = {k: 0 for k in (1, 4, 5, 6, 7, 8)}
    div_left = 0      # cycles EX's division still needs before it is done
    fetch = {"requests": 0, "dropped": 0, "idle": 0}  # in the region: fetches, of them dropped, cycles with none outstanding
    counting, cycles, instret, t = False, 0, 0, 0
    committed = -1

    def reads(d, p):
        return p["rd"] != 0 and (d["rs1"] == p["rd"] or d["rs2"] == p["rd"])

    while committed < stop:
        # ---- MEM
        completes = commit = False
        if mem[0] == "i":
            if mem_left == 0:
                completes = commit = True
            else:
                mem_left -= 1
        mem_free = mem[0] == "b" or completes
        if counting:
            cycles += 1
            if commit:
                instret += 1
            elif mem[0] == "i":
                events[7] += 1
            else:
                events[mem[1]] += 1
        if commit:
            committed = mem[1]
            if committed == start:
                counting = True
        # ---- EX
        ex_valid = ex[0] == "i"
        ex_done = not ex_valid or div_left == 0
        if ex_valid and div_left:
            div_left -= 1  # the divider works whether or not MEM can take the result
        ex_moves = ex_valid and mem_free and ex_done
        ex_free = not ex_valid or (mem_free and ex_done)
        ex_redirect = None
        if not early_variant and ex_moves and trace[ex[1]]["redirect"]:
            ex_redirect = ex[1] + 1
        # ---- ID
        head = queue[0] if queue else None
        id_redirect = None
        stall = False
        if head is not None:
            d = trace[head]
            pe = trace[ex[1]] if ex_valid else None
            pm = trace[mem[1]] if mem[0] == "i" else None
            mem_waits = pm is not None and not completes
            r_ex = pe is not None and reads(d, pe)
            r_mem = pm is not None and reads(d, pm)
            fwd = (r_ex and pe["late"]) or (r_mem and pm["late"] and mem_waits)
            if variant == "Stall":
                stall = r_ex or r_mem
            elif early_variant and (d["branch"] or d["jalr"]):
                stall = r_ex or (r_mem and pm["late"])
            else:
                stall = fwd
        flush_id_ex = ex_redirect is not None
        id_issue = head is not None and ex_free and not stall and not flush_id_ex
        if id_issue and early_variant and trace[head]["redirect"]:
            id_redirect = head + 1
        bubble = gap if head is None else (LOADUSE if stall else OTHER)
        if flush_id_ex:
            ex_next = ("b", FLUSH)
        elif not ex_free:
            ex_next = ex
        elif id_issue:
            ex_next = ("i", head)
        else:
            ex_next = ("b", bubble)
        if mem_free and ex_valid and not ex_done:
            mem_next, new_left = ("b", DIVBUSY), 0
        elif mem_free:
            mem_next = ex if ex_valid else ("b", ex[1])
            new_left = d_wait if ex_valid and trace[ex[1]]["ram"] else 0
        else:
            mem_next, new_left = mem, mem_left
        if id_issue:
            queue.pop(0)
        # ---- fetch
        redirect = ex_redirect if ex_redirect is not None else id_redirect
        fire = outstanding + len(queue) + (1 if id_issue else 0) < depth  # registers: count before the dequeue
        resp = None
        if inflight and inflight[0][0] == t:
            resp = inflight.pop(0)
        if one_out:
            # Axi4LiteMaster: free while nothing is outstanding or in the cycle of the response
            fire = fire and (outstanding == 0 or resp is not None)
        if fire:
            if i_wait == 0 and not inflight:
                resp_now = (t, pc_i)
                if resp is None:
                    resp = resp_now
                else:
                    inflight.append((t + 1, pc_i))
            else:
                inflight.append((t + i_wait, pc_i))
        if counting:
            fetch["requests"] += fire
            fetch["dropped"] += resp is not None and (dropping > 0 or redirect is not None)
            fetch["idle"] += outstanding == 0 and not fire
        in_flight = outstanding + (1 if fire else 0) - (1 if resp is not None else 0)
        keep = resp is not None and dropping == 0 and redirect is None
        if redirect is not None:
            dropping = in_flight
            queue = []
            pc_i = expected_i = redirect
            # requests still in flight are dropped: they belong to the old path
        else:
            if resp is not None and dropping:
                dropping -= 1
            if fire:
                pc_i += 1
            if keep:
                queue.append(expected_i)
                expected_i += 1
        outstanding = in_flight
        gap = FLUSH if redirect is not None else IWAIT
        if ex_next[0] == "i" and ex_next is not ex:
            div_left = div_latency if trace[ex_next[1]]["div"] else 0
        ex, mem, mem_left = ex_next, mem_next, new_left
        t += 1
        if t > 50 * n + 1000:
            raise RuntimeError("model does not finish")
    run.fetch = fetch
    return cycles, instret, events


if __name__ == "__main__":
    log, variant, iw, dw = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    region = int(sys.argv[5]) if len(sys.argv) > 5 else 1
    div_latency = int(sys.argv[6]) if len(sys.argv) > 6 else 34
    depth = int(sys.argv[7]) if len(sys.argv) > 7 else 4
    one_out = (int(sys.argv[8]) if len(sys.argv) > 8 else 1) == 1
    tr = load(log)
    c, i, ev = run(tr, variant, iw, dw, region, div_latency, depth, one_out)
    print(f"{variant} I_WAIT={iw} D_WAIT={dw} region={region} depth={depth} one_out={int(one_out)}: cycles={c} instret={i} cpi={c / i:.3f} "
          + " ".join(f"hpm{k}={v}" for k, v in sorted(ev.items()))
          + " fetch: " + " ".join(f"{k}={v}" for k, v in run.fetch.items()))
