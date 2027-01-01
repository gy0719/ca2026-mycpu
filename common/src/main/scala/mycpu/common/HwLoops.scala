// SPDX-License-Identifier: MIT
// MyCPU is freely redistributable under the MIT License. See the file
// "LICENSE" for information on usage and redistribution of this file.

package mycpu.common

import riscv.Inst

/** The registers of one hardware loop: the address of the first body instruction, the address
  * behind the last one, and the iterations that are left (`docs/hwlp/spec.md`, "State").
  */
case class HwLoop(start: Long = 0, end: Long = 0, count: Long = 0) {

  /** A loop with a count of 0 does nothing (rule 3). */
  def active: Boolean = count != 0

  /** The address of the last body instruction; it wraps at 2^32. */
  def last: Long = (end - 4) & 0xffffffffL

  def contains(pc: Long): Boolean = start <= pc && pc <= last
}

/** The program breaks a constraint of the hardware loops at `pc` (rule 6). `line` is the line of
  * CV32E40P's `corev_hw_loop.rst` that states the constraint, as in the table of rule 6.
  */
class HwLoopException(val line: Int, val pc: Long, message: String)
    extends IllegalStateException(f"$message at 0x$pc%08x (spec.md rule 6, corev_hw_loop.rst line $line)")

/** The two hardware loops of the golden model ([[Iss]] with `IssConfig.xcvhwlp`), by the rules of
  * `docs/hwlp/spec.md`. Loop 0 is the inner one of a nest. Like the rest of the model it is
  * written from the specification and independently of the RTL.
  */
final class HwLoops {
  private val loops = Array(HwLoop(), HwLoop())

  // for line 73: whether the instruction before this one was in the body of each loop, with the
  // loop active, and whether it was an `mret`
  private val inside   = Array(false, false)
  private var returned = false

  def apply(l: Int): HwLoop = loops(l)

  /** The value of CSR `addr`, if it is one of the six. */
  def csr(addr: Int): Option[Long] = HwLoops.csrs.get(addr).map { case (l, field) => field(loops(l)) }

  /** Executes setup instruction `i` at `pc`, whose source register holds `rs1` (rule 1). */
  def setup(i: Inst, pc: Long, rs1: Long): Unit = {
    val l                  = i.rs2
    val old                = loops(l)
    def ahead(words: Long) = (pc + 4 * words) & 0xffffffffL
    def aligned(v: Long)   = v & 0xfffffffcL // bits 1 and 0 are ignored
    loops(l) = i.name match {
      case "cv.starti" => old.copy(start = ahead(i.imm))
      case "cv.start"  => old.copy(start = aligned(rs1))
      case "cv.endi"   => old.copy(end = ahead(i.imm))
      case "cv.end"    => old.copy(end = aligned(rs1))
      case "cv.counti" => old.copy(count = i.imm)
      case "cv.count"  => old.copy(count = rs1)
      case "cv.setupi" => HwLoop(ahead(1), ahead(i.rs1), i.imm) // uimmS is in the rs1 field
      case "cv.setup"  => HwLoop(ahead(1), ahead(i.imm), rs1)
    }
  }

  /** The loop whose iteration the instruction at `pc` ends if it retires, loop 0 first (rule 2).
    * It is asked before the instruction executes: an instruction that activates a loop is not an
    * iteration of it.
    */
  def ending(pc: Long): Option[Int] =
    if (loops(0).active && pc == loops(0).last) Some(0)
    else if (loops(1).active && pc == loops(1).last) Some(1)
    else None

  /** Ends an iteration of loop `l` with the instruction at `pc`, and returns the next pc (rule 2). */
  def endIteration(l: Int, pc: Long): Long = {
    val loop = loops(l)
    loops(l) = loop.copy(count = loop.count - 1)
    if (loop.count > 1) loop.start else (pc + 4) & 0xffffffffL
  }

  /** Checks the constraints (rule 6) for the instruction at `pc`, before it executes; `inst` is
    * None for a word that traps, which breaks no constraint by itself.
    */
  def check(pc: Long, inst: Option[Inst]): Unit = {
    val name = inst.fold("")(_.name)
    for (l <- 0 to 1) {
      val loop = loops(l)
      val in   = loop.active && loop.contains(pc)
      if (in) {
        def broken(line: Int, what: String) = throw new HwLoopException(line, pc, s"hardware loop $l: $what")
        // the registers
        if (loop.end <= loop.start)
          broken(58, f"its end 0x${loop.end}%x is not greater than its start 0x${loop.start}%x")
        if (loop.end - loop.start < 12) broken(64, s"its body has ${(loop.end - loop.start) / 4} instructions, not 3")
        val (inner, outer) = (loops(0), loops(1))
        if (l == 1 && inner.active && inner.contains(pc) && outer.end < inner.end + 8)
          broken(66, f"its end 0x${outer.end}%x is not 8 bytes behind the end 0x${inner.end}%x of loop 0")
        if (pc != loop.start && !inside(l) && !returned) broken(73, "its body is entered behind the start")
        // the instruction
        for (i <- inst if AsmX.isHwlp(name) && i.rs2 == l)
          if (name.startsWith("cv.count")) broken(75, s"$name changes its count in its body")
          else broken(60, s"$name changes its start or end while its count is not 0")
        if (HwLoops.jumps(name)) broken(79, s"$name in its body")
        if (name == "fence" || name == "fence.i") broken(81, s"$name in its body")
        if (name == "mret" || name == "wfi") broken(83, s"$name in its body")
      }
      inside(l) = in
    }
    returned = name == "mret"
  }
}

object HwLoops {
  private val jumps = Set("jal", "jalr", "beq", "bne", "blt", "bge", "bltu", "bgeu")

  /** The CSRs: address -> the loop and the register. All are read-only by their address (0xCxx). */
  private val csrs: Map[Int, (Int, HwLoop => Long)] = (0 to 1).flatMap { l =>
    Seq[(Int, (Int, HwLoop => Long))](
      Csr.lpstart(l) -> (l -> (_.start)),
      Csr.lpend(l)   -> (l -> (_.end)),
      Csr.lpcount(l) -> (l -> (_.count))
    )
  }.toMap

  /** Whether CSR `addr` is one of the six. */
  def isCsr(addr: Int): Boolean = csrs.contains(addr)
}
