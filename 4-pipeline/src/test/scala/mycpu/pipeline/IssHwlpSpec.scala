// SPDX-License-Identifier: MIT
// MyCPU is freely redistributable under the MIT License. See the file
// "LICENSE" for information on usage and redistribution of this file.

package mycpu.pipeline

import mycpu.common._
import mycpu.csrtrap.{ClintModel, IssCsr, T3}
import org.scalatest.flatspec.AnyFlatSpec
import riscv.{Reg, Rv32i}

import java.util.stream.LongStream

/** The hardware loops in the golden model, by the rules of `docs/hwlp/spec.md`. No RTL is run.
  *
  * Programs run in [[T3.frame]], whose handler counts traps in `s4`, leaves the last `mcause` and
  * `mepc` in `s1` and `s2`, and returns behind an exception and to an interrupted instruction.
  */
class IssHwlpSpec extends AnyFlatSpec {
  private val config = IssCsr.T3.copy(xcvhwlp = true)

  /** One step: its record, and the two loops before and after it. */
  private case class Step(r: IssRetire, before: Seq[HwLoop], after: Seq[HwLoop])

  private class Run(body: String, setup: Iss => Unit = _ => (), maxSteps: Int = 100000) {
    val program: riscv.Program = AsmX.assemble(T3.frame(body), xcvhwlp = true)
    val iss: Iss               = Iss(MemImage(program), config, devices = IssCsr.devices())
    setup(iss)
    private def loops    = Seq(iss.hwLoop(0), iss.hwLoop(1))
    val steps: Seq[Step] = {
      val out = scala.collection.mutable.ArrayBuffer[Step]()
      while (!iss.done && out.size < maxSteps) {
        val before = loops
        out += Step(iss.step(), before, loops)
      }
      out.toSeq
    }
    assert(iss.exit.contains(0), s"the program did not exit:\n${steps.takeRight(5).map(_.r).mkString("\n")}")
    def reg(name: String): Long  = iss.reg(Reg(name))
    def at(symbol: String): Long = program.symbols(symbol)
    def traps: Seq[Step]         = steps.filter(_.r.trap.isDefined)
  }

  private val three            = "addi a1, a1, 1; addi a2, a2, 2; addi a3, a3, 3"
  private def addis(n: Int)    = Seq.fill(n)("addi a1, a1, 1").mkString("; ")
  private def clear(r: String) = r.split(" ").map(n => s"li $n, 0").mkString("; ")

  // ---- rule 1

  // the words of the table in CV32E40P's manual (instruction_set_extensions.rst 429-449), by hand
  private val encodings = Seq(
    "cv.starti 1, 3"     -> 0x003040abL,
    "cv.start 0, a0"     -> 0x0005412bL,
    "cv.endi 0, 1"       -> 0x0010422bL,
    "cv.end 1, a1"       -> 0x0005c3abL,
    "cv.counti 1, 4095"  -> 0xfff044abL,
    "cv.count 0, t0"     -> 0x0002c52bL,
    "cv.setupi 0, 10, 4" -> 0x00a2462bL,
    "cv.setup 1, t6, 2"  -> 0x002fc7abL
  )

  "the hardware loop instructions" should "be assembled, decoded and disassembled as in the manual" in {
    for ((text, word) <- encodings) {
      assert(AsmX.assemble(text, xcvhwlp = true).words == Seq(word), text)
      assert(AsmX.disassemble(word, xcvhwlp = true).replace(" zero", " x0") == text)
      assert(AsmX.decode(word, xcvhwlp = true).exists(i => text.startsWith(i.name + " ")), text)
    }
  }

  they should "take a label as a distance, and refuse one that does not fit" in {
    def asm(source: String) = AsmX.assemble(source, xcvhwlp = true)
    val p                   = asm(s"cv.setupi 0, 10, 1f; $three; 1: here: cv.endi 1, end; nop; end: nop")
    assert(p.words.head == 0x00a2462bL && AsmX.disassemble(p.words(4), xcvhwlp = true) == "cv.endi 1, 2")
    assert(p.symbols.keySet == Set("here", "end"), "no label is added")
    asm(s"cv.setupi 0, 2, e; ${addis(30)}; e: nop")
    for (
      bad <- Seq(
        s"cv.setupi 0, 2, e; ${addis(31)}; e: nop", // 31 instructions
        "e: nop; cv.setupi 0, 2, e",                // behind it
        "cv.setup 2, a0, 4",
        "cv.counti 0, 4096",
        "cv.count 0, 5"
      )
    ) intercept[IllegalArgumentException](asm(bad))
  }

