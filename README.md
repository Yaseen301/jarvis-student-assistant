# Jarvis Student Assistant

Jarvis is a voice-first Windows study assistant built on OpenJarvis. Use **My Workspace** to capture ideas, organize tasks, track study time and college applications, and check your Gmail inbox.

## Install on Windows

**[Download JarvisSetup.exe for Windows](https://github.com/Yaseen301/jarvis-student-assistant/releases/latest/download/JarvisSetup.exe)** · [Beginner's guide and troubleshooting](INSTALL.md) · [Releases and checksums](https://github.com/Yaseen301/jarvis-student-assistant/releases)

1. Double-click **JarvisSetup.exe** on Windows 10 or 11 (Intel or AMD x64).
2. Enter your nickname and click **Install & start**. Leave the window open while Jarvis downloads its tools and models. Approve any expected Windows installation prompts.
3. Say **“Hey Jarvis, open my workspace”** or click **Open My Workspace**.

No terminal required. Allow several GB of free space and an internet connection. The installer is unsigned, so Windows may show an unknown publisher warning. Jarvis uses your microphone and can run desktop commands. Gmail is optional.

[Installer source](installer/Setup.cs) · [Download the ZIP instead](https://github.com/Yaseen301/jarvis-student-assistant/archive/refs/heads/main.zip)

**Do I need Ollama or Claude Code?** Claude Code is never required. Leave **Include AI study answers** checked and setup installs Ollama if needed and downloads the local Qwen model (`qwen3.5:2b`) for study answers, tutoring and flexible requests. Uncheck it for a smaller install. Wake words, tasks, timers and Spotify controls work without Ollama.

### Update Jarvis

From version 1.3 onward, right-click **Jarvis** by the Windows clock, choose **Check for updates** and approve the restart. Save open work first. Older versions need the [latest installer](https://github.com/Yaseen301/jarvis-student-assistant/releases/latest/download/JarvisSetup.exe) once. [How updates work](INSTALL.md#updates)

### Prefer one line?

Open **Windows PowerShell** and paste this line for a fresh install. It downloads a pinned copy to `JarvisStudent` in your home folder and starts the same setup. Choose the ZIP above to install on a different drive.

```powershell
& { $d=(New-Item -ItemType Directory "$HOME\JarvisStudent" -ErrorAction Stop).FullName; curl.exe -fL https://github.com/Yaseen301/jarvis-student-assistant/archive/refs/tags/v1.3.0.zip -o "$d\setup.zip"; if (!$LASTEXITCODE) { tar.exe -xf "$d\setup.zip" -C $d --strip-components 1; if (!$LASTEXITCODE) { & "$d\Install.cmd" } } }
```

## What you can do

- **Get help with a problem.** Say “Hey Jarvis, solve this” to see and hear a worked example over your active window. Or paste a screenshot in **Solver** and ask follow-up questions.
- **Hear a lecture over your study music.** When another app plays sound, Jarvis pauses your playlist and resumes it when the other audio stops.
- **Capture and organize work.** Add, edit, remove, and complete tasks by voice or in My Workspace. Say “Take a note” to save an idea. Jarvis asks for missing task details and listens for your reply.
- **Plan and check in with the notebook.** Write a journal entry and let Jarvis turn plans into tasks or update them from an end-of-day check-in.
- **Stay focused.** Start or stop a focus timer, log study time, and browse past weeks and their sessions. The study calendar shows each day you studied, your current streak, and your longest streak. When a timer reaches zero, click **Stop alarm** or say **“Stop”**. The desktop alarm works with My Workspace closed.
- **Make time to meditate.** Start a quiet countdown with changing breathing prompts and build a daily meditation streak.
- **Track prayers if you choose.** Enable advance reminders, the adhan, and a private log for the five daily prayers.
- **Track college applications.** Save each school’s portal, application stage, and early and regular rounds. Ask how many days, hours, and minutes are left or tell Jarvis to open the portal.
- **Check Gmail.** Connect your own Google email account to check the unread count or open your inbox.
- **Work hands-free.** Open My Workspace fullscreen, return from the floating icon, ask about the active window, open and close apps, or combine commands. Jarvis can [play songs and artists on Spotify](#spotify-by-voice), play local rain audio or a background video, and clear other windows and browser tabs for focus.

## Screenshots

### Floating Jarvis

Minimize or close My Workspace to see the floating **J**. Hover and select **Tasks** for the daily list, click the icon to type a command, or drag the icon to move it. Press **Enter** to run a command and **Esc** to close the panel.

| Hover for a quick preview | Click to start a timer |
| --- | --- |
| ![Free mode showing three sample tasks and a shortcut to My Workspace](docs/screenshots/float-hover.png) | ![A 25-minute focus command in the floating input](docs/screenshots/float-command.png) |

Right-click the icon or choose **•••** to open settings. **Island** docks at the top center. **Free** restores your last position. Dragging Island also returns it to Free mode. The focus countdown stays visible beside the icon.

| Island and settings | Command examples |
| --- | --- |
| ![Island with a live timer and controls for task previews, motion, sound and the microphone](docs/screenshots/float-island.png) | ![Choose a sample command to edit before running it](docs/screenshots/float-examples.png) |

Turn off **Task preview** to keep task titles out of the hover card. **Sound cues** plays a tone when a typed command returns. The microphone switch uses the same pause control as the tray menu. If you hide the icon, use **Show floating panel** in the Jarvis tray menu to restore it.

### Focus on a task

Hover over **J** and choose **Tasks**. Pick 25, 45 or 60 minutes, or type a whole number from 1 to 180. Choose **Focus** beside an open task. The timer stays visible when you close the panel.

| 1. Choose the task and minutes | 2. Watch the countdown | 3. Check off the task |
| --- | --- | --- |
| [![Daily tasks and a custom 37-minute duration](docs/screenshots/task-panel.png)](docs/screenshots/task-panel.png) | [![Review kinematics is active with an End focus button](docs/screenshots/task-running.png)](docs/screenshots/task-running.png) | [![The completed task stays crossed out today](docs/screenshots/task-complete.png)](docs/screenshots/task-complete.png) |

**End focus** saves elapsed time and leaves the task open. Checking the active task in the floating panel saves elapsed time and marks it complete. Check it again to reopen it. The previous session stays logged.

In My Workspace, choose **Focus** beside a task, edit **Minutes**, then choose **Start focus**. Or say **“Hey Jarvis, start a focus timer on review kinematics for 37 minutes.”** Use the name of an open task.

| Choose a task in My Workspace | See the weekly breakdown |
| --- | --- |
| [![Task selector and custom minutes before starting](docs/screenshots/task-setup.png)](docs/screenshots/task-setup.png) | [![Time by task combines two mechanics sessions into 47 minutes](docs/screenshots/focus-and-progress.png)](docs/screenshots/focus-and-progress.png) |

**Study progress → Time by task** combines finished sessions for the selected week. General study and manually logged time still count toward the overall total.

### My Workspace

Overview shows your next deadline, a running focus timer, tasks due today, and how many college applications are at each stage. The **Journal** shortcut lets you pick up an unfinished draft without showing its contents.

![Overview with an active countdown, sample tasks, application deadlines and study sessions](docs/screenshots/workspace-overview.png)

| Say “Hey Jarvis” | Track applications |
| --- | --- |
| [![Listening indicator with expanding rings and a waveform](docs/screenshots/voice-listening.png)](docs/screenshots/voice-listening.png) | [![Fictional schools with stage counts and early round deadlines](docs/screenshots/applications.png)](docs/screenshots/applications.png) |

Use **Applications** to search by school or program. Choose **Due within 30 days** to see upcoming deadlines for applications still in progress.

The waveform indicates when Jarvis is listening for a command. It does not measure microphone volume. The overview respects the reduced motion setting on your device.

### Focus and tasks

The **Daily list** shows open tasks and anything you completed today. Check a task to draw a line through its title and show when you finished it. Check it again to reopen it. At local midnight, completed items leave the daily list and Overview. You can still find them in **Completed** or **All**. Search by title or category within any view.

Choose **Previous week** or select a date in the calendar. The graph and recent sessions show the same Monday–Sunday week. Select a bar to see the time logged that day. The daily average includes all seven days.

![Daily list with Focus buttons and completed tasks](docs/screenshots/tasks.png)

### Screen Tutor

Say **“Hey Jarvis, solve this”** with a problem in front of you. Here Jarvis adds 9 to both sides of a sample equation, then shows the result on a number line.

| First step | Checking the answer |
| --- | --- |
| [![Screen Tutor pointing at the sample equation with a balance showing addition on each side](docs/screenshots/screen-tutor-balance.png)](docs/screenshots/screen-tutor-balance.png) | [![The final step shows x equals 7 and plots the answer on a number line](docs/screenshots/screen-tutor-answer.png)](docs/screenshots/screen-tutor-answer.png) |

### Problem Solver

Open **Solver**, paste a screenshot and choose **Solve step by step**. Click **Explain** or ask a question in your own words.

| Worked solution | Follow-up conversation |
| --- | --- |
| [![Sample equation in My Workspace with three steps and an Explain button for each](docs/screenshots/problem-solver.png)](docs/screenshots/problem-solver.png) | [![The student asks why the first step subtracts five](docs/screenshots/solver-follow-up.png)](docs/screenshots/solver-follow-up.png) |

Choose **One step at a time** to work through a solution with **Previous** and **Next step**. Choose **Show all steps** to see the whole solution again.

![Second step of a sample algebra solution](docs/screenshots/solver-step.png)

### Playlist

Search your library by title or type. The duration total follows the filtered list. Previous and next track controls move through the full playlist.

The same demo track pauses at 0:42 when a browser starts playing sound. Choose **Stay paused** to keep it quiet, or let playback resume automatically.

| While the browser plays audio | After the browser goes quiet |
| --- | --- |
| [![Playlist with Paused while other audio plays and Stay paused visible](docs/screenshots/playlist-paused.png)](docs/screenshots/playlist-paused.png) | [![Playlist playing again from the same position](docs/screenshots/playlist-resumed.png)](docs/screenshots/playlist-resumed.png) |

| Add media from My Workspace | Video behind the workspace |
| --- | --- |
| ![Playlist after adding an audio file and a video, with the Add media button visible](docs/screenshots/add-media-playlist.png) | ![Workspace cards and controls over a playing background video](docs/screenshots/background-video.png) |

### Gmail

Use **Check unread emails** for a count. The three shortcuts open Gmail searches for unread inbox messages, college mail, or attachments from the last 30 days. Your browser may ask you to sign in.

![Gmail shortcuts shown with a fictional account](docs/screenshots/gmail.png)

### Study calendar and routines

![Yearly study calendar with weekly sessions, streaks, and the reminder control](docs/screenshots/study-calendar-streaks.png)

**Meditate** previews when a session would end and shows your most recent session. The optional **Prayer** section counts down to the next prayer. Browse the log by date and choose **Today** to return to the current day.

| Meditation presets and streak | Distraction-free meditation timer |
| --- | --- |
| ![Meditation setup with duration presets and a sample daily streak](docs/screenshots/meditation-streak.png) | ![Full-screen countdown with a breathing prompt and Stop meditation button](docs/screenshots/meditation-timer.png) |

| Optional prayer schedule and log | Adhan and quick controls |
| --- | --- |
| ![Enabled prayer switch, sample prayer log, seven-day totals, and Qur’an verse](docs/screenshots/prayer-log.png) | ![Workspace prayer alert with a Stop adhan button](docs/screenshots/prayer-adhan-alert.png) |

### Journal

Open **Journal** under Tasks on Overview or use the floating notebook button. Save a note privately or ask Jarvis to update your tasks. In this example, the student finishes two of three assignments.

| Floating notebook on Overview | Plan an afternoon |
| --- | --- |
| ![Notebook icon in the bottom-right corner of My Workspace](docs/screenshots/notebook-overview.png) | ![Sample journal entry with three tasks created and a reply from Jarvis](docs/screenshots/notebook-planning.png) |

| End-of-day check-in | Updated task list |
| --- | --- |
| ![Sample check-in that completes two tasks and leaves one open](docs/screenshots/notebook-check-in.png) | ![Tasks view shows both completed and open tasks and the floating notebook icon](docs/screenshots/notebook-tasks.png) |

The screenshots use fictional records, demo media, and simulated voice, audio, and solver responses.

See the [system architecture, voice command, and focus alarm diagrams](docs/architecture.md).

## Manual setup for experienced users

Use Windows 10 or 11 (x64) with a microphone, 64-bit [Python 3.12](https://www.python.org/downloads/windows/) with Tkinter, [Git for Windows](https://git-scm.com/install/windows), and [Ollama](https://ollama.com/download/windows) for study answers and the general agent. Setup uses your internet connection to install packages and download the voice and study models. Clone the repo onto the drive where you want these files and your workspace data to live.

```powershell
git clone https://github.com/Yaseen301/jarvis-student-assistant.git
cd jarvis-student-assistant
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\Setup-Jarvis.ps1
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\Start-Jarvis.ps1
```

Use `-OllamaPath 'X:\path\to\ollama.exe'` if Ollama is installed in a custom folder. Use `-SkipStudyModel` to set up the direct voice commands, timer, and dashboard without downloading the study model. Rerun setup without that switch to add AI study answers later.

Say **“Hey Jarvis, open my workspace”** to open the dashboard in your default browser in fullscreen. Press **F11** to exit fullscreen. You can also run `Open-MyWorkspace.ps1` or open [My Workspace](http://127.0.0.1:17654/) while Jarvis is running. For background startup at Windows sign-in, pass `-StartOnSignIn` during setup or run `Set-JarvisStartup.ps1`. Pass `-Disable` to remove the startup shortcut. Quit from the Jarvis system tray menu.

## Try these voice commands

Say **“Hey Jarvis”** before a command. Once Jarvis asks a follow-up, say the answer directly.

| Say | What Jarvis does |
| --- | --- |
| “Add a task” | Asks for its title and saves it in My Workspace. |
| “Take a note: review integrals on Thursday” | Saves a note in your local workspace folder. |
| “Rename task Review integrals to Practice integrals” | Updates the task title. |
| “Start a focus timer” | Asks for the duration. Give minutes or hours. |
| “Open my workspace and start a timer for 45 minutes” | Runs both commands. |
| “Stop the focus timer” | Ends a running timer. Say just “Stop” when the alarm is ringing. |
| “Meditate for 10 minutes” | Opens the quiet meditation countdown. Say “Stop meditation” to end it early. |
| “Stop” while the adhan is playing | Silences the prayer audio and keeps the prayer available to log. Say it on its own. |
| “How long until the Example University deadline?” | Reads the next application deadline and time remaining. |
| “Open the Example University portal” | Opens the saved application portal. |
| “Check my Gmail” | Reads the number of unread inbox messages after you connect Gmail. |
| “Solve this” | Reads the active window and draws a narrated solution over it. |
| “Help me with part of my screen” | Lets you drag a box around one question before solving it. |
| “Open Spotify and play a song” | Opens the Windows app and resumes its queued track. |
| “Play rain sounds” | Starts or resumes an MP3 from your local playlist. Say “Pause rain sounds” or “Stop rain sounds” to control it. |
| “Play background video” | Starts or resumes an MP4 from your local playlist. Say “Pause background video” or “Stop background video” to control it. |
| “Clear distractions” | Closes other windows and browser tabs and brings My Workspace forward. Save your open work before using this command. |

For college voice commands, save the school’s full name, or include a short name in parentheses, such as **Example University (EU)**. Add early and regular rounds with their deadlines and time zone under **Applications**.

### Spotify by voice

Install the [Spotify desktop app](https://www.spotify.com/download/windows/), sign in and set its display language to English. Jarvis uses the app's search and playback controls. Spotify receives the search terms. You don't need a Spotify developer key or the optional AI model.

| Say | What happens |
| --- | --- |
| "Hey Jarvis, play One Dance by Drake." | Looks for the title and artist together. |
| "Hey Jarvis, open Spotify and play Blinding Lights." | Opens Spotify and looks up the song by title. |
| "Hey Jarvis, play something for Drake." | Picks a song by Drake. You can also say "play something by Drake." |
| "Hey Jarvis, I'm in the mood for Billie Eilish." | Searches for Billie Eilish and plays a matching song. |
| "Hey Jarvis, open my workspace and play One Dance by Drake." | Opens the dashboard and starts the music. |

**If Jarvis mishears a name**, it checks Spotify's suggested artist and looks for a playable song or single. If it can't match the wording, it can play the first eligible result. For example, Spotify may correct "Billy Ayles" to Billie Eilish. Results vary. Jarvis skips full albums and playlists and waits for new results when you switch searches.

If Jarvis asks **"Which song or artist?"**, answer directly with the title and artist or say **"Cancel"**. No second wake phrase is needed. If playback fails, check that you can play the track in Spotify and that the app is in English.

### Spotify shortcuts

Say **Hey Jarvis** followed by one or two words. For example, **Hey Jarvis, quieter** lowers Spotify by 10 percentage points.

| Say | What happens |
| --- | --- |
| **Pause** / **Play** | Pause or resume. **Resume** also works. |
| **Skip** / **Back** | Go to the next or previous song. **Next** and **Previous** also work. |
| **Louder** / **Quieter** | Raise or lower Spotify by 10 percentage points. |
| **Volume 40** | Set Spotify to 40%. Use any number from 0 to 100. |
| **Mute** / **Unmute** | Silence Spotify or restore its sound. |
| **Volume** | Hear the current Spotify volume. |

Jarvis adjusts Spotify in the Windows volume mixer. Other apps keep their own volume. If Windows can't find a Spotify audio session, start a song first. You can combine shortcuts, too. Try **Hey Jarvis, skip and quieter**.

### More ways to ask

Try **"Hey Jarvis, give me twenty minutes of deep work."** Jarvis suggests a 20-minute focus timer and waits for your confirmation.

With the optional local AI model, try **"Bring up my study dashboard"** or **"Put revise chemistry on my to-do list"** after the wake phrase. Jarvis can suggest a supported action for unfamiliar wording. Say **"Yes"** to accept, **"No"** to decline, or repeat the request differently. Direct commands still work without the model.

## Using the two tutors

Both tutors use the local Ollama study model. If you already have Jarvis, quit it from the tray, pull the latest changes, rerun `Setup-Jarvis.ps1` without `-SkipStudyModel`, then start Jarvis again.

**Screen Tutor** takes a snapshot when you ask. Keep your question visible and still. Drag the tutor by its header, use **Pause**, **Back** and **Next** to work at your pace, or press **Esc** to close it. Windows text recognition helps place the highlights. If it cannot find the text, the board can still show the steps. The drawings are temporary and leave your document unchanged.

**[Problem Solver](http://127.0.0.1:17654/#solver)** accepts pasted, dropped or uploaded PNG, JPEG and WebP images up to 20 MB. Use **Win + Shift + S** to capture just the question. You can specify a part such as “question 3b” before solving. Each follow-up uses the screenshot, original steps and up to four recent exchanges. Switching sections keeps the conversation in the tab. **New problem**, replacing the image or reloading clears it. Jarvis does not save this work to your study records.

Check the question Jarvis read and verify the answer, especially for small symbols, handwriting or complex diagrams.

## Offline media playlist

Open **Playlist** in My Workspace and click **Add media**. In the Windows file picker, select one or more files from the drive where you installed Jarvis. They appear immediately and stay in the playlist across restarts. The files remain in their original folders. Jarvis saves their locations locally, so keep the files at those locations to play them again.

The playlist supports MP3, WAV, FLAC, M4A, AAC, Ogg, and Opus audio, plus MP4 and WebM video. Use the playlist to choose a track, pause, stop, seek, or set the volume. Existing tracks in `.runtime\rain` are included automatically at startup.

When you play a video, it fills the background of My Workspace behind translucent controls. Pausing, stopping, finishing the video, or switching to audio restores the dark theme. Your browser plays the original video stream using its built-in codec support. Jarvis handles audio playback, which continues when you close the dashboard.

**Automatic pause** works for audio and background videos. Jarvis checks Windows playback levels and media status on your PC. If an app provides only audio levels, about 1.5 seconds of silence lets the playlist resume, including during long quiet passages. **Stay paused** cancels automatic resume. **Stop** also resets the playhead.

## Study calendar and streaks

Open **Focus** to browse the weekly study totals and sessions. Select a box in the study calendar to jump to that week. The year selector lets you see earlier years with logged study time.

A day counts toward your streak when it has recorded study time from a focus timer or a manual log. Set the reminder time in the calendar or turn reminders off there. The default is **8:00 PM local time**. Jarvis shows a Windows notification while it is running if you have a streak to keep and still need to log study time that day.

## Notebook

Open the floating notebook from **Overview** or **Tasks**. It starts in the bottom-right corner and remembers where you move it. Drag it with a mouse or touch, or focus it and use the arrow keys. Press **Home** while the icon is focused to reset its position.

Write a plan or check-in and choose **Save & update tasks**. Jarvis offers encouragement, creates tasks from clear commitments, and updates existing tasks from the progress you report. Unfinished work stays open. Choose **Save only** for a private entry without task changes. Open **Previous entries** to revisit saved pages. Entries live in `.runtime\student.sqlite3` and the browser keeps your unsaved draft locally.

## Meditation and optional prayer reminders

Open **Meditate** in My Workspace. Choose 5, 10, 15, or 20 minutes, or enter a custom duration. During meditation, My Workspace shows a countdown, a breathing prompt, and **Stop meditation**. When the timer finishes, Jarvis speaks a randomly selected prompt to help you get back to work. Each day with at least one completed session counts toward a separate meditation streak.

Prayer reminders start off. To use them, open **Prayer**, turn on **Enable prayer**, and choose your city. The built-in schedule covers Cairo, Giza, Alexandria, Mansoura, and Aswan, using the Egyptian General Authority of Survey angles and standard Asr calculation. Times are calculated locally. Jarvis sends a Windows reminder 20 minutes before each prayer and plays the adhan at prayer time while Jarvis is running and the computer is awake. Use **Preview adhan** to check your audio output.

While the adhan is playing and the microphone is on, say **“Stop”** on its own. You can also stop it from My Workspace or the tray menu. In the prayer log, choose **Prayed on time**, **Prayed later**, or **Didn’t pray**. Use the date control to update an earlier entry. The seven-day totals and Qur’an verses appear while prayer tracking is enabled. Switching it off silences the adhan, stops reminders, and hides the log. Meditation and prayer records are created on your PC in `.runtime\student.sqlite3`.

## Gmail and local data

Open **Gmail** in My Workspace, enter your Google email address and a [Google app password](https://support.google.com/accounts/answer/185833), then click **Connect Gmail**. App passwords require 2-Step Verification. Jarvis uses Gmail IMAP for the unread count and stores the connection locally with Windows DPAPI. Use **Disconnect** to remove it. Google controls app-password availability for each account.

The dashboard listens on `127.0.0.1`. The microphone, speech processing, study answers, and screen reading run locally. Gmail, Spotify, and application portals connect to their own services. The playlist plays from local files. Workspace records, notes, logs, credentials, package caches, and installed models live in the ignored `.runtime` directory. The repository starts with an empty workspace and no connected Gmail account.

## Credits and license

Jarvis Student Assistant is a Windows companion to [OpenJarvis](https://github.com/open-jarvis/OpenJarvis). The source code in this repository uses the [Apache License 2.0](LICENSE). Setup fetches models from [openWakeWord](https://github.com/dscripka/openWakeWord), [Piper Voices](https://huggingface.co/rhasspy/piper-voices), [Faster Whisper](https://huggingface.co/Systran/faster-whisper-base), and [Ollama’s Qwen 3.5 library](https://ollama.com/library/qwen3.5). Those projects and models have their own license terms.

The included adhan is the original public recording by Adam-synagda, released under CC0 1.0. [Recording and license on Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Beautiful_adhan.ogg).
