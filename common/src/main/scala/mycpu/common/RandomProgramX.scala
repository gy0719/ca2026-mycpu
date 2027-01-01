// SPDX-License-Identifier: MIT
// MyCPU is freely redistributable under the MIT License. See the file
// "LICENSE" for information on usage and redistribution of this file.

package mycpu.common

import riscv.RandomProgram

import scala.util.Random

/** Constrained random programs for co-simulation (VER-05): the bootcamp's RV32I programs
  * (`riscv.RandomProgram`, the same program for the same seed and length) with M and CSR
  * instructions added between their slots, assembled with [[AsmX]]. Added instructions never write
  * `s10` or `s11`, so the bootcamp's construction still holds: branches go forward, loads and
  * stores stay in the data area, and the program ends.
  *
  *   - `m`: M instructions, some with an operand set just before to a corner value (0, 1, -1,
  *     `0x8000_0000`, `0x7fff_ffff`), so division by zero and `MIN / -1` occur.
  *   - `csr`: CSR instructions of every form. They write only CSRs whose writes change no control
  *     flow (`mscratch`, `mepc`, `mcause`, `mtval`, `mie`, `mcountinhibit`, `mcycle`, `minstret`,
  *     `mhpmcounter3`, `mhpmevent3`, `misa`, `mip`); others, read-only ones included, are only
  *     read (with rs1 = x0 or uimm = 0, which does not write). `mstatus.MIE` stays 0, so no
  *     interrupt is taken. The program sets `mtvec` first, and its final `ecall` traps to a
  *     handler that writes `mcause - 11` (0 for that `ecall`) to SimCtrl `EXIT`: run it on a model
  *     with SimCtrl ([[Iss.simDevices]]).
  *   - `hwlp`: hardware loops (`docs/hwlp/spec.md`), single ones of either level and nests, whose
  *     bodies are drawn from the program's own ALU, load and store slots and, with `m`, from M
  *     instructions. Counts are 0 to 9. The loops take the three ways of setting one up in turn:
  *     `cv.setupi`, `cv.setup`, and the long form (`cv.starti`, `cv.endi`, `cv.count`), which
  *     alone has 0 to 5 instructions between the setup and the body. They keep every constraint
  *     of the loops: no branch leads into a body, and the end of an outer loop is at least 8
  *     bytes behind that of the inner one. Assemble the program with `xcvhwlp`. Everything else
  *     in it is as without `hwlp`.
  *
  * Without `m`, `csr` and `hwlp` the program is the bootcamp's, unchanged, ending with `ecall`.
  */
object RandomProgramX {
  private val writable = (0 to 25) ++ (28 to 31) // as RandomProgram: not s10, not s11
  private val corners  = Seq("0", "1", "-1", "0x80000000", "0x7fffffff")
  private val mOps     = Seq("mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu")
  private val written  = Seq(
    "mscratch",
    "mepc",
    "mcause",
    "mtval",
    "mie",
    "mcountinhibit",
    "mcycle",
    "minstret",
    "mhpmcounter3",
    "mhpmevent3",
    "misa",
    "mip"
  )
  private val readOnly = Seq(
    "mstatus",
    "mtvec",
    "mhartid",
    "mvendorid",
    "cycle",
    "instret",
    "time",
    "hpmcounter3",
    "mcycleh",
    "minstreth",
    "mhpmcounter11",
    "mstatush"
  )
  private val slot = """L(\d+):.*""".r

  /** The program for `seed`, with `length` slots of the bootcamp's generator. */
  def apply(
      seed: Long,
      m: Boolean = false,
      csr: Boolean = false,
      length: Int = 200,
      hwlp: Boolean = false
  ): String = {
    val program = RandomProgram(seed, length)
    if (!m && !csr && !hwlp) return program
    val rnd                    = new Random(seed ^ 0x5eed5eedL)
    def pick[T](xs: Seq[T]): T = xs(rnd.nextInt(xs.size))
    def rd                     = s"x${pick(writable)}"
    def rs                     = s"x${rnd.nextInt(32)}"

    def csrInstruction: String =
      if (rnd.nextInt(3) == 0) { // a read only
        val c = pick(readOnly ++ written)
        rnd.nextInt(4) match {
          case 0 => s"csrrs  $rd, $c, x0"
          case 1 => s"csrrc  $rd, $c, x0"
          case 2 => s"csrrsi $rd, $c, 0"
          case _ => s"csrrci $rd, $c, 0"
        }
      } else {
        val c  = pick(written)
        val op = pick(Seq("csrrw", "csrrs", "csrrc", "csrrwi", "csrrsi", "csrrci"))
        if (op.endsWith("i")) s"$op $rd, $c, ${rnd.nextInt(32)}" else s"$op $rd, $c, $rs"
      }

    val loops   = Option.when(hwlp)(new Loops(seed, program, m))
    val options = s"m = $m, csr = $csr" + (if (hwlp) ", hwlp = true" else "")

    // added instructions go just before a slot's label, so they belong to the slot before it and a
    // branch to the label skips them
    val body = program.linesIterator.toSeq.flatMap {
      case line @ slot(n) if n.toInt < length =>
        val added = (if (m && rnd.nextInt(4) == 0) mInstruction(rnd) else Nil) ++
          (if (csr && rnd.nextInt(4) == 0) Seq(csrInstruction) else Nil) ++
          loops.fold(Seq[String]())(_.next())
        added.map("    " + _) :+ line
      case line if csr && line.startsWith(s"L$length:") =>
        Seq(
          line,
          "rpx_trap:",
          "    csrr  t0, mcause",
          "    addi  t0, t0, -11",
          f"    li    t1, 0x${MemMap.simCtrlBase + MemMap.SimCtrl.Exit}%x",
          "    sw    t0, 0(t1)",
          "1:  j     1b"
        )
      case line if csr && line.startsWith("# RandomProgram") =>
        Seq(
          s"# RandomProgramX(seed = $seed, $options), from $line",
          "    la    t0, rpx_trap",
          "    csrw  mtvec, t0"
        )
      case line if line.startsWith("# RandomProgram") =>
        Seq(s"# RandomProgramX(seed = $seed, $options), from $line")
      case line => Seq(line)
    }
    body.mkString("", "\n", "\n")
  }

