# Install Jarvis on Windows

You need a Windows 10 or 11 PC with a 64-bit Intel or AMD processor, a microphone, speakers or headphones, an internet connection and several GB of free space. This version does not run on macOS, Linux or phones.

**Choose one way to start.** Both open the same setup. Only install software from a repository you trust. Jarvis can listen for your wake phrase, open and close apps, and run commands on your PC.

## Option 1 · No typing

1. [Download Jarvis as a ZIP](https://github.com/Yaseen301/jarvis-student-assistant/archive/refs/heads/main.zip).
2. In Downloads, right-click the ZIP and choose **Extract All**. Pick a short, permanent folder such as `D:\Jarvis` or a folder under your Windows user account. Make sure the folder is writable. Keep the extracted folder after setup.
3. Open the extracted folder, then the folder inside it. Double-click **Install.cmd**. If Windows hides file extensions, choose **Install** with type **Windows Command Script**.
4. Answer the questions below. If your PC blocks downloaded scripts, use the troubleshooting section.

## Option 2 · Paste one line

Open **Start**, type **Windows PowerShell** and open it normally. Copy the entire line below, paste it and press **Enter**. It downloads a specific version into a new folder called `JarvisStudent` in your Windows home folder and opens the installer. To use another drive, choose Option 1.

```powershell
& { $d=(New-Item -ItemType Directory "$HOME\JarvisStudent" -ErrorAction Stop).FullName; curl.exe -fL https://github.com/Yaseen301/jarvis-student-assistant/archive/333ab3ea72a27b5068ba9abfa348d9a736c97704.zip -o "$d\setup.zip"; if (!$LASTEXITCODE) { tar.exe -xf "$d\setup.zip" -C $d --strip-components 1; if (!$LASTEXITCODE) { & "$d\Install.cmd" } } }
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
