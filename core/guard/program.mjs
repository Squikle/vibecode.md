// Every program that a guard starts is started here, so none opens a window on the owner's screen. OpenCode starts its own service
// with no console, and Windows gives each console program that such a process starts a new one, in a window of the terminal.
// `windowsHide` makes that console a hidden one, and all that the program starts itself has it too.
import { execFile, execFileSync, spawn } from "node:child_process"

const hidden = (how) => ({ ...how, windowsHide: true })
export const runSync = (program, args, how) => execFileSync(program, args, hidden(how))  // its output; throws on a red exit
export const run = (program, args, how, done) => execFile(program, args, hidden(how), done)
export const launch = (program, args, how) => spawn(program, args, hidden(how))
