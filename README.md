# dsh-cua-linux

Experimental GNOME Wayland port of [Cwhirly/dsh-cua-linux](https://github.com/Cwhirly/dsh-cua-linux), using the shared DSH provider registry, installCua, TypeScript runtime, and native JSONL helper protocol. See LICENSE for the upstream MIT notice. No publication or account migration is required.

## Install in DSH Web

Tested with the npm distribution of DeepSeek Harness 0.3.0-rc.2 on Arch Linux. Check the system dependencies below first. In DSH Web’s plugin manager, install from GitHub using `https://github.com/yuukibarns/dsh-cua-linux.git`. Alternatively, use the DSH CLI.

```sh
dsh plugin --profile web add 'git+https://github.com/yuukibarns/dsh-cua-linux.git'
dsh web
```

This enables the Computer Use UI and replaces the platform provider group in the Web profile. Avoid loading another computer-use provider at the same time. Raw input starts blocked. Restart DSH Web if already running. In a new chat, ask Computer Use to inspect the controls of a test app. Approve only the intended app. Accessible text and screenshots may reach your configured model.

To uninstall, run `dsh plugin --profile web remove @yuukibarns/dsh-cua-linux` and restart Web. No manual edits to your profile patch are needed.

## System dependencies and optional source tests

Requires dsh 0.3.0-rc.2 on PATH (npm layout), Node 24, Python, python-gobject, at-spi2-core, GTK4 and a GNOME Wayland session. For the GNOME portal path, install libportal, xdg-desktop-portal-gnome, gst-plugin-pipewire and gst-plugins-base-libs with GObject introspection data. On Arch, install `xorg-xprop` and `xdotool` for XWayland discovery, plus `imagemagick` for optional direct X11 capture. To run the development checks from a source checkout, use

```sh
python doctor.py
python -B test_guards.py
python test.py
./run web --host 127.0.0.1 --port 0
```

The first two commands check dependencies and run offline regression tests. The third command starts a disposable GTK4 app and runs DSH's cua-mcp profile, scoped to the test PID. The local test grants app consent inside that temporary session only. It discovers Cobalt from the accessibility tree, calls invoke, and checks for Selected Cobalt. No API key is used. The last command starts a separate local DSH Web instance. Sign in or configure its provider separately. Its state lives in ~/.local/state/dsh-cua-linux by default. Stop with Ctrl+C. The original DSH profile is untouched.

For an MCP client with consent elicitation use ./run cua-mcp. The web and MCP launchers apply separate transient patches. To scope discovery to one running accessible app, set CUA_ONLY_PID to its numeric PID before launch. This filter is not a security sandbox. Other DSH tools and the signed-in user retain their usual privileges.

## Live test with your DSH login

Run `python test.py --dsh` to use an existing signed-in DSH account. This makes a model request that can consume your account quota. The disposable CUA process reads the GTK fixture. A separate read-only DSH headless process runs in a temporary working directory and uses your normal DSH home, including normal session logging and context. The per-command account.yml patch enables the built-in credential, authorization and account services and selects deepseek-flash. The harness accepts only the expected button ID, invokes it via DSH and checks the result. The model returned e4 for Cobalt in the local test. This tests model selection, not autonomous tool calling or a direct API key.

## Optional direct API test

Run `python test.py --live` in an interactive terminal. Enter a temporary API key at the hidden prompt. This makes one billable Chat Completions request to api.deepseek.com with the fixture button labels and IDs, a Cobalt selection request and DSH's cua_run_code tool schema. It prints returned content, tool calls and usage. This is a controlled probe using the DSH runtime, not a capture of the DSH Web system prompt or its Messages transport. Only the expected element ID is accepted. Model-generated JavaScript is never evaluated. No desktop screenshots or API key files are created. The test runs without relying on your normal DSH login.

## Scope

The GNOME backend enumerates accessible windows through AT-SPI and supports element actions and editable controls. In a new conversation, ask DSH to use Computer Use to list running accessible apps, then inspect a chosen app. Approve only the app you intend to share. Accessibility data may include private text. Apps that do not expose AT-SPI may be absent. GTK_A11Y=atspi can opt a GTK4 app into accessibility on launch.

A coordinate click uses AT-SPI hit testing by default and requires a unique supported control. Element IDs are local to the latest snapshot. Read the tree again after a UI change. Launch of registered desktop apps, scrolling, focus and plain-text insertion depend on app support.

## XWayland discovery

With `DISPLAY`, `xprop` and `xdotool`, the provider also lists managed X11/XWayland windows with a PID and WM_CLASS, including fullscreen games with no accessibility tree. Try `cua.findApps("Silksong")`, select the exact returned ID and use `getWindows()`. For these windows the ID changes on relaunch. Prefer one-time approval because X11 clients can supply their own metadata. The reported PID can be local to a container. No Steam process lookup is needed.

Discovery alone captures no pixels. Screenshots still require a window grant by default. A window without accessible controls needs visual interaction and explicit system input permission. Some games may ignore synthesized events. PID-restricted test sessions skip the extra X11 scan.

## Capture tests

Wayland screenshots use lossless PNG compression level 1 to reduce encoding latency. This can increase attachment sizes.

- Run `python test.py --portal` and choose **DSH local test** with the three buttons in GNOME's window picker. Two screenshot requests reuse the PipeWire session. The helper reads the latest available sample and crops to the visible rectangle. No video is sent continuously to a model. GNOME must supply a single window. Size checks reject obvious mismatches but cannot authenticate a same-sized window. Stop sharing from GNOME or exit the session when done.
- Run `python test.py --x11` to verify two screenshots of an XWayland fixture. For real X11 apps only, set `CUA_X11_CAPTURE=1` when launching the wrapper. This bypasses the Wayland picker and requires a unique visible X11 PID and title match.
- Raw pointer and keyboard input is experimental. Both profiles block it by default. The Web path requires enabling system input, an explicit `useSystemInput` request, DSH approval and a RemoteDesktop portal grant. This grant can affect the whole session. The helper checks focus but cannot guarantee isolation. Leave it blocked for normal testing.

DSH 0.3.0-rc.2's permission UI accepts only macOS and Windows status records. The inherited adapter uses a macOS-shaped status for compatibility. Capabilities identify Linux. Ignore macOS settings instructions on GNOME.

## Implementation and verification

The [official macOS](https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/computer-use/cua-macos) and [Windows](https://github.com/deepseek-ai/deepseek-harness/tree/master/packages/computer-use/cua-windows) providers are the integration references. The wrapper uses installed DSH modules. See `index.mjs` for registration, `lib/channel.mjs` for transport and `helper/cua_linux/` for Linux operations. DSH internals may change across versions.

Version 0.1.3 implements the same 25 method names as the Windows and macOS provider manifests checked against DSH 0.3.0-rc.2. Linux has different permission and input behavior. The following checks describe the tested scope on GNOME 51.

| Path | Evidence and limits |
| --- | --- |
| DSH cua-mcp with a GTK fixture | Passed on Wayland and XWayland for tree inspection, invocation, element and relative clicks, field replacement, caret placement, focused typing and plain-text paste. The entry starts focused. Some apps reject AT-SPI focus changes. |
| Screenshot coordinates | XWayland returned two captures and the pixel click changed the expected button. GNOME Remote Desktop returned a validated PipeWire window capture. A separate ScreenCast test had a window mismatch. |
| Direct GNOME Remote Desktop input | The GTK fixture confirmed pointer location, click and focus, and the letter a on a 2× window. This exercises the native helper independently of DSH Web. |
| Held inputs | Automated tests with a simulated portal cover paired key and mouse events, target matching, preserving existing presses and cleanup. Live multi-step gestures remain unverified. |
| Remaining gaps | Native Wayland discovery still requires an AT-SPI window. There is no general background input route, HTML paste or incremental UI diff. Application launch, scrolling, live dragging and autonomous DSH Web operation need broader testing. |

With explicit system input approval, use `win.mouseMove(point, {useSystemInput:true})` before `win.toggleMouse("left","down",{useSystemInput:true})`. Pair every down with an up on the same window. Use the same pattern with `win.sendKeyEvent("shift","down",{useSystemInput:true})`. Use a JavaScript `finally` block to release inputs. A successful program can leave inputs held across calls. The helper supports DSH cleanup, including failure and cancellation, and releases inputs when input is disabled. Prefer complete clicks and keystrokes where possible.

## Live GNOME input test

Run `python -B test_wayland.py --live-input` in this folder. This calls the same Python input handlers as the Linux DSH provider. No model, DSH login or persistent settings changes are involved. The Remote Desktop grant can control other windows in your session. Close sensitive apps first.

1. Pick the blue **DSH Wayland input test** window. Cancel if only a monitor is available.
2. Enable **Allow Remote Interaction** and click **Share**. Leave persistent access off.
3. Leave the test window focused and keep your hands off the mouse and keyboard for five seconds.
4. Look for `PASS Wayland pointer, click and keyboard` in the terminal. The fixture reports pointer coordinates, a button press, field focus and the field changing to a single lowercase a. The test closes on success or failure. To abort, stop sharing in GNOME.

A device mask of 0 means screen sharing was allowed without input. A missing hover means the test stopped before the click. The driver checks the window dimensions and the fixture checks the blue background before moving the pointer.
