# Install Jarvis on Windows

You need a Windows 10 or 11 PC with a 64-bit Intel or AMD processor, a microphone, speakers or headphones, an internet connection and several GB of free space. This version does not run on macOS, Linux or phones.

**Do I need Ollama or Claude Code?** Claude Code is never required. Leave **Include AI study answers** checked and setup installs Ollama if needed and downloads the local Qwen model (`qwen3.5:2b`) for study answers, tutoring and flexible requests. Uncheck it for a smaller install. Wake words, tasks, timers and Spotify controls work without Ollama.

## Recommended · Windows installer

1. **[Download JarvisSetup.exe](https://github.com/Yaseen301/jarvis-student-assistant/releases/latest/download/JarvisSetup.exe)**. Open your Downloads folder and double-click it. No terminal or ZIP extraction is needed.
2. Enter a first name or nickname (up to 12 characters). To install on D, click **Change** and select the D drive. Jarvis creates a **JarvisApp** folder there. Otherwise it uses your Windows home folder. Separately installed tools use their own default locations.
3. Leave **AI study answers** checked for the full experience or turn it off for a smaller download. **Start Jarvis when I sign in** is optional.
4. Quit any other copy of Jarvis. Click **Install & start**. Setup uses Windows Package Manager to install missing tools and downloads packages and voice models. Review any Windows prompts and leave setup open.
5. Click **Open My Workspace** or say **“Hey Jarvis, open my workspace.”** Next time, use the shortcuts on your desktop.

![Windows installer with a sample nickname](docs/screenshots/setup.png)

Jarvis listens for your wake phrase and can run desktop commands. The installer is unsigned. If Windows warns about the publisher, check the source and [release details](https://github.com/Yaseen301/jarvis-student-assistant/releases/latest) before deciding whether to proceed. On managed devices, ask your administrator.

If setup stops, check the connection and disk space, then click **Retry installation** with the same location. For missing tools see the troubleshooting table below. Keep **setup.log** private. To change drives, select a different parent folder before installing.

## Alternative ways to install

Use one of the two options below only if you prefer the original text-based setup. Skip to [Try it](#try-it) if you already ran the installer.

## Option 1 · No typing

1. [Download Jarvis as a ZIP](https://github.com/Yaseen301/jarvis-student-assistant/archive/refs/heads/main.zip).
2. In Downloads, right-click the ZIP and choose **Extract All**. Pick a short, permanent folder such as `D:\Jarvis` or a folder under your Windows user account. Make sure the folder is writable. Keep the extracted folder after setup.
3. Open the extracted folder, then the folder inside it. Double-click **Install.cmd**. If Windows hides file extensions, choose **Install** with type **Windows Command Script**.
4. Answer the questions below. If your PC blocks downloaded scripts, use the troubleshooting section.

## Option 2 · Paste one line

Open **Start**, type **Windows PowerShell** and open it normally. Copy the entire line below, paste it and press **Enter**. It downloads a specific version into a new folder called `JarvisStudent` in your Windows home folder and opens the installer. To use another drive, choose Option 1.

```powershell
& { $d=(New-Item -ItemType Directory "$HOME\JarvisStudent" -ErrorAction Stop).FullName; curl.exe -fL https://github.com/Yaseen301/jarvis-student-assistant/archive/refs/tags/v1.3.0.zip -o "$d\setup.zip"; if (!$LASTEXITCODE) { tar.exe -xf "$d\setup.zip" -C $d --strip-components 1; if (!$LASTEXITCODE) { & "$d\Install.cmd" } } }
```

## Answer the setup questions

| Question | What to do |
| --- | --- |
| What should Jarvis call you? | Enter a first name or nickname up to 12 characters, such as Sam. This personalizes the floating greeting. The wake phrase stays **Hey Jarvis**. |
| Include AI study answers? | Press **Enter** for the full setup with Ollama. Type **N** for a smaller install with voice commands, tasks, timers and the workspace. |
| Start at sign-in? | Type **Y** to run Jarvis in the background each time you sign in. Press **Enter** to start it yourself. |
| Install and start now? | Type **Y** and press **Enter**. |

Windows Package Manager checks for missing tools. You may see prompts for Git, Python 3.12 or Ollama. Check the publisher and review each prompt. Leave the window open while packages and models download. Timing depends on your connection. When you see **Ready**, press a key to close the setup window.

## Try it

1. Say **“Hey Jarvis, open my workspace.”** Press **F11** to leave fullscreen.
2. Choose **New task**, type **Review kinematics**, then save.
3. Minimize My Workspace. Hover over the floating **J** to see your greeting and select **Tasks**.
4. Enter **1** in the minutes box and click **Focus** next to your task. When the alarm sounds, say **“Stop.”** Check the circle to complete the task.
5. Open **Focus** in My Workspace. Look under **Time by task** for your first minute.

![Sample floating task list](docs/screenshots/task-panel.png)

Gmail and prayer reminders are optional. Leave them off if you do not need them. No email password is required to install Jarvis.

## Updates

Starting with 1.3, open **^** by the Windows clock, right-click **Jarvis**, then select **Check for updates**. Save any edits and choose **Yes** when ready. Jarvis verifies the GitHub release download, replaces app files and restarts. Refresh an open workspace once afterward. If a release requires new dependencies, use the installer in your existing folder.

Jarvis checks GitHub for a stable release about once per day while running. It sends a version check, with no workspace records. Installation requires your approval. To disable automatic checks, create an empty file named `disable-update-checks` in `.runtime`. Manual checks remain available. Backups of replaced app files are kept in `.runtime/updates`. Keep separate backups of personal records.

## Updating from an earlier Windows installer

Quit Jarvis from the system tray and back up the existing `.runtime` folder. Run the latest **JarvisSetup.exe**, enter your nickname and choose the same options as before. Check that the displayed destination is your existing **JarvisApp** folder. If you used **Change** before, select its parent folder. Setup replaces app files and keeps local records in `.runtime`. ZIP installations use a different folder layout.

Spotify is optional. To use [music commands](https://github.com/Yaseen301/jarvis-student-assistant#spotify-by-voice), sign in to the Windows Spotify app and use its English interface.

## After installation

- Double-click **Jarvis Student Assistant** on your desktop for background voice control or **Jarvis Workspace** to open the dashboard. Both use the same records.
- To pause or quit, open the **^** menu by the Windows clock and right-click Jarvis. Choose **Pause listening** or **Quit Hey Jarvis**.
- To change your name, quit Jarvis. Open the installation folder, then `.runtime`. Edit **display-name.txt** in Notepad, save and start Jarvis again.
- To stop automatic startup, press **Windows + R**, type `shell:startup`, press **Enter**, and remove only the **Jarvis Student Assistant** shortcut.
- To uninstall, quit Jarvis, remove its shortcuts and back up the private `.runtime` folder first. Deleting the installation folder also deletes local tasks, study history and journal entries. Python, Git and Ollama are separate programs and might be used by other apps.

## If something goes wrong

| What you see | What to try |
| --- | --- |
| A folder already exists or a download stopped | If extraction finished, reopen **Install.cmd** in the same folder. Otherwise use Option 1 with a fresh folder. Keep any previous records. |
| Scripts are blocked | On a personal PC, review the downloaded ZIP and its source. If you trust it, right-click the ZIP, open **Properties**, choose **Unblock** if offered, and extract again into a new folder. On a managed PC, ask your administrator. |
| Missing winget or a tool could not install | Install or update [App Installer](https://apps.microsoft.com/detail/9nblggh4nns1). Or install [Git](https://git-scm.com/install/windows), [Python 3.12 for Windows](https://www.python.org/downloads/release/python-31210/) (64-bit, leave Tcl/Tk enabled) and optionally [Ollama](https://ollama.com/download/windows) yourself. Reopen **Install.cmd**. |
| No response to Hey Jarvis | Check **Settings → System → Sound → Input**, microphone privacy access for desktop apps, and the microphone switch on the floating icon. Try **Jarvis Workspace** on the desktop. |
| Model or package downloads failed | Check disk space and the connection, then retry **Install.cmd**. Choose **N** for AI if the Ollama step fails. |
| No Ready message | Quit any other copy of Jarvis. Start again from the desktop shortcut. If needed, check `.runtime\handsfree.log` locally. Keep private logs and credentials out of public issues. |
