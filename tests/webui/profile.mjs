// A browser profile of its own for a test, gone two seconds after the test is (the browser has let go of it by then).
import { spawn } from 'node:child_process'; import { mkdtempSync } from 'node:fs'; import { tmpdir } from 'node:os'; import { join } from 'node:path';
export function profile() {
  const dir = mkdtempSync(join(tmpdir(), 'cdp-'));
  process.on('exit', () => spawn('sh', ['-c', 'sleep 2; rm -rf -- "$0"', dir], { detached: true, stdio: 'ignore' }).unref());
  return dir;
}
