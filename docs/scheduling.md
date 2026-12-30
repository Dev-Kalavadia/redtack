# Schedule a daily review

**Manual setup** — [Automatic mode](automatic.md) already installs a daily job unless you pass `--no-schedule`. Use the steps below only for a separate manual installation.

![How the daily review checks staged facts and queues changes for approval](../media/daily-review.svg)

First [import a reviewed file](import.md) with `--apply`. Once you enable the timer, it processes queued imports at the chosen local time. Run `redtack pending --scope shop/main` to inspect proposals. An MCP agent with proposal access can also send a suggestion directly to the queue between scheduled runs.

The `schedule` command writes files for inspection. Only the installation steps below enable a job. Use one scheduler and one database per user. The generated labels and filenames are fixed, so a second installation would replace the first.

Run these commands after [installing RedTack](install.md) and adding its bin directory to your PATH. In a source checkout, use `./redtack` instead of `redtack`. The job uses the absolute executable and database paths. Set `db` to **the same file** you use interactively. Prefer a private directory outside the checkout. Keep the executable, its code and configuration writable only by trusted users. On macOS, a background agent may be unable to read protected Desktop, Documents or Downloads directories. Use an ordinary application directory in your home folder.

```sh
umask 077
db="$HOME/.local/share/redtack/memory.sqlite3"
out="$HOME/.local/share/redtack/schedule"
```

## Time and privacy

- The daily time follows the computer's local clock. At login or scheduler startup the job also checks whether today's slot is due. `--daily --after HH:MM` guards early and duplicate runs. A machine that stays off cannot process new memory. Missed days do not produce one job per day when you return.
- One run takes up to 20 eligible records and 16,000 characters across the chosen database. A large import can take multiple days. Read the latest run receipt with `redtack --db "$db" status` and check `remaining`. To drain a backlog sooner, run `redtack --db "$db" consolidate` manually using the same model flag as the job. Keep unrelated data in separate databases if they need different processing policies.
- Omit `--model` for the default path. Add `--model NAME` to the **generation** command only after testing the local model manually. This permits unattended processing of eligible text by Ollama. Review its privacy settings, use an installed local model and keep service logs private. Never put secrets in command arguments.
- A successful scheduler exit can mean the daily check skipped work. To troubleshoot, examine the service status first. If needed, run the same executable and arguments interactively. This can process outstanding work. The generated Linux service suppresses stdout and stderr to keep review content out of the journal.

## macOS

Generate and inspect a per-user [launchd calendar job](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/ScheduledJobs.html). It checks at load and daily at 02:00. A calendar event missed during sleep can run after wake.

```sh
redtack --db "$db" schedule --platform launchd --at 02:00 --output "$out"
name=local.redtack.consolidate
plutil -lint "$out/$name.plist"
plutil -p "$out/$name.plist"
```

To enable it from your own logged-in graphical session, first check for an existing job with the same name. Install only the file you reviewed.

```sh
domain="gui/$(id -u)"
agent="$HOME/Library/LaunchAgents/$name.plist"
mkdir -p "$HOME/Library/LaunchAgents"
install -m 600 "$out/$name.plist" "$agent"
launchctl bootstrap "$domain" "$agent"
launchctl print "$domain/$name"
```

To stop it and keep the configuration outside the auto-load directory, use the same variables and a free destination filename.

```sh
launchctl bootout "$domain/$name"
mv -i "$agent" "$out/$name.disabled"
```

## Linux

Use a [systemd user timer](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html) with a one-shot [service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html). It checks one minute after user-manager startup and daily at 02:00. A persistent timer can also catch up after downtime. The user manager must be running for jobs to execute. The service has a 30-minute timeout.

```sh
redtack --db "$db" schedule --platform systemd --at 02:00 --output "$out"
cat "$out/redtack.service" "$out/redtack.timer"
systemd-analyze --user verify "$out/redtack.service" "$out/redtack.timer"
```

After reviewing both files and checking that the names are free, install for your own user.

```sh
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$units"
install -m 600 "$out/redtack.service" "$out/redtack.timer" "$units/"
systemctl --user daemon-reload
systemctl --user enable --now redtack.timer
systemctl --user list-timers redtack.timer
systemctl --user show redtack.service -p Result -p ExecMainStatus
```

To disable future runs, stop the timer. Let any in-progress review finish before moving its files.

```sh
systemctl --user disable --now redtack.timer
systemctl --user status redtack.service
```

Once inactive, move the two files out of the unit directory if desired.

```sh
mv -i "$units/redtack.timer" "$out/redtack.timer.disabled"
mv -i "$units/redtack.service" "$out/redtack.service.disabled"
systemctl --user daemon-reload
```

Removing a job leaves the database intact. To change the checkout, time, model or database, stop the previous job, generate a new configuration in a fresh directory and repeat the inspection and installation steps.
