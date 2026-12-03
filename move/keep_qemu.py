#!/usr/bin/python3
"""
keep_qemu.py - make one libvirt VM keep running as qemu:qemu after the host default
user becomes oneadmin. Reads `virsh dumpxml --inactive --security-info` on stdin,
writes the XML for `virsh define` on stdout. Only a per-VM DAC label is added.

Do NOT use this on a VM that has a virtual TPM: such a VM must run as the host
default user (see the runbook, "VMs with a TPM").
"""
import re
import sys

xml = sys.stdin.read()
if '<tpm ' in xml:
    sys.exit('refusing: this VM has a TPM; it must run as the host default user')
xml = re.sub(r"\s*<seclabel[^>]*model='dac'[^>]*/>", '', xml)
xml = re.sub(r"\s*<seclabel[^>]*model='dac'[^>]*>.*?</seclabel>", '', xml, flags=re.S)
label = "  <seclabel type='static' model='dac' relabel='yes'>\n    <label>qemu:qemu</label>\n  </seclabel>\n"
if xml.count('</domain>') != 1:
    sys.exit('unexpected XML')
sys.stdout.write(xml.replace('</domain>', label + '</domain>'))
