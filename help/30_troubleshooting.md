# Troubleshooting

What the notes and the log mean, and what to do about them.

## The Thor Does Not Answer

The row under the banner shows **no answer from the Thor**, or the note says the statistics stopped with an ssh message.

Check the link from a terminal on the PC:

```
ssh apptronik@10.42.0.55 hostname
```

| The message | What to do |
|---|---|
| `Permission denied` | The PC's key is not on the Thor. Run `ssh-copy-id apptronik@10.42.0.55` once. |
| `No route to host` or a timeout | Check the Ethernet cable and that the Thor is powered. On the PC, `nmcli con up thor-share` brings the shared connection back. |
| `Host key verification failed` | The Thor was reflashed. Run `ssh-keygen -R 10.42.0.55`, then connect once by hand. |

If the Thor's address changed, read the new one on the PC with `cat /var/lib/NetworkManager/dnsmasq-*.leases` and enter it under **Settings**, **Thor IP address**.

## A New Thor Is Connected and the Tool Says No Answer

A Thor that was never used with this computer does not know its ssh key, and a Thor that took the place of another at the same address is refused by ssh, which remembers the earlier one. Press **Set up this Thor ...** beside the link status. The Thor setup forgets the earlier Thor after your yes, copies this computer's key to the new one (you type the Thor's password once) and installs what the Thor lacks. See Setting Up a Thor in the user guide.

## Recording Shows No Data

The state reads **RECORDING: no data for N s**. The link opened but no statistics are arriving. Stop the recording and start it again. If it repeats, run `tegrastats` in an ssh session on the Thor to see whether it prints lines there.

## GPU Stress Cannot Run

The note says gpu-burn is not built on the Thor. The GPU test needs the CUDA compiler and the gpu-burn program in `~/gpu-burn` on the Thor. Press **Set up this Thor ...** beside the link status (or **Thor setup ...** in Settings) and answer yes at the CUDA and gpu-burn step. The Thor needs the Internet for it, and the CUDA packages are a large download.

By hand, from the tool's folder on the PC:

```
scp thor_setup/thor_gpu_setup.sh apptronik@10.42.0.55:/tmp/
ssh -t apptronik@10.42.0.55 bash /tmp/thor_gpu_setup.sh
```

| What the script says | What to do |
|---|---|
| `apt-get update did not work` or `the CUDA toolkit could not be installed` | The Thor has no Internet, or `apt` is busy with an update. Check `ping -c 2 github.com` on the Thor and run the script again. |
| `gpu-burn could not be downloaded` | GitHub is not reachable from the Thor. |
| `gpu-burn did not build` | Send `/tmp/gpu_burn_build.log` from the Thor to support. |

A plain `make` in `~/gpu-burn` does not work on a Thor: its GPU needs `make COMPUTE=110`, and CUDA 13 needs one changed line in `gpu_burn-drv.cpp`. The script does both. The tool asks the Thor again when the setup's window closes.

## ARM or Memory Stress Cannot Run

The note says stress-ng is not installed. Press **Set up this Thor ...** beside the link status and answer yes at the stress-ng step. By hand, on the Thor:

```
sudo apt install -y stress-ng
```

## No Fan Band, NVMe or Board Line on the Plot

The fan, the NVMe drive and the board sensor are read from the Thor's hardware-monitor files. If one is missing from the plot, this Thor does not have it where the tool looks. On the Thor, this shows what there is:

```
grep . /sys/class/hwmon/hwmon*/name /sys/class/hwmon/hwmon*/rpm /sys/class/hwmon/hwmon*/pwm1 /sys/class/hwmon/hwmon*/temp*_input 2>/dev/null
```

Send the output and the tool can be pointed at the right file.

## Power Reads as a Dash

The tool runs `tegrastats` with `sudo` when the Thor allows that without a password, and plain `tegrastats` otherwise. If the power values are missing, the plain one may not report them on this release. Allowing `tegrastats` under sudo without a password is one way to fix it. On the Thor:

