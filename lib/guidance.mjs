export function linuxGuidance(common, placeholder, systemInput) {
  const control = systemInput
    ? 'For raw mouseMove, drag, click, toggleMouse, sendKeyEvent or pressKey explicitly request useSystemInput and keep the selected window in front. Move the pointer into the target window before toggleMouse down. Pair each down with up on the same window. Only window streams are accepted. If denied or unsupported, switch to element actions.'
    : 'Global mouse and keyboard injection is blocked. Prefer element invoke and setValue.'
  return common.replace(placeholder, `GNOME Linux via AT-SPI. Use getAccessibilityTree before invoking an element ID. An x11: app ID denotes a window without a known accessibility tree. Use its exact app ID, a window screenshot and explicitly approved system input. Bounded left clicks hit-test accessible controls. Use window.typeText in a focused editable or setValue on the field. Plain text only. Screenshots require the user to select the target window in the GNOME portal. Never choose a monitor. ${control}`)
}