  they should "not exist without the flag, which changes no other word" in {
    val rnd = new scala.util.Random(1)
    for (_ <- 0 until 200000) {
      val word  = rnd.nextLong() & 0xffffffffL
      val loops = word & ~0x7fL | 0x2b
      assert(AsmX.decode(loops).isEmpty && Rv32i.decode(loops).isEmpty)
      if ((word & 0x7f) != 0x2b) assert(AsmX.decode(word, xcvhwlp = true) == AsmX.decode(word))
    }
    for ((text, word) <- encodings) {
      intercept[Exception](AsmX.assemble(text))
      assert(AsmX.decode(word).isEmpty && AsmX.disassemble(word) == f".word 0x$word%08x")
      val iss = Iss(MemImage(AsmX.assemble(T3.frame(f".word 0x$word%08x"))), IssCsr.T3, devices = IssCsr.devices())
      assert(iss.run().flatMap(_.trap).map(_.cause) == Seq(Trap.Illegal), text)
    }
    assert(!new Iss(IssCsr.T3).csrExists(Csr.lpcount(0)) && new Iss(config).csrExists(Csr.lpcount(0)))
  }

  "every other word of the opcode" should "be an illegal instruction that changes no loop register" in {
    val reserved = (0 until 8).filter(_ != 4).map(f3 => 0x00a2462bL & ~0x7000L | f3 << 12) ++ // funct3
      (8 until 16).map(f4 => 0x0000402bL | f4 << 8) ++ // funct4
      Seq(0, 2, 4).map(f4 => 0x0000402bL | f4 << 8 | 1 << 15) ++ // rs1 not 0
      Seq(1, 3, 5).map(f4 => 0x0000402bL | f4 << 8 | 1 << 20) // uimmL not 0
    val run      = new Run(reserved.map(w => f".word 0x$w%08x").mkString("; "))
    assert(run.traps.map(_.r.trap.get) == reserved.map(w => Trap(Trap.Illegal, w)))
    assert(run.traps.forall(t => t.before == t.after))
  }

  "the six CSRs" should "read the registers, whose low address bits are 0, and trap when written" in {
    val run = new Run("""
      li a0, 0x80001003; cv.start 0, a0
      li a0, 0x80002002; cv.end 0, a0
      li a0, 77; cv.count 0, a0
      li a0, 0x80003001; cv.start 1, a0
      li a0, 0x80004003; cv.end 1, a0
      cv.counti 1, 4095
      csrr a2, 0xcc0; csrr a3, 0xcc1; csrr a4, 0xcc2
      csrr a5, 0xcc4; csrr a6, 0xcc5; csrr a7, 0xcc6
      csrrci a0, 0xcc2, 0
      bne a0, a4, bad; bnez s4, bad
      csrw 0xcc2, zero              # illegal: read-only
      csrrsi a0, 0xcc6, 1
      csrr a0, 0xcc3                # illegal: there is no such CSR
      li a0, 0
      j done
    bad:
      li a0, 1
    """)
    assert(
      Seq("a2", "a3", "a4", "a5", "a6", "a7").map(run.reg) ==
        Seq(0x80001000L, 0x80002000L, 77, 0x80003000L, 0x80004000L, 4095)
    )
    assert(run.traps.map(_.r.trap.get.cause) == Seq.fill(3)(Trap.Illegal))
    assert(run.traps.forall(t => t.before == t.after && t.r.trap.get.tval == t.r.inst))
  }

  // ---- rules 2 and 3

  "a loop" should "run its body once for a count of 0 or 1, and as often as the count says above" in {
    for (n <- Seq(0, 1, 2, 3, 4095)) {
      val setups = Seq(
        s"cv.setupi 0, $n, end",
        s"li t0, $n; cv.setup 0, t0, end",
        s"cv.starti 0, start; cv.endi 0, end; cv.counti 0, $n",
        s"la t0, start; cv.start 1, t0; la t0, end; cv.end 1, t0; li t0, $n; cv.count 1, t0; nop"
      )
      for (setup <- setups) {
        val run = new Run(s"${clear("a1 a2 a3")}; $setup; start: $three; end: mv a4, a1")
        val k   = math.max(n, 1)
        assert(Seq("a1", "a2", "a3", "a4").map(run.reg) == Seq(k, 2 * k, 3 * k, k), setup)
        val last = run.steps.filter(_.r.pc == run.at("end") - 4)
        // the last instruction of each iteration: the count before it, and where it goes
        assert(last.map(s => s.before.map(_.count).max) == (if (n == 0) Seq(0) else n to 1 by -1), setup)
        assert(last.init.forall(_.r.nextPc == run.at("start")) && last.last.r.nextPc == run.at("end"), setup)
        assert(run.iss.hwLoop(0).count == 0 && run.iss.hwLoop(1).count == 0)
        assert(run.steps.zip(run.steps.tail).forall { case (a, b) => a.r.nextPc == b.r.pc }, setup)
      }
    }
  }

