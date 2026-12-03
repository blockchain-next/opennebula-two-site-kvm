#!/usr/bin/python3
"""
xcheck.py <before.xml> <after.xml> - compare two LIVE libvirt definitions of the same VM
(virsh dumpxml of the running domain) and print every hardware difference.

Ignored on purpose, because they are expected to change when OpenNebula runs the VM:
domain id and name, title, metadata, security labels, graphics, the tap device name and
bridge/network source of each NIC, the path each disk is opened by, guest-agent socket paths.
Everything else (machine type, CPU, memory, every device and its PCI address, MACs,
firmware, clock, features) must be identical.
"""
import sys
import xml.etree.ElementTree as ET


def norm(path):
    root = ET.parse(path).getroot()
    root.attrib.pop('id', None)
    for tag in ('name', 'title', 'description', 'metadata', 'seclabel', 'resource'):
        for e in root.findall(tag):
            root.remove(e)
    dev = root.find('devices')
    for g in dev.findall('graphics'):
        dev.remove(g)
    for nic in dev.findall('interface'):
        nic.attrib.pop('type', None)
        for tag in ('source', 'target', 'virtualport'):
            for e in nic.findall(tag):
                nic.remove(e)
    for disk in dev.findall('disk'):
        for e in disk.findall('source'):
            e.attrib.pop('file', None)
            e.attrib.pop('index', None)
        # the backing chain is checked separately with qemu-img
        for e in disk.findall('backingStore'):
            disk.remove(e)
    for ch in list(dev.findall('channel')) + list(dev.findall('console')) + list(dev.findall('serial')):
        for e in ch.findall('source'):
            ch.remove(e)
        ch.attrib.pop('tty', None)
    out = []

    def walk(e, prefix):
        attrs = ' '.join('%s=%s' % kv for kv in sorted(e.attrib.items()))
        text = (e.text or '').strip()
        out.append('%s/%s [%s] %s' % (prefix, e.tag, attrs, text))
        for c in e:
            walk(c, prefix + '/' + e.tag)
    walk(root, '')
    return out


a, b = norm(sys.argv[1]), norm(sys.argv[2])
only_a = [x for x in a if x not in b]
only_b = [x for x in b if x not in a]
for x in only_a:
    print('- ' + x)
for x in only_b:
    print('+ ' + x)
if not only_a and not only_b and len(a) == len(b):
    print('HARDWARE IDENTICAL (%d elements compared)' % len(a))
else:
    sys.exit(1)
