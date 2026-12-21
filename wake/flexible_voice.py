"""Use local AI only for unfamiliar wording. No generated shell commands."""
import json
import re
import httpx
from study_answers import MODEL

ACTIONS = {
    "workspace": "open my workspace", "focus": "start a focus timer",
    "meditate": "start meditation", "progress": "show my study progress",
    "rain": "play rain sounds", "task": "add a task", "music": "play",
    "unknown": "",
}
SCHEMA = {"type":"object", "properties":{
    "action":{"type":"string","enum":list(ACTIONS)},
    "argument":{"type":"string"}},
    "required":["action","argument"], "additionalProperties":False}
PROMPT = """Map a spoken request to one supported action. If uncertain, negated, unrelated,
asking a factual question, or asking for multiple actions, choose unknown.
workspace opens the study dashboard. progress reports study statistics. rain plays rain sounds.
focus starts a work timer. meditate starts a meditation. Copy the exact duration if stated.
task creates a new to-do. Copy the task title only. music plays a song or artist on Spotify.
Copy just the requested song and/or artist, keeping 'by' if spoken. Do not invent details.
For other actions or missing details use an empty argument."""


def interpret(text):
    if len(text)>250 or re.search(r"\b(?:not|don't|never|cancel|delete|remove|close|quit|stop)\b",text,re.I):
        return
    duration = re.fullmatch(r"(?:give me|let me have|i need|i want) (.+?) (?:of |to |for )(?:deep work|focus|focused work|study|studying|study time)[.!? ]*", text, re.I)
    if duration:
        from student_plan import focus_minutes
        try:
            return f"start a focus timer for {focus_minutes(duration[1])} minutes"
        except ValueError:
            pass
    payload=dict(model=MODEL,format=SCHEMA,stream=False,think=False,keep_alive='30m',
        options=dict(temperature=0,num_predict=80,num_ctx=4096),
        messages=[dict(role="system",content=PROMPT),dict(role="user",content=text)])
    for port in (11434,11436):
        try:
            response=httpx.post(f"http://127.0.0.1:{port}/api/chat",json=payload,
                                timeout=httpx.Timeout(18,connect=.8),trust_env=False)
            response.raise_for_status()
            obj=json.loads(response.json()["message"]["content"])
            action=obj["action"]
            arg=obj["argument"].strip(" .,!?")
            phrase=ACTIONS[action]
            if not phrase:
                return
            if arg and (arg.casefold() not in text.casefold() or len(arg)>125):
                return
            if action in ("task","music"):
                if not arg and action=="music":
                    return
                return (phrase+" "+arg).strip()
            if action in ("focus","meditate") and arg:
                from student_plan import focus_minutes
                try:
                    focus_minutes(arg)
                except ValueError:
                    return
                return phrase+" for "+arg
            return phrase
        except (httpx.ConnectError,httpx.ConnectTimeout,httpx.HTTPStatusError):
            continue
        except (httpx.HTTPError,KeyError,TypeError,ValueError,AttributeError):
            return
