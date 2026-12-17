import { isAbsolute, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createChannel } from './lib/channel.mjs'
import { linuxGuidance } from './lib/guidance.mjs'
import {
  COMMON_GUIDANCE,
  CuaConfigFields,
  PLATFORM_INPUT_NOTES,
  Schema,
  installCua,
} from './lib/shared.mjs'

import CAPABILITIES from './capabilities.json' with { type: 'json' }

export const name = 'cua-linux'

export const inject = ['computerUse', 'tools', 'systemPrompt', 'subprocess', 'agents']

export const Config = Schema.object({
  ...CuaConfigFields,
  pythonPath: Schema.string().min(1).default('/usr/bin/python3'),
})

export async function apply(ctx, config) {
  const helperPath = resolve(
    config.helperPath ?? fileURLToPath(new URL('./helper/cua_helper.py', import.meta.url)),
  )
  if (!isAbsolute(helperPath)) throw new Error('Linux CUA helperPath must be absolute')

  const helperOptions = {
    pythonPath: config.pythonPath,
  }
  const preference = ctx.get('cuaInputPreference')
  const inputBlocked = () => config.blockSystemInput ?? preference?.blocked.get() ?? true
  const channels = new Set()

  installCua(ctx, config, {
    helperPath,
    createChannel: (owner, native) => {
      const channel = createChannel(owner, native, {
        ...helperOptions,
        inputBlocked: inputBlocked(),
      })
      channels.add(channel)
      const forget = () => channels.delete(channel)
      channel.done.then(forget, forget)
      return channel
    },
    getGuidance: (_kind, systemInput) =>
      linuxGuidance(COMMON_GUIDANCE, PLATFORM_INPUT_NOTES, systemInput),
    capabilities: CAPABILITIES,
    acceptsPidSelector: true,
    heldInputState: false,
    permissionParameters: (_method, permission) => ({ permission }),
  })

  if (preference && config.blockSystemInput === undefined) {
    ctx.effect(
      () =>
        preference.onChange(() => {
          const blocked = inputBlocked()
          for (const channel of channels) channel.control({ type: 'inputBlocked', blocked })
        }),
      'cua-linux.input-preference',
    )
  }
}
