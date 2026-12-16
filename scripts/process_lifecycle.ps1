
if (-not ("LinuxMonitor.ProcessLifecycle" -as [type])) {

    Add-Type -ErrorAction Stop -TypeDefinition @"
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;

namespace LinuxMonitor
{
    public static class ProcessLifecycle
    {
        private const uint JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000;

        private const int JobObjectExtendedLimitInformation = 9;

        private static IntPtr jobHandle = IntPtr.Zero;

        [StructLayout(LayoutKind.Sequential)]
        private struct BasicLimitInformation
        {
            public long PerProcessUserTimeLimit;
            public long PerJobUserTimeLimit;
            public uint LimitFlags;
            public UIntPtr MinimumWorkingSetSize;
            public UIntPtr MaximumWorkingSetSize;
            public uint ActiveProcessLimit;
            public UIntPtr Affinity;
            public uint PriorityClass;
            public uint SchedulingClass;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct IoCounters
        {
            public ulong ReadOperationCount;
            public ulong WriteOperationCount;
            public ulong OtherOperationCount;
            public ulong ReadTransferCount;
            public ulong WriteTransferCount;
            public ulong OtherTransferCount;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct ExtendedLimitInformation
        {
            public BasicLimitInformation BasicLimitInformation;
            public IoCounters IoInfo;
            public UIntPtr ProcessMemoryLimit;
            public UIntPtr JobMemoryLimit;
            public UIntPtr PeakProcessMemoryUsed;
            public UIntPtr PeakJobMemoryUsed;
        }

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern IntPtr CreateJobObject(
            IntPtr attributes,
            string name
        );

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool SetInformationJobObject(
            IntPtr job,
            int informationClass,
            IntPtr information,
            uint informationLength
        );

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool AssignProcessToJobObject(
            IntPtr job,
            IntPtr process
        );

        [DllImport("kernel32.dll")]
        private static extern IntPtr GetCurrentProcess();

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool CloseHandle(
            IntPtr handle
        );

        public static void Initialize()
        {
            if (jobHandle != IntPtr.Zero)
            {
                return;
            }

            IntPtr handle = CreateJobObject(
                IntPtr.Zero,
                null
            );

            if (handle == IntPtr.Zero)
            {
                throw new Win32Exception(
                    Marshal.GetLastWin32Error()
                );
            }

            IntPtr pointer = IntPtr.Zero;

            try
            {
                ExtendedLimitInformation information =
                    new ExtendedLimitInformation();

                information.BasicLimitInformation.LimitFlags =
                    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;

                int size = Marshal.SizeOf(
                    typeof(ExtendedLimitInformation)
                );

                pointer = Marshal.AllocHGlobal(size);

                Marshal.StructureToPtr(
                    information,
                    pointer,
                    false
                );

                bool configured = SetInformationJobObject(
                    handle,
                    JobObjectExtendedLimitInformation,
                    pointer,
                    (uint)size
                );

                if (!configured)
                {
                    throw new Win32Exception(
                        Marshal.GetLastWin32Error()
                    );
                }

                bool assigned = AssignProcessToJobObject(
                    handle,
                    GetCurrentProcess()
                );

                if (!assigned)
                {
                    throw new Win32Exception(
                        Marshal.GetLastWin32Error()
                    );
                }

                jobHandle = handle;
                handle = IntPtr.Zero;
            }
            finally
            {
                if (pointer != IntPtr.Zero)
                {
                    Marshal.FreeHGlobal(pointer);
                }

                if (handle != IntPtr.Zero)
                {
                    CloseHandle(handle);
                }
            }
        }

        public static bool IsInitialized()
        {
            return jobHandle != IntPtr.Zero;
        }
    }
}
"@
}

function Initialize-ProcessLifecycle {

    [LinuxMonitor.ProcessLifecycle]::Initialize()

    if (-not [LinuxMonitor.ProcessLifecycle]::IsInitialized()) {
        throw "Process lifecycle initialization failed."
    }
}
