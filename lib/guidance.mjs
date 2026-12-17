export function linuxGuidance(common, placeholder, systemInput) {
  const control = systemInput
    ? 'For raw mouseMove, drag, click or pressKey explicitly request useSystemInput and keep the selected window in front. Only window streams are accepted. If denied or unsupported, switch to element actions.'
    : 'Global mouse and keyboard injection is blocked. Prefer element invoke and setValue.'
  return common.replace(placeholder, `GNOME Linux via AT-SPI. Use getAccessibilityTree before invoking an element ID. Bounded left clicks hit-test accessible controls. Use window.typeText in a focused editable or setValue on the field. Plain text only. Screenshots require the user to select the target window in the GNOME portal. Never choose a monitor. ${control}`)
}
