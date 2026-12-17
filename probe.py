"""Send only the GTK fixture tree and DSH's tool definition to DeepSeek."""

import http.client
import json
import re


def choose(tree, tools, key):
    tool = next(t for t in tools if t["name"] == "cua_run_code")
    spec = dict(
        name=tool["name"],
        description=tool["description"],
        parameters=tool["inputSchema"],
    )
    prompt = (
        "The DSH CUA REPL has an authorized app object named demo. "
        "Select Cobalt in this test window using a single demo.invoke call "
        "with its current element ID. Here is demo.getAccessibilityTree():\n" + tree
    )
    payload = dict(
        model="deepseek-flash",
        thinking={"type": "disabled"},
        messages=[{"role": "user", "content": prompt}],
        tools=[{"type": "function", "function": spec}],
        max_tokens=400,
    )
    conn = http.client.HTTPSConnection("api.deepseek.com", timeout=25)
    try:
        conn.request(
            "POST",
            "/chat/completions",
            json.dumps(payload),
            {"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"DeepSeek HTTP {response.status}")
        data = json.load(response)
    finally:
        conn.close()
    msg = data["choices"][0]["message"]
    calls = msg.get("tool_calls") or []
    print(
        json.dumps(
            dict(
                model=data["model"],
                content=msg.get("content"),
                tool_calls=calls,
                usage=data.get("usage"),
            ),
            indent=2,
        )
    )
    if len(calls) != 1 or calls[0]["function"]["name"] != "cua_run_code":
        raise ValueError("Expected one DSH tool call")
    # The response is untrusted. Extract an ID only. Never execute returned code.
    code = json.loads(calls[0]["function"]["arguments"])["code"]
    ids = re.findall(r"""demo\.invoke\(\s*['"](e\d+)['"]\s*\)""", code)
    if len(ids) != 1:
        raise ValueError("No unambiguous button choice")
    return ids[0]