  it should "run a body of 30 instructions with cv.setupi and one of 100 with cv.setup" in {
    assert(new Run(s"li a1, 0; cv.setupi 0, 7, end; ${addis(30)}; end: nop").reg("a1") == 210)
    assert(new Run(s"li a1, 0; li t0, 7; cv.setup 1, t0, end; ${addis(100)}; end: nop").reg("a1") == 700)
  }

  "the nested example of the manual" should "leave i = 300 and j = 40" in {
    val run = new Run("""
      li a2, 10; li a3, 0; li a4, 0         # N, i, j
      cv.starti 1, start1
      cv.endi   1, end1
      cv.count  1, a2
      nop
      cv.starti 0, start0
      cv.endi   0, end0
      nop
    start1:
      cv.count  0, a2
    start0:
      addi a3, a3, 1; addi a3, a3, 1; addi a3, a3, 1
    end0:
      addi a4, a4, 2; addi a4, a4, 2
    end1:
      nop
    """)
    assert(run.reg("a3") == 300 && run.reg("a4") == 40)
  }

  "the last body instruction" should "read its count before the decrement, and may set up the other loop" in {
    val run = new Run("cv.setupi 0, 2, end; nop; nop; csrr a1, 0xcc2; end: nop")
    assert(run.steps.filter(_.r.rd == Reg("a1")).map(_.r.rdValue) == Seq(2, 1))
    val other = new Run(s"li a1, 0; cv.setupi 1, 3, end; addi a1, a1, 1; nop; cv.counti 0, 0; end: nop")
    assert(other.reg("a1") == 3)
    // an instruction that activates a loop is not an iteration of it, even at its end
    val late = new Run("cv.starti 0, start; cv.endi 0, end; nop; start: nop; nop; cv.counti 0, 2; end: nop")
    assert(late.iss.hwLoop(0).count == 2 && late.steps.count(_.r.pc == late.at("start")) == 1)
  }

  "loop 0" should "come first where both loops end" in {
    // a program cannot show this: the two ends break the constraint of line 66
    val loops = new HwLoops
    for (l <- 0 to 1) loops.setup(riscv.Inst("cv.setupi", rs1 = 4, rs2 = l, imm = 2), 0x100, 0)
    assert(loops.ending(0x10c).contains(0) && loops.endIteration(0, 0x10c) == 0x104)
    assert(loops(0).count == 1 && loops(1).count == 2)
    loops.endIteration(0, 0x10c)
    assert(loops.ending(0x10c).contains(1))
  }

  // ---- rule 4

  // both levels, with a memory access, a division and a last instruction that writes a register
  private val interrupted = """
      la a5, data; li a1, 0; li a2, 0; li a3, 3; li a6, 1000
      cv.setupi 1, 3, end1
    start1:
      addi a2, a2, 5
      cv.setup 0, a3, end0
    start0:
      lw a4, 0(a5)
      add a1, a1, a4
      divu a6, a6, a3
      addi a6, a6, 100
    end0:
      addi a2, a2, 7
      sw a2, 4(a5)
    end1:
      nop
      j done
      .data
    data: .word 11, 0
      .text
  """

