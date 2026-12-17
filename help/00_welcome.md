# Welcome

The Thor Stress Test Monitor plots the Jetson Thor's temperatures, power and load on this PC while a stress test runs on the Thor.

Pick a topic in the list on the left, or type a word in **Search**. Press **Help** again, **Close help**, or the toolbar's other buttons to go back to the plot. The recording and any running test carry on while the help is open, and **Stop test** stays in reach.

## The Short Version

1. Press **Start baseline** and let the Thor idle for about five minutes.
2. Press **ARM stress**, **GPU stress**, **Memory stress** or **Full stress**.
3. Watch the plot. The test ends by itself when the test time is up, or at once if a limit is reached. The result panel shows PASS, FAIL or ABORTED.
4. Leave the recording running for a five-minute cool-down.
5. Press **Save results**.

The full steps are in the user guide, chapter **Running a Test**.

## Where Things Are

| What | Where |
|---|---|
| Installing the tool on a PC or on the Thor | `bash install/linux/install.sh` in the tool's folder |
| Each test's report and data | the `test_results` folder beside the tool |
| Saved results (the whole record) | the `perf_data` folder beside the tool |
| Saved status logs | the `status_logs` folder beside the tool |
| The user guide as a PDF | `documentation/Thor_Stress_Test_Monitor_User_Guide.pdf` |
| Theme, temperature unit, the Thor's IP address and the default test times | the **Settings** button |
| The pass / fail limits in force, and the file they are stored in | the **Settings** button, **Pass / fail limits** |
| This help | the **Help** button or the F1 key |
