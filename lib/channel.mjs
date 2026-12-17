import { spawn } from 'node:child_process'
import { dirname } from 'node:path'

const STDERR_LIMIT = 4096

/**
 * Start one Python helper for an Agent connection.
 *
 * The helper is a JSONL byte stream owned by NativeClient. This module only
 * starts the process, forwards its pipes, and makes shutdown bounded.
 */
export function createChannel(_owner, native, options = {}) {
  const python = options.pythonPath ?? '/usr/bin/python3'
  const env = {
    ...Object.fromEntries(Object.entries(process.env).filter(([k]) => !/KEY|PASSWORD|SECRET|TOKEN/i.test(k))),
    PYTHONUNBUFFERED: '1',
    DSH_CUA_LINUX_INPUT_BLOCKED: options.inputBlocked ? '1' : '0',
  }
  const child = spawn(python, ['-u', native.helperPath], {
    cwd: dirname(native.helperPath),
    env,
    stdio: ['pipe', 'pipe', 'pipe'],
  })

  let stderrTail = ''
  child.stderr.setEncoding('utf8')
  child.stderr.on('data', (chunk) => {
    stderrTail = (stderrTail + chunk).slice(-STDERR_LIMIT)
  })

  const done = new Promise((resolveDone, rejectDone) => {
    let settled = false
    child.once('error', (error) => {
      if (settled) return
      settled = true
      rejectDone(error)
    })
    child.once('close', (code, signal) => {
      if (settled) return
      settled = true
      if (code === 0 || signal === 'SIGTERM' || signal === 'SIGINT') {
        resolveDone()
        return
      }
      const detail = stderrTail.trim()
      rejectDone(
        new Error(
          `cua-linux helper exited with code=${code} signal=${signal}` +
            (detail ? `: ${detail}` : ''),
        ),
      )
    })
  })
  done.catch(() => {})

  let closing = false
  let killTimer
  const close = () => {
    if (closing) return
    closing = true
    try {
      child.stdin.end()
    } catch {}
    killTimer = setTimeout(
      () => {
        try {
          child.kill('SIGTERM')
        } catch {}
        const force = setTimeout(() => {
          try {
            child.kill('SIGKILL')
          } catch {}
        }, 1500)
        force.unref()
      },
      Math.min(native.graceMs ?? 3000, 3000),
    )
    killTimer.unref()
  }

  const waitForClose = async () => {
    close()
    try {
      await done
    } catch {}
    clearTimeout(killTimer)
  }

  const control = (message) => {
    if (closing || !child.stdin.writable) return
    try {
      child.stdin.write(`${JSON.stringify(message)}\n`)
    } catch {
      // The NativeClient will report a failed connection.
    }
  }

  return {
    stdin: child.stdin,
    stdout: child.stdout,
    done,
    close,
    waitForClose,
    control,
  }
}
