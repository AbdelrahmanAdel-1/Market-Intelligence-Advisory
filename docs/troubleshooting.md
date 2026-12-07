# Troubleshooting log

Short log of environment problems and what fixed them. Newest entries at the bottom of each section.

## Docker Desktop / WSL 2 on Windows 11 Home (2026-12-07)

Machine: Windows 11 Home Single Language, build 26300. Virtualization enabled in firmware.

| Step | Action | Result |
|---|---|---|
| 1 | `wsl --install` from a non-elevated shell | Did nothing; only printed "WSL is not installed". |
| 2 | `wsl --install` elevated (UAC) | Exit 0. WSL 3.0.5 installed, default version 2. |
| 3 | Restart | `wsl --status`: "WSL2 is unable to start since virtualization is not enabled". Virtual Machine Platform = Enabled, but hypervisor not running. |
| 4 | `bcdedit /enum {current}` | No `hypervisorlaunchtype` entry, so the hypervisor never started at boot. |
| 5 | `bcdedit /set {current} hypervisorlaunchtype auto` | Set to Auto. (Undo: `bcdedit /deletevalue {current} hypervisorlaunchtype`.) |
| 6 | `winget install -e --id Docker.DockerDesktop` | Docker Desktop 4.101.0 installed. |
| 7 | Restart | Hypervisor now running (`HypervisorPresent: True`). |
| 8 | Stage 0: `powercfg /h off` | Hibernation and Fast Startup off, so shutdowns no longer skip pending installs. (Undo: `powercfg /h on`.) |
| 9 | Stage 1 checks (before restart) | `vmcompute.exe` missing, `vmcompute` service not installed, WSL 2 still cannot start. DISM shows VMP "Enabled" but a CBS reboot is pending. |
| 10 | Stage 1: restart to finish pending servicing | Failed. Hypervisor running, but `vmcompute.exe` and service still missing, WSL 2 cannot start. CBS RebootPending still set after the restart (pending servicing not completing at boot). |
| 11 | Stage 2a: `dism /online /disable-feature /featurename:VirtualMachinePlatform /norestart` | Failed: `0x800f0916 = CBS_E_PAYLOAD_FILE_MISSING`. CBS.log: component store has no payload for Hyper-V components (`vmcompute.exe`, `vmwp.exe`, `vmsif.dll`, `vmbkmclr.sys`, ... v10.0.26100.10068). This also explains why VMP is "Enabled" without its files and why the pending reboot never completes. Stage 2b (enable) would fail the same way, so skipped. |
| 12 | Stage 3a: `dism /online /cleanup-image /restorehealth` | *pending* |
