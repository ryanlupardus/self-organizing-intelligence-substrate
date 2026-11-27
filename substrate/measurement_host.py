"""Local clocks and bounded, affinity-matched contention for Experiment 005."""

from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import json
import os
import platform
import subprocess
import sys
from threading import Event, Thread
from time import perf_counter, process_time, sleep


if sys.platform == "win32":
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    process = wintypes.HANDLE(kernel.GetCurrentProcess())
    mask_type = ctypes.c_size_t

    class ProcessMemory(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (key, ctypes.c_size_t) for key in (
                "peak_rss", "rss", "peak_paged", "paged", "peak_nonpaged", "nonpaged",
                "pagefile", "peak_pagefile", "private_commit")]

    class SystemMemory(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("load", wintypes.DWORD)] + [
            (key, ctypes.c_uint64) for key in ("total", "available", "pagefile", "free_pagefile",
                                              "virtual", "free_virtual", "extended")]


def affinity():
    if sys.platform != "win32":
        return sorted(os.sched_getaffinity(0))
    mask, system = mask_type(), mask_type()
    if not kernel.GetProcessAffinityMask(process, ctypes.byref(mask), ctypes.byref(system)):
        raise ctypes.WinError(ctypes.get_last_error())
    return [cpu for cpu in range(mask.value.bit_length()) if mask.value & (1 << cpu)]


def set_affinity(cpus):
    if sys.platform != "win32":
        os.sched_setaffinity(0, cpus)
    elif not kernel.SetProcessAffinityMask(process, mask_type(sum(1 << cpu for cpu in cpus))):
        raise ctypes.WinError(ctypes.get_last_error())


def memory():
    if sys.platform != "win32":
        import resource
        with open("/proc/self/statm", encoding="ascii") as file:
            rss = int(file.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        return {"rss": rss, "peak_rss": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024}
    result = ProcessMemory(size=ctypes.sizeof(ProcessMemory))
    if not kernel.K32GetProcessMemoryInfo(process, ctypes.byref(result), result.size):
        raise ctypes.WinError(ctypes.get_last_error())
    return {name: getattr(result, name) for name in ("rss", "peak_rss", "private_commit")}


def host_cpu():
    if sys.platform != "win32":
        with open("/proc/stat", encoding="ascii") as file:
            values = list(map(int, file.readline().split()[1:9]))
        return sum(values), values[3] + values[4]
    idle, system, user = (ctypes.c_uint64() for _ in range(3))
    if not kernel.GetSystemTimes(ctypes.byref(idle), ctypes.byref(system), ctypes.byref(user)):
        raise ctypes.WinError(ctypes.get_last_error())
    return system.value + user.value, idle.value


def host_info():
    result = {"system": platform.platform(), "python": sys.version, "cpu": platform.processor(),
              "logical_cpus": os.cpu_count(), "allowed_cpus": affinity(), "architecture": platform.machine(),
              "initial_memory": memory(), "physical_energy": None}
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            result["cpu"] = winreg.QueryValueEx(key, "ProcessorNameString")[0]
        usage = SystemMemory(size=ctypes.sizeof(SystemMemory))
        if kernel.GlobalMemoryStatusEx(ctypes.byref(usage)):
            result["physical_memory_bytes"] = usage.total
        power = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, text=True, timeout=5)
        result["power_plan"] = power.stdout.strip() or None
        status = (ctypes.c_ubyte * 12)()
        if kernel.GetSystemPowerStatus(ctypes.byref(status)):
            result["ac_online"] = {0: False, 1: True}.get(status[0])
    return result


def child_load(cpu, duty):
    set_affinity([cpu])
    stop = Event()

    def monitor():
        sys.stdin.buffer.read(1)
        stop.set()

    Thread(target=monitor, daemon=True).start()
    wall, used = perf_counter(), process_time()
    print("ready", flush=True)
    number = 1
    while not stop.is_set() and perf_counter() - wall < 120:
        active_until = perf_counter() + 0.020 * duty
        while perf_counter() < active_until:
            for _ in range(64):
                number = (number * 1664525 + 1013904223) & 0xffffffff
        if duty < 1:
            stop.wait(0.020 * (1 - duty))
    print(json.dumps({"elapsed_seconds": perf_counter() - wall, "cpu_seconds": process_time() - used}), flush=True)


@contextmanager
def contention(script, cpu, level, measurements):
    duty = {"idle": 0, "moderate": 0.5, "heavy": 1}[level]
    baseline = host_cpu()
    wall = perf_counter()
    if not duty:
        try:
            yield
        finally:
            measurements.append({"elapsed_seconds": perf_counter() - wall, "cpu_seconds": 0,
                                 "system_cpu_before": baseline, "system_cpu_after": host_cpu()})
        return
    child = subprocess.Popen([sys.executable, "-B", str(script), "load", str(cpu), str(duty)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        ready = []
        waiter = Thread(target=lambda: ready.append(child.stdout.readline()), daemon=True)
        waiter.start()
        waiter.join(10)
        if ready != ["ready\n"]:
            raise RuntimeError("Contention worker could not start on the selected CPU")
        sleep(0.12)
        yield
    finally:
        try:
            output, _ = child.communicate("x", timeout=10)
            if child.returncode != 0 or not output:
                raise RuntimeError("Contention worker ended without CPU measurements")
            measurements.append({**json.loads(output), "system_cpu_before": baseline, "system_cpu_after": host_cpu()})
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