```
echo "apptronik ALL=(root) NOPASSWD: /usr/bin/tegrastats" | sudo tee /etc/sudoers.d/tegrastats
sudo chmod 440 /etc/sudoers.d/tegrastats
```

This has not been tried on the Thor yet.

## The GPU Load Stays Empty or at 0 %

The tool reads the GPU load from `nvidia-smi` on the Thor once per sample. Check what it gives, on the Thor, while a GPU test runs:

```
nvidia-smi --query-gpu=utilization.gpu --format=csv,noheader,nounits
```

A number near 100 is what the tool plots. `[N/A]`, an error, or "command not found" leaves the line empty. The **GPU rail** power in the Power group still shows whether the GPU is working: about 40 W under gpu-burn on this Thor, near 0 W idle.

## The Fan Cannot Be Set

| The message in Settings | What to do |
|---|---|
| `the fan helper is not installed on the Thor` | Install it once, with the commands below. |
| `the Thor's sudo asks for a password for the fan helper` | The helper is there but the sudo rule is not. Run the commands below again. |
| `no pwmfan drive was found` | This Thor names its fan differently. Run `grep . /sys/class/hwmon/hwmon*/name` on the Thor and report the list. |
| `the fan's drive could not be written` | Something else holds the fan. Run `systemctl status nvfancontrol` on the Thor. |

| The fan goes to the speed set, then falls back after a few seconds | The helper on the Thor is an old one; Settings says so in red (`old helper on the Thor`). Install it again with the commands below. To check by hand: `ssh apptronik@10.42.0.55 sudo -n /usr/local/sbin/thor_fan status` must end in `helper=3`, and while a speed is held `systemctl is-active thor-fan-hold` on the Thor answers `active`. |

Press **Set up this Thor ...** (or **Thor setup ...** in Settings); it installs the helper after your yes. By hand, on the PC, once for each Thor, and again when `thor_setup/thor_fan` has changed:

```
cd ~/repos/thor_perf_test
scp thor_setup/thor_fan_setup.sh thor_setup/thor_fan apptronik@10.42.0.55:/tmp/
ssh -t apptronik@10.42.0.55 bash /tmp/thor_fan_setup.sh
```

The tool gives the fan back to the Thor when it closes. If it was killed, or the link was down at the close, give it back to the Thor with `ssh apptronik@10.42.0.55 sudo -n /usr/local/sbin/thor_fan auto`, or restart the Thor.

## The Tool Does Not Start

| The message in the terminal | What to do |
|---|---|
| `No module named 'PIL'` | `pip install pillow` in this folder's venv |
| `No module named 'tkinter'` | `sudo apt install python3-tk` |
| `couldn't connect to display` | Start the tool from a terminal on the PC's own desktop, not from an ssh session. |

## A File Will Not Load

**Load CSV** opens files this tool saved. A CSV without the `t_s` column and at least one temperature column is refused with a note, and the record on screen stays as it was. The `_summary.txt` files are text reports, not data.

## Settings Shows a Problem With the Limits File

Red text under the **Pass / fail limits** table means `test_limits.json` could not be used as written. Each line names the key and what is used instead.

| The message | What to do |
|---|---|
| `test_limits.json was not found` | Put the delivered file back in the project folder, beside `run_thor_monitor.py`. |
| `is not valid JSON` | A comma, quote or brace is wrong. Fix it, or put the delivered file back. |
| `is outside ... to ...` | The value is beyond what the tool accepts. The ranges are in the file under `_bounds`. |
| `is not a limit this version knows` | A key is misspelled or from another version. It is ignored. |

The tool keeps running on the built-in values for whatever it could not read. Restart it after fixing the file. To see whether the file differs from the delivered one, run `sha256sum -c sha256sums 2>&1 | grep -v ': OK$'` in the project folder.

## The Thor Shut Down During a Test

If the Thor powers off from heat, its buttons may not bring it back on this kit. Unplug its power supply, wait ten seconds and plug it in again. Lower the **Stop the loads at tj** limit before the next run.
