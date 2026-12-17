import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time

root = pathlib.Path(__file__).resolve().parent


def test(key=None):
    with tempfile.TemporaryDirectory() as home:
        env = {
            k: v
            for k, v in os.environ.items()
            if not any(
                word in k.upper() for word in ["TOKEN", "SECRET", "KEY", "PASSWORD"]
            )
        }
        app = subprocess.Popen(
            [sys.executable, root / "fixture.py"],
            env=dict(
                env,
                GDK_BACKEND="x11" if "--x11" in sys.argv else "wayland",
                GTK_A11Y="atspi",
            ),
        )
        try:
            p = subprocess.Popen(
                [root / "run", "cua-mcp"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
                env=dict(
                    env,
                    LAB_HOME=home,
                    CUA_X11_CAPTURE="1" if "--x11" in sys.argv else "0",
                    CUA_ONLY_PID=str(app.pid),
                    DSH_CUA_CONSENT="allow",
                ),
            )
            try:

                def req(method, params, ident=None):
                    obj = dict(jsonrpc="2.0", method=method, params=params)
                    if ident:
                        obj["id"] = ident
                    print(json.dumps(obj), file=p.stdin, flush=True)
                    if not ident:
                        return
                    for line in p.stdout:
                        data = json.loads(line)
                        if data.get("id") == ident:
                            if "error" in data:
                                raise RuntimeError(data["error"])
                            return data["result"]
                    raise RuntimeError("DSH stopped")

                req(
                    "initialize",
                    dict(
                        protocolVersion="2025-11-25",
                        clientInfo=dict(name="test", version="1"),
                        capabilities={},
                    ),
                    1,
                )
                req("notifications/initialized", {})
                tools = req("tools/list", {}, 2)["tools"]
                print([t["name"] for t in tools], flush=True)

                def code(program):
                    result = req(
                        "tools/call",
                        dict(
                            name="cua_run_code",
                            arguments={
                                "code": program,
                                "description": "Testing a GTK button",
                            },
                        ),
                        3,
                    )
                    text = "\n".join(x.get("text", "") for x in result["content"])
                    print(text[:900], flush=True)
                    if result.get("isError"):
                        raise RuntimeError("CUA failed")
                    return text

                time.sleep(0.6)
                code("inspect(await cua.listApps())")
                assert app.poll() is None
                tree = code(
                    f'const demo = await cua.getApp("{app.pid}"); inspect(await demo.getAccessibilityTree())'
                )
                eid = re.search(r"\[(e\d+)\][^\n]*?Cobalt", tree).group(1)
                # Only fixture labels go to a model. Never send text typed
                # into the temporary entry, even if it received focus.
                if key or "--dsh" in sys.argv:
                    buttons = re.findall(
                        r'AXButton \[(e\d+)\][^\n]*?"(Amber|Cobalt|Mint)"', tree
                    )
                    if (
                        len(buttons) != 3
                        or "DSH local test" not in tree
                        or "dsh-gnome-test" not in tree
                    ):
                        raise ValueError("Unexpected fixture")
                    tree = (
                        'AXApplication "dsh-gnome-test"\n  AXWindow "DSH local test"\n'
                        + "\n".join(
                            f'    AXButton [{bid}] "{label}"' for bid, label in buttons
                        )
                    )
                if "--dsh" in sys.argv:
                    if "DSH local test" not in tree or "dsh-gnome-test" not in tree:
                        raise ValueError("Not the isolated test app")
                    prompt = (
                        "Do not call tools. From this GTK test tree choose the Cobalt "
                        "button. Reply only with its element ID like e123, no brackets.\n"
                        + tree
                    )
                    with tempfile.TemporaryDirectory() as cwd:
                        choice = subprocess.run(
                            [
                                "dsh",
                                "headless",
                                "--patch",
                                str(root / "account.yml"),
                                "--permission-mode",
                                "read-only",
                                "--approval-policy",
                                "never",
                                "-",
                            ],
                            cwd=cwd,
                            input=prompt,
                            text=True,
                            stdout=subprocess.PIPE,
                            timeout=65,
                            check=True,
                        ).stdout.strip()
                    if choice != eid:
                        raise ValueError(
                            "Headless response did not match the button ID"
                        )
                    print("DSH model selected", choice, flush=True)
                    eid = choice
                if key:
                    from probe import choose

                    if "DSH local test" not in tree or "dsh-gnome-test" not in tree:
                        raise ValueError("Not the isolated test app")
                    if choose(tree, tools, key) != eid:
                        raise ValueError("Incorrect selection")
                code(f'inspect(await demo.invoke("{eid}"))')
                time.sleep(0.45)
                assert "Selected Cobalt" in code(
                    "inspect(await demo.getAccessibilityTree())"
                )
                data = code(
                    "const wins=await demo.getWindows(); const win=await demo.getWindow(wins[0].windowId); inspect(await win.getAccessibilityTree({details:true}))"
                )
                mint = re.search(r"AXButton \[(e\d+)\][^\n]*Mint", data).group(1)
                code(f'inspect(await win.click("{mint}"))')
                time.sleep(0.35)
                data = code("inspect(await win.getAccessibilityTree())")
                assert "Selected Mint" in data
                entry = re.search(r"AXText(?:Field|Area) \[(e\d+)\]", data).group(1)
                code(f'inspect(await win.setValue("{entry}", "DSH verified"))')
                time.sleep(0.25)
                assert "DSH verified" in code(
                    "inspect(await win.getAccessibilityTree())"
                )
                data = code("inspect(await win.getAccessibilityTree())")
                if not re.search(r"AXText(?:Field|Area).*?focused", data):
                    print(
                        "Focus the DSH local test field for the text insertion test.",
                        flush=True,
                    )
                    for _ in range(12):
                        time.sleep(0.4)
                        data = code("inspect(await win.getAccessibilityTree())")
                        if re.search(r"AXText(?:Field|Area).*?focused", data):
                            break
                entry = re.search(r"AXText(?:Field|Area) \[(e\d+)\]", data).group(1)
                code(f'inspect(await win.click("{entry}"))')
                code(
                    f'inspect(await win.selectText("{entry}", "verified", {{selectionType:"cursor_after"}}))'
                )
                code('inspect(await win.typeText(" OK"))')
                code('inspect(await win.paste(" 123"))')
                time.sleep(0.25)
                tree = code("inspect(await win.getAccessibilityTree({details:true}))")
                assert "DSH verified OK 123" in tree
                assert "PRIMITIVES" in code(
                    'if(typeof win.sendKeyEvent==="function" && typeof win.toggleMouse==="function") console.log("PRIMITIVES")'
                )

                def bounds(role):
                    return list(
                        map(
                            int,
                            re.search(
                                role + r".*?bounds=\[(\d+),(\d+),(\d+),(\d+)\]", tree
                            ).groups(),
                        )
                    )

                _, _, width, height = bounds("AXWindow")
                x, y, w, h = bounds('AXButton .*?"Amber"')
                xy = [
                    round((x + w / 2) * 1000 / width),
                    round((y + h / 2) * 1000 / height),
                ]
                code(f"inspect(await win.click({xy},{{relative:true}}))")
                time.sleep(0.25)
                assert "Selected Amber" in code(
                    "inspect(await win.getAccessibilityTree())"
                )
                if "--x11" in sys.argv or "--portal" in sys.argv:
                    assert "SIZE" in code(
                        'const shot=await win.getScreenshot(); console.log("SIZE", shot.width,shot.height)'
                    )
                    assert "NEXT" in code(
                        'const second=await win.getScreenshot(); console.log("NEXT", second.width,second.height)'
                    )
                    tree = code(
                        "inspect(await win.getAccessibilityTree({details:true}))"
                    )
                    _, _, width, height = bounds("AXWindow")
                    x, y, w, h = bounds('AXButton .*?"Selected Amber"')
                    code(
                        f"inspect(await win.click([Math.floor(shot.width*{(x + w / 2) / width}),Math.floor(shot.height*{(y + h / 2) / height})]))"
                    )
                    time.sleep(0.25)
                    assert "Selected Selected Amber" in code(
                        "inspect(await win.getAccessibilityTree())"
                    )
                print("PASS")
            finally:
                p.stdin.close()
                p.wait(timeout=8)
        finally:
            app.terminate()
            app.wait()


if __name__ == "__main__":
    if "--live" in sys.argv:
        import getpass

        if not sys.stdin.isatty():
            raise RuntimeError("Use an interactive terminal")
        key = getpass.getpass("Temporary DeepSeek key (hidden): ").strip()
        if not key:
            sys.exit("Cancelled")
        test(key)
    else:
        test()
