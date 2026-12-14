"""Build the device kernels with the same system compiler used by g2's replay."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

Import('env')
root = Path(env.subst('$PROJECT_SRC_DIR')).resolve()
fixture = Path(env.subst('$PROJECT_DIR')).resolve()
generated = root/'build/device-inputs'/fixture.name
generated.mkdir(parents=True, exist_ok=True)
subprocess.run([sys.executable, str(fixture/'extract.py'),
                os.environ.get('G2_ROOT', str(Path.home()/'g2')), str(generated)], check=True)
changes = {}
for source in generated.glob('*.cpp'):
    original = source.read_bytes()
    updated = original.replace(b'section(".hot_func")', b'section(".RamFunc.g2_hot")')
    source.write_bytes(updated)
    changes[source.name] = dict(extracted_sha256=hashlib.sha256(original).hexdigest(),
                               device_sha256=hashlib.sha256(updated).hexdigest())
env.Append(CXXFLAGS=['-std=gnu++17', '-fno-rtti', '-fno-exceptions', '-fstrict-volatile-bitfields'])
env.AppendUnique(CPPPATH=[str(generated), str(fixture)])
(generated/'device-adaptation.json').write_text(json.dumps(dict(
    transformations=changes, hot_section='CMSIS startup copies .RamFunc to SRAM',
    compiler=subprocess.check_output([env['CXX'],'--version'],text=True).splitlines()[0]),indent=2)+'\n')
