# How Jarvis works

## System architecture

The Windows listener serves My Workspace over loopback. Wake-word detection, speech recognition, spoken replies, and Ollama inference run on the PC. Inbox checks connect to Gmail over IMAP.

```mermaid
flowchart TB
    subgraph PC["Windows PC"]
        direction TB
        Speech["Microphone and speech models"] <-->|Commands and replies| Jarvis["Jarvis listener"]
        Workspace["My Workspace in the browser"] <-->|Local dashboard API| Jarvis
        Desktop["Floating icon, Screen Tutor and focus alarm"] <--> Jarvis
        Windows["Windows audio levels and media state"] --> Playback["Automatic playlist pause"]
        Playback --> Playlist["Local playlist"]
        Jarvis <--> Playlist
        Jarvis <-->|Study questions and agent requests| Model["Ollama"]
        Jarvis <-->|Tasks, deadlines and study history| Records[("SQLite and local files")]
        Jarvis -->|Desktop commands| Apps["Windows apps and browser"]
    end
    Jarvis -->|Check unread email| Gmail["Gmail IMAP"]
```

The [listener](../wake/handsfree.py) connects voice and desktop actions. The [workspace service](../wake/student_plan.py) handles dashboard state and records.

## Voice commands

One wake phrase covers the command and follow-up questions. Jarvis asks for confirmation before sending an unmatched request to the general agent.

```mermaid
flowchart TD
    Wake["Say Hey Jarvis"] --> Listen["Recognize the command"]
    Listen --> Route{"What did Jarvis hear?"}
    Route -->|Known action| Details{"Any details missing?"}
    Details -->|Yes| Ask["Ask for the task name or timer duration"]
    Ask -->|Reply| Action["Run the action"]
    Details -->|No| Action
    Route -->|Study question| Study["Answer with the local study model"]
    Route -->|Unmatched request| Confirm{"Read the request back"}
    Confirm -->|Yes| Agent["Send it to the general agent"]
    Confirm -->|Restate| Route
    Confirm -->|Cancel| End["End the exchange"]
    Action --> Reply["Speak the result"]
    Study --> Reply
    Agent --> Reply
```

[Voice routing and follow-ups](../wake/handsfree.py)

## Screen Tutor and Problem Solver

```mermaid
flowchart LR
    Voice["Solve this"] --> Snapshot["Active window or selected area"]
    Snapshot --> OCR["Windows text positions"]
    Snapshot --> Steps["Local vision model and worked steps"]
    OCR --> Overlay["Temporary screen drawings and narration"]
    Steps --> Overlay
    Paste["Screenshot in Solver"] --> Steps
    Steps --> Browser["Steps in the current tab"]
    Browser --> Ask["Screenshot, steps and recent follow-ups"]
    Ask --> Reply["Local tutor reply"]
    Reply --> Browser
```

[Screen overlay](../wake/screen_tutor.py) · [Shared solution steps](../wake/tutor_steps.py) · [Workspace follow-ups](../wake/workspace_solver.py)

## Automatic playlist pause

The [Windows monitor](../wake/external_audio.py) checks for audible sessions outside Jarvis. The [player](../wake/rain_player.py) tracks the user's play request separately from whether sound can play now. This lets **Stay paused** and **Stop** cancel a pending resume, even while another app is still playing.

## Focus timer and alarm

A timer that reaches zero logs the completed session and starts a repeating alarm. Say **“Stop”** while it rings, or click **Stop alarm** on the desktop or in My Workspace.

```mermaid
flowchart TD
    Start["Start a focus timer"] --> Running["Count down"]
    Running -->|End early| Early["Stop the countdown"]
    Running -->|Reach zero| Complete["Log the session"]
    Complete --> Alarm["Ring and show Stop alarm"]
    Alarm -->|Say Stop| Dismiss["Dismiss the alarm"]
    Alarm -->|Click Stop alarm| Dismiss
```

[Focus session storage](../wake/student_plan.py) · [Alarm playback and dismissal](../wake/focus_alarm.py)