  "a timer interrupt before any instruction" should "save its pc, leave the counts and change no result" in {
    val enable     = s"li t0, 0x80; csrw mie, t0; csrsi mstatus, 8; $interrupted"
    val calm       = new Run(enable) // mtimecmp is all ones: no interrupt
    val (from, to) =
      (calm.steps.indexWhere(_.r.pc == calm.at("start1")), calm.steps.indexWhere(_.r.pc == calm.at("end1")))
    assert(calm.traps.isEmpty && calm.reg("a1") == 99 && from > 0 && to > from)
    val hit = for (n <- from to to) yield {
      // the model alone counts one tick per step, so MTIP rises in front of step n
      val run = new Run(enable, iss => iss.devices.collectFirst { case c: ClintModel => c }.get.mtimecmp = n.toLong)
      val at  = calm.steps(n)
      assert(run.traps.size == 1 && run.steps(n).r.trap.exists(_.code == Trap.Mti), s"step $n")
      val taken = run.steps(n)
      assert(taken.r.pc == at.r.pc && run.reg("s2") == at.r.pc, s"step $n: mepc")
      assert(taken.before == at.before && taken.after == at.before, s"step $n: the counts")
      // without the handler, the run is the calm one
      val resumed = run.steps.indexWhere(s => s.r.pc == at.r.pc && s.r.retired, n)
      val rest    = run.steps.take(n) ++ run.steps.drop(resumed)
      assert(run.steps.slice(n + 1, resumed).forall(s => s.before == at.before && s.after == at.before))
      assert(rest.map(_.r).take(to + 1) == calm.steps.map(_.r).take(to + 1), s"step $n")
      at
    }
    val body = calm.at("start1") until calm.at("end1") by 4
    assert(body.forall(pc => hit.exists(_.r.pc == pc)), "every body instruction of both loops")
    for (l <- 0 to 1)
      assert(
        hit.exists(s => s.r.pc == s.before(l).last && s.before(l).count > 1),
        s"the last one of loop $l, before a wrap"
      )
  }

  "an exception" should "leave the counts, also on the last body instruction" in {
    for (k <- 0 to 2) {
      val body = Seq("addi a1, a1, 1", "addi a1, a1, 1", "addi a1, a1, 1").updated(k, "csrw 0xcc0, a1")
      val run  = new Run(s"li a1, 0; cv.setupi 0, 2, end; ${body.mkString("; ")}; end: nop")
      // the handler of the frame only adds 4 to mepc, so it leaves the loop early at the last one
      val times = if (k == 2) 1 else 2
      assert(run.traps.size == times && run.traps.forall(t => t.before == t.after), s"position $k")
      assert(run.reg("a1") == 2 * times && run.iss.hwLoop(0).count == (if (k == 2) 2 else 0), s"position $k")
    }
  }

  // ---- rule 6

  /** The constraint (its line in the manual) that `body` breaks, and the symbol where it does. */
  private val violations = Seq(
    58 -> "cv.counti 0, 5; at: nop",
    60 -> "cv.setupi 0, 2, end; nop; at: cv.endi 0, end; nop; end: nop",
    60 -> "cv.setupi 1, 2, end; nop; at: cv.setupi 1, 2, end; nop; nop; nop; end: nop",
    64 -> "cv.setupi 0, 2, end; at: nop; nop; end: nop",
    66 -> "cv.setupi 1, 2, end; cv.setupi 0, 2, 1f; at: nop; nop; nop; 1: nop; end: nop",
    66 -> "cv.setupi 1, 2, end; nop; cv.setupi 0, 2, end; at: nop; nop; nop; end: nop",
    73 -> "cv.starti 0, start; cv.endi 0, end; cv.counti 0, 2; j at; start: nop; at: nop; nop; end: nop",
    73 -> "cv.starti 0, start; cv.endi 0, end; nop; start: cv.counti 0, 2; at: nop; nop; end: nop",
    75 -> "cv.setupi 0, 2, end; nop; at: cv.counti 0, 0; nop; end: nop",
    75 -> "cv.setupi 1, 2, end; nop; nop; at: cv.count 1, a1; end: nop",
    79 -> "cv.setupi 0, 2, end; nop; at: jal ra, end; nop; end: nop",
    79 -> "cv.setupi 0, 2, end; nop; at: jalr ra, 0(ra); nop; end: nop",
    79 -> "cv.setupi 0, 2, end; nop; nop; at: bne zero, zero, end; end: nop",
    81 -> "cv.setupi 0, 2, end; nop; at: fence; nop; end: nop",
    81 -> "cv.setupi 0, 2, end; nop; at: fence.i; nop; end: nop",
    83 -> "cv.setupi 0, 2, end; nop; at: mret; nop; end: nop",
    83 -> "csrwi mie, 8; cv.setupi 0, 2, end; nop; at: wfi; nop; end: nop"
  )

  "a broken constraint" should "stop the model with its line and the pc" in {
    for ((line, body) <- violations) {
      val at = AsmX.assemble(T3.frame(body), xcvhwlp = true).symbols("at")
      // msip is set, so that a wfi does not put the model to sleep
      val awake = (iss: Iss) => iss.mipHw = 1L << Trap.Msi
      val e     = intercept[HwLoopException](new Run(body, awake))
      assert(e.line == line && e.pc == at, s"$body: ${e.getMessage}")
      assert(e.getMessage.contains(s"line $line") && e.getMessage.contains(f"0x$at%08x"))
    }
  }

