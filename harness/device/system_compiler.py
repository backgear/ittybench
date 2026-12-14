"""Select the same installed Arm compiler as the fixture's QEMU build."""
import os
import shutil

Import('env')
compiler_dir = os.environ.get('ITTY_G2_TOOLCHAIN', '/usr/bin')
for key, name in [('CC','gcc'), ('CXX','g++'), ('AS','as'), ('AR','ar'), ('RANLIB','ranlib')]:
    executable = shutil.which('arm-none-eabi-'+name, path=compiler_dir)
    if not executable:
        raise RuntimeError(f'missing arm-none-eabi-{name} in {compiler_dir}')
    env.Replace(**{key: executable})
env.Replace(LINK=env['CXX'])
