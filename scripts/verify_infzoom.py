#!/usr/bin/env python3
"""Infinite-zoom regression test (keep forever).

History: zoom distances were technically unlimited (minDistance=0,
maxDistance=Infinity), but the camera far plane was sized from target
distance only. After anchored zoom-outs drifted the target far from
the world origin, the Solar System fell beyond the far plane and
clipped out of existence — a limit in the experience, not the code.

This test: boots the app, fires a 16-notch zoom-out burst at a screen
corner (the adversarial case: anchor far from target), waits for the
inertial zoom to settle, and asserts the Sun's label still projects
inside the viewport (i.e. the system is still rendered, not clipped).
Screenshot saved to /tmp/opencode/infzoom-out.png for eyeballing.

Prerequisites:
  - sta-server running (default http://127.0.0.1:8080/, override STA_URL)
  - chromedriver on :9515 (override CHROMEDRIVER_PORT)
  - a Chromium binary (default /opt/helium-browser-bin/chrome,
    override CHROME_BINARY)
Exit code 0 = pass, 1 = fail.
"""
import base64
import json
import re
import os
import sys
import time
import urllib.request

BASE = f"http://127.0.0.1:{os.environ.get('CHROMEDRIVER_PORT', '9515')}"
STA_URL = os.environ.get("STA_URL", "http://127.0.0.1:8080/")
CHROME = os.environ.get("CHROME_BINARY", "/opt/helium-browser-bin/chrome")


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                  headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.load(resp)


def ex(sid, script):
    return call("POST", f"/session/{sid}/execute/sync",
                {"script": script, "args": []})["value"]


def exa(sid, script):
    return call("POST", f"/session/{sid}/execute/async",
                {"script": script, "args": []})["value"]


def main():
    caps = {"capabilities": {"alwaysMatch": {"browserName": "chrome",
            "goog:chromeOptions": {"binary": CHROME, "args": [
                "--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
                "--enable-unsafe-swiftshader", "--window-size=1600,900",
                "--mute-audio"]}}}}
    sid = call("POST", "/session", caps)["value"]["sessionId"]
    ok = False
    try:
        call("POST", f"/session/{sid}/url", {"url": STA_URL})
        deadline = time.time() + 60
        while time.time() < deadline:
            if ex(sid, "return document.querySelectorAll('.body-label').length") >= 26:
                break
            time.sleep(1)
        time.sleep(2)

        exa(sid, """const done=arguments[arguments.length-1];
          const c=document.querySelector('#scene-container canvas'); let i=0;
          const iv=setInterval(()=>{ c.dispatchEvent(new WheelEvent('wheel',
            {deltaY:100,deltaMode:0,bubbles:true,cancelable:true,clientX:200,clientY:200}));
            if(++i>=16){clearInterval(iv); done(1);} },40);""")
        time.sleep(2.5)

        transform = ex(sid, "return document.querySelector('.body-label.selected')?.style.transform || 'none'")
        shot = call("GET", f"/session/{sid}/screenshot")["value"]
        os.makedirs("/tmp/opencode", exist_ok=True)
        open("/tmp/opencode/infzoom-out.png", "wb").write(base64.b64decode(shot))

        # Sun label must project inside the viewport (system not clipped away).
        nums = [float(x) for x in re.findall(r"-?\d+\.?\d*", transform)][:2]
        inside = len(nums) >= 2 and 0 <= nums[0] <= 1600 and 0 <= nums[1] <= 900
        print(f"sun label transform: {transform}")
        print(f"screenshot: /tmp/opencode/infzoom-out.png  inside-viewport: {inside}")
        ok = inside
    finally:
        try:
            call("DELETE", f"/session/{sid}")
        except Exception:
            pass
    print("PASS" if ok else "FAIL: system clipped / Sun label off-screen after corner zoom-out burst")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
