// SPDX-License-Identifier: MIT
// MyCPU is freely redistributable under the MIT License. See the file
// "LICENSE" for information on usage and redistribution of this file.

package mycpu.csrtrap

/** `mycpu.common.RetireLogCheck` for the T3 system: compares `+retire-log`s of a T3 Verilator
  * model with [[T3.model]] (`make cosim-programs`). The model takes every interrupt itself, from
  * the `mip` of each record. `--tick=<n>` gives the CLINT's tick divisor of the model,
  * and `--hwlp` gives the model the hardware loops (T4 with `HWLP=1`).
  */
object RetireLogCheck {

  /** Arguments: `[--tick=<n>] [--hwlp] [--stalls] (<elf> <retire log>)...`. Exits nonzero on a difference. */
  def main(args: Array[String]): Unit = {
    val (tick, others) = args.partition(_.startsWith("--tick="))
    val (hwlp, rest)   = others.partition(_ == "--hwlp")
    val divisor        = tick.lastOption.map(_.stripPrefix("--tick=").toInt).getOrElse(1)
    mycpu.common.RetireLogCheck.run(rest, T3.model(divisor, hwlp.nonEmpty))
  }
}