  private def mInstruction(rnd: Random): Seq[String] = {
    def pick[T](xs: Seq[T]): T = xs(rnd.nextInt(xs.size))
    def rd                     = s"x${pick(writable)}"
    def rs                     = s"x${rnd.nextInt(32)}"
    if (rnd.nextInt(3) == 0) { // a corner operand, in a register of its own
      val r      = s"x${pick(writable.filter(_ != 0))}"
      val (a, b) = if (rnd.nextBoolean()) (r, rs) else (rs, r)
      Seq(s"li    $r, ${pick(corners)}", s"${pick(mOps)} $rd, $a, $b")
    } else Seq(s"${pick(mOps)} $rd, $rs, $rs")
  }

  /** The hardware loops of the program for `seed`. They have random numbers of their own, so they
    * change nothing else in the program.
    */
  private class Loops(seed: Long, program: String, m: Boolean) {
    private val rnd                    = new Random(seed ^ 0x4c00b5L)
    private def pick[T](xs: Seq[T]): T = xs(rnd.nextInt(xs.size))
    private var form                   = rnd.nextInt(3) // how the next loop is set up
    private var labels                 = 0

    // the slots that may stand in a body, each with its instructions: a load may have two, which
    // belong together. The others are branches, jumps (a jalr is an auipc and a jalr) and fences.
    private val slots: IndexedSeq[Seq[String]] = {
      val control = Set("beq", "bne", "blt", "bge", "bltu", "bgeu", "jal", "jalr", "fence", "ecall")
      val lines   = program.linesIterator.toSeq.dropWhile(!_.startsWith("L0:")).takeWhile(!_.contains("ecall"))
      val all     = lines.foldLeft(Vector[Vector[String]]()) {
        case (done, line @ slot(_)) => done :+ Vector(line.dropWhile(_ != ':').drop(1).trim)
        case (done, line)           => done.init :+ (done.last :+ line.trim)
      }
      all.filter(!_.exists(i => control(i.takeWhile(!_.isWhitespace))))
    }

    /** How many instructions `riscv.Asm` makes of these: `li` is two for a value that needs them. */
    private def size(lines: Seq[String]): Int = lines.map(l => if (l.endsWith("0x7fffffff")) 2 else 1).sum

    /** Exactly `n` instructions. */
    private def draw(n: Int): Seq[String] =
      if (n == 0) Nil
      else {
        val next = if (slots.isEmpty || (m && rnd.nextInt(4) == 0)) mOrNop else pick(slots)
        if (size(next) > n) draw(n) else next ++ draw(n - size(next))
      }
    private def mOrNop = if (m) mInstruction(rnd) else Seq("nop")

    /** Loop `l` around `body`, set up in the form whose turn it is. */
    private def loop(l: Int)(body: => Seq[String]): Seq[String] = {
      val (turn, n, times) = (form, labels, rnd.nextInt(10))
      form = (form + 1) % 3
      labels += 1
      val (start, end) = (s"rpx_start$n", s"rpx_end$n")
      val r            = s"x${pick(writable.filter(_ != 0))}"
      val count        = s"li    $r, $times"
      val setup        = turn match {
        case 0 => Seq(s"cv.setupi $l, $times, $end")
        case 1 => Seq(count, s"cv.setup $l, $r, $end")
        case _ =>
          val addresses = Seq(s"cv.starti $l, $start", s"cv.endi $l, $end")
          (if (rnd.nextBoolean()) count +: addresses else addresses :+ count) ++
            Seq(s"cv.count $l, $r") ++ draw(rnd.nextInt(6))
      }
      setup ++ Seq(s"$start:") ++ body ++ Seq(s"$end:")
    }

    /** The loops in front of the next slot: none, one loop, or a nest. The body of an outer loop has
      * at most 24 instructions (3 + 9 for the setup + 8 + 4), so that every form can set it up.
      */
    def next(): Seq[String] =
      if (rnd.nextInt(16) != 0) Nil
      else if (rnd.nextBoolean()) loop(rnd.nextInt(2))(draw(pick(Seq(3, 3, 4, 5, 7, 12, 30))))
      else
        loop(1) {
          draw(rnd.nextInt(4)) ++ loop(0)(draw(pick(Seq(3, 3, 4, 5, 8)))) ++ draw(2 + rnd.nextInt(3))
        }
  }
}