  "what the constraints allow" should "run" in {
    // an inactive loop has no constraints
    new Run("cv.setupi 0, 0, end; nop; j 1f; 1: nop; end: nop")
    // lpend1 = lpend0 + 8, with the inner body at the start of the outer one
    val run = new Run(s"""
      li a1, 0; li a2, 0; li t0, 4
      cv.starti 0, start; cv.endi 0, end0
      cv.starti 1, outer; cv.endi 1, end1; cv.counti 1, 3
    outer:
      cv.count 0, t0
    start:
      ${addis(3)}
    end0:
      addi a2, a2, 1; addi a2, a2, 1
    end1:
      nop""")
    assert(run.reg("a1") == 36 && run.reg("a2") == 6)
    // words that trap do not break a constraint: an ecall, a compressed instruction and a dret
    val traps = new Run("cv.setupi 0, 2, end; ecall; .word 0x00010001; .word 0x7b200073; nop; end: nop").traps
    assert(traps.map(_.r.trap.get.cause) == Seq.fill(2)(Seq(Trap.EcallM, Trap.Illegal, Trap.Illegal)).flatten)
  }

  "the random programs with hardware loops" should "run to their ecall and break no constraint" in {
    // what each loop was: how it was set up, its level, count, distance to the body and size, and
    // the distance from its end to that of the loop around it
    case class Loop(form: String, level: Int, count: Long, before: Long, size: Long, behind: Option[Long])
    def run(seed: Long): Set[Loop] = {
      val iss   = T4.hwlpModel(IssSample.Model).load(T4.hwlpProgram(seed))
      val found = Set.newBuilder[Loop]
      var traps = Seq[Trap]()
      var steps = 0
      while (!iss.done && steps < 100000) {
        val r =
          try iss.step()
          catch { case e: HwLoopException => fail(s"seed $seed: ${e.getMessage}") }
        steps += 1
        traps ++= r.trap
        for (i <- AsmX.decodeExt(r.inst, xcvhwlp = true) if Set("cv.setupi", "cv.setup", "cv.count")(i.name)) {
          val (loop, outer) = (iss.hwLoop(i.rs2), iss.hwLoop(1))
          val behind        = Option.when(i.rs2 == 0 && outer.active)(outer.end - loop.end)
          found += Loop(i.name, i.rs2, loop.count, (loop.start - r.nextPc) / 4, (loop.end - loop.start) / 4, behind)
        }
      }
      assert(iss.exit.contains(0) && traps.map(_.cause) == Seq(Trap.EcallM), s"seed $seed: $traps after $steps steps")
      assert(!iss.hwLoop(0).active && !iss.hwLoop(1).active, s"seed $seed")
      found.result()
    }
    val loops = LongStream.range(0, 10000).parallel().mapToObj[Set[Loop]](s => run(s)).reduce(Set[Loop](), _ ++ _)
    for (form <- Seq("cv.setupi", "cv.setup", "cv.count"); level <- 0 to 1) {
      val these = loops.filter(l => l.form == form && l.level == level)
      assert(these.map(_.count) == (0L to 9L).toSet, s"$form $level")
      assert(these.map(_.before) == (if (form == "cv.count") (0L to 5L).toSet else Set(0L)), s"$form $level")
      assert(these.map(_.size).min == 3 && these.map(_.size).max == 30, s"$form $level")
    }
    assert(loops.flatMap(_.behind) == Set(8L, 12L, 16L), "the ends of a nest")
  }

  they should "be the programs without hardware loops, with the loops added" in {
    for (seed <- 0L until 200L) {
      val plain = RandomProgramX(seed, m = true, csr = true).linesIterator.toSeq.tail // without the header
      val loops = RandomProgramX(seed, m = true, csr = true, hwlp = true).linesIterator
      assert(plain.forall(line => loops.contains(line)), s"seed $seed") // in this order: an iterator
    }
  }

  "the kernels with hardware loops" should "print the expected output" in {
    val iss = Iss(T3.elf("hwlp-kern").image, config, devices = IssCsr.devices())
    while (!iss.done) iss.step()
    val console = iss.devices.collect {
      case s: SimCtrlModel => s.console.toString; case u: UartModel => u.tx.toString
    }.mkString
    val file     = TestTools.root.resolve("software/programs/hwlp-kern/expected.txt")
    val expected = new String(java.nio.file.Files.readAllBytes(file)).linesIterator.toSeq
    assert(iss.exit.contains(0) && console.linesIterator.filter(_.startsWith("check:")).toSeq == expected)
  }
}
