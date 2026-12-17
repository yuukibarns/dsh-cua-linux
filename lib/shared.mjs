import { createRequire } from 'node:module'
import { realpathSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

/**
 * Load the running DSH installation's shared CUA package through require(esm).
 *
 * A profile resolves `@deepseek-ai/dsh` but usually not the optional
 * `@deepseek-ai/dsh-cua`. Anchoring at the installed DSH package finds the
 * same copy that the built-in Computer Use row uses. A plain local plugin
 * checkout may not have `@deepseek-ai/dsh` in its parents, so the direct
 * anchor is the fallback.
 */
function sharedRequire() {
  const here = createRequire(import.meta.url)
  const anchors = []
  if (process.env.DSH_INSTALL_DIR) anchors.push(join(process.env.DSH_INSTALL_DIR, 'package.json'))
  if (process.env.DSH_PROFILE_DIR) anchors.push(join(process.env.DSH_PROFILE_DIR, 'package.json'))
  anchors.push(fileURLToPath(import.meta.url))
  if (process.argv[1]) {
    anchors.push(process.argv[1])
    try {
      anchors.push(realpathSync(process.argv[1]))
    } catch {
      // The entry may be virtual or already gone; keep the raw path.
    }
  }

  for (const anchor of anchors) {
    try {
      const manifest = createRequire(anchor).resolve('@deepseek-ai/dsh/package.json')
      return createRequire(manifest)
    } catch {
      // Try the next anchor, then the plugin's own dependency tree.
    }
  }
  return here
}

const dshRequire = sharedRequire()

export function fromDsh(specifier) {
  return dshRequire(specifier)
}

export const Schema = fromDsh("@deepseek-ai/schemastery")
export const { installCua } = await import(dshRequire.resolve('@deepseek-ai/dsh-cua'))
export const { CuaConfigFields } = await import(dshRequire.resolve('@deepseek-ai/dsh-cua/config'))
export const { COMMON_GUIDANCE, PLATFORM_INPUT_NOTES } = await import(dshRequire.resolve('@deepseek-ai/dsh-cua/guidance'))
