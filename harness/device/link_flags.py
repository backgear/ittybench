# PlatformIO's CMSIS builder does not copy these compiler flags to the linker.
# Select the same multilib for newlib/libgcc as for the benchmark objects.
Import("env")
env.AppendUnique(LINKFLAGS=[flag for flag in env['CCFLAGS']
                            if flag.startswith(('-mfpu=', '-mfloat-abi='))])
