#!/usr/bin/python3
"""
one_move.py - move one plain-libvirt VM under OpenNebula, or roll it back.

Run as root on the OpenNebula front-end.

  one_move.py prep     <host> <domain>   no downtime: save XML, register disks and VM (on hold)
  one_move.py switch   <host> <domain>   downtime: shut down, hand over, boot under OpenNebula
  one_move.py rollback <host> <domain>   downtime: stop under OpenNebula, boot under libvirt again
  one_move.py forget   <host> <domain>   after a rollback: remove the OpenNebula images and links

Environment:
  HOST_SSH   command prefix to run a root shell command on the host
             (default: "ssh -n -o BatchMode=yes root@<host>")
  IMG_DS / SYS_DS   OpenNebula datastore ids for images / running VMs
  WAIT_CMD   optional command template run on the host to decide "VM is back"
             ({mac} is replaced by the first MAC); default: wait for libvirt 'running'

State is kept on the host in /var/lib/one/golden/:
  <uuid>.xml           the saved definition OpenNebula boots from (golden_merge hook)
  orig/<domain>.xml    untouched copy for rollback
  orig/<domain>.json   facts recorded at prep (owners, modes, autostart, ids)
"""
import json
import os
import shlex
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

GOLDEN = '/var/lib/one/golden'
GUARD_EMULATOR = GOLDEN + '/HOOK-MISSING-refusing-to-boot'
TPL_DIR = os.environ.get('TPL_DIR', '/var/lib/one/move/tpl')
DS_BASE = '/var/lib/one/datastores'


def sh(cmd, check=True, inp=None):
    r = subprocess.run(cmd, shell=True, input=inp, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, universal_newlines=True)
    if check and r.returncode != 0:
        raise SystemExit('FAILED: %s\n%s%s' % (cmd, r.stdout, r.stderr))
    return r.stdout.strip()


class Ctx:
    def __init__(self, host, dom):
        self.host, self.dom = host, dom
        self.prefix = os.environ.get('HOST_SSH', 'ssh -n -o BatchMode=yes root@%s' % host)
        try:
            self.img_ds = os.environ['IMG_DS']
            self.sys_ds = os.environ['SYS_DS']
        except KeyError as exc:
            raise SystemExit('set %s (OpenNebula datastore id) in the environment' % exc)

    def h(self, cmd, check=True, inp=None):
        """root shell command on the host"""
        p = self.prefix
        if inp is not None:
            p = p.replace('ssh -n', 'ssh')
        return sh('%s %s' % (p, shlex.quote(cmd)), check, inp)

    def one(self, cmd, check=True):
        """OpenNebula CLI as oneadmin on the front-end"""
        return sh('su - oneadmin -c %s </dev/null' % shlex.quote(cmd), check)

    def facts_path(self):
        return '%s/orig/%s.json' % (GOLDEN, self.dom)

    def load(self):
        return json.loads(self.h('cat %s' % self.facts_path()))

    def save(self, facts):
        self.h('cat > %s' % self.facts_path(), inp=json.dumps(facts, indent=1))


def one_id(out):
    for tok in out.replace('\n', ' ').split('ID:')[1:]:
        return int(tok.split()[0])
    raise SystemExit('no ID in: ' + out)


def prep(c):
    os.makedirs(TPL_DIR, exist_ok=True)
    os.chmod(TPL_DIR, 0o755)
    c.h('mkdir -p %s/orig && chown -R oneadmin:oneadmin %s && chmod 750 %s' % (GOLDEN, GOLDEN, GOLDEN))
    xml = c.h('virsh dumpxml --inactive --security-info %s' % c.dom)
    root = ET.fromstring(xml)
    uuid = root.findtext('uuid').strip().lower()
    gfx = root.find('devices/graphics')
    f = {'domain': c.dom, 'uuid': uuid, 'host': c.host, 'img_ds': c.img_ds, 'sys_ds': c.sys_ds,
         'vcpu': int(root.findtext('vcpu')),
         'memory_mb': int(root.findtext('memory')) // 1024,
         'machine': root.find('os/type').get('machine'),
         'autostart': 'enable' in c.h("virsh dominfo %s | grep -i '^Autostart:'" % c.dom),
         'nvram': root.findtext('os/nvram'),
         'tpm': root.find('devices/tpm') is not None,
         'disks': [], 'nics': [], 'images': [], 'files': []}
    if root.find('memory').get('unit', 'KiB') != 'KiB':
        raise SystemExit('unexpected memory unit')

    for d in root.findall('devices/disk'):
        if d.get('device') != 'disk':
            # CD-ROM / floppy: stays exactly as in the saved XML (OpenNebula never sees it).
            # It only has to be readable by the user the VM will run as.
            src = d.find('source')
            if src is not None and src.get('file'):
                c.h('su -s /bin/sh oneadmin -c %s' % shlex.quote('test -r %s' % shlex.quote(src.get('file'))))
                f.setdefault('media', []).append(src.get('file'))
            continue
        if d.get('type') != 'file':
            raise SystemExit('disk type %s not handled by this script' % d.get('type'))
        path = d.find('source').get('file')
        dev = d.find('target').get('dev')
        fmt = d.find('driver').get('type')
        vsize = int(c.h("qemu-img info -U --output=json %s | python3 -c 'import json,sys;print(json.load(sys.stdin)[\"virtual-size\"])'" % shlex.quote(path)))
        f['disks'].append({'dev': dev, 'path': path, 'format': fmt, 'size_mb': (vsize + 1048575) // 1048576,
                           'link': '%s/%s/%s-%s.%s' % (DS_BASE, c.img_ds, c.dom, dev, fmt)})
        f['files'].append(path)
        # every backing file below the top disk must be readable by oneadmin
        chain = json.loads(c.h('qemu-img info -U --backing-chain --output=json %s' % shlex.quote(path)))
        for layer in chain[1:]:
            c.h('su -s /bin/sh oneadmin -c %s' % shlex.quote('test -r %s' % shlex.quote(layer['filename'])))
        d_chain = [layer['filename'] for layer in chain]
        f['disks'][-1]['chain'] = d_chain
    if f['nvram']:
        f['files'].append(f['nvram'])
    f['owners'] = {p: c.h('stat -c %%u:%%g:%%a %s' % shlex.quote(p)) for p in f['files']}

    for n in root.findall('devices/interface'):
        mac = n.find('mac').get('address').lower()
        if n.get('type') == 'network':
            bridge = c.h("virsh net-info %s | awk '/^Bridge:/{print $2}'" % n.find('source').get('network'))
        elif n.get('type') == 'bridge':
            bridge = n.find('source').get('bridge')
        else:
            f['nics'].append({'mac': mac, 'type': n.get('type'), 'managed': False})
            continue
        f['nics'].append({'mac': mac, 'type': n.get('type'), 'bridge': bridge, 'managed': True})

    # save definitions on the host
    c.h('cat > %s/orig/%s.xml' % (GOLDEN, c.dom), inp=xml + '\n')
    golden = xml
    if f['tpm'] and 'persistent_state' not in golden:
        # OpenNebula runs VMs as transient libvirt domains; without this flag libvirt
        # deletes the TPM contents every time such a VM stops
        if "<backend type='emulator'" not in golden:
            raise SystemExit('TPM backend is not the emulator type; not handled')
        golden = golden.replace("<backend type='emulator'", "<backend type='emulator' persistent_state='yes'", 1)
    c.h('cat > %s/%s.xml && chown oneadmin:oneadmin %s/%s.xml && chmod 640 %s/%s.xml %s/orig/%s.xml'
        % (GOLDEN, uuid, GOLDEN, uuid, GOLDEN, uuid, GOLDEN, c.dom), inp=golden + '\n')

    # disks: link inside the image datastore, register in place (no copy)
    for d in f['disks']:
        c.h('su - oneadmin -c %s' % shlex.quote('ln -sfn %s %s' % (d['path'], d['link'])))
        name = '%s-%s' % (c.dom, d['dev'])
        tpl = '%s/%s.img' % (TPL_DIR, name)
        open(tpl, 'w').write('NAME="%s"\nTYPE="OS"\nPERSISTENT="YES"\nSOURCE="%s"\nSIZE="%d"\nFORMAT="%s"\nDRIVER="%s"\nDEV_PREFIX="vd"\n'
                             % (name, d['link'], d['size_mb'], d['format'], d['format']))
        os.chmod(tpl, 0o644)
        d['image_id'] = one_id(c.one('oneimage create -d %s %s' % (c.img_ds, tpl)))
        f['images'].append(d['image_id'])

    # networks: one MAC-only lease per NIC on the vnet that sits on the same bridge
    nic_lines = []
    for n in f['nics']:
        if not n['managed']:
            continue
        # 29 Nov 2026: two hosts can have a bridge of the same name (br-lan0 on site-a and on the Site B host).
        # Only networks that belong to the cluster of THIS host are candidates.
        cid = ET.fromstring(c.one('onehost show -x %s' % c.host)).findtext('CLUSTER_ID')
        cand = [e.text for e in ET.fromstring(c.one('onecluster show -x %s' % cid)).findall('VNETS/ID')]
        vn = [v for v in cand if ET.fromstring(c.one('onevnet show -x %s' % v)).findtext('BRIDGE') == n['bridge']]
        if len(vn) != 1:
            raise SystemExit('expected exactly one OpenNebula network on bridge %s in cluster %s, found %s' % (n['bridge'], cid, vn))
        vn = vn[0]
        n['vnet_id'] = int(vn)
        have = c.one('onevnet show -x %s' % vn)
        if n['mac'] not in have.lower():
            c.one('onevnet addar %s --mac %s --size 1' % (vn, n['mac']))
        nic_lines.append('NIC=[NETWORK_ID="%s", MAC="%s"]' % (vn, n['mac']))

    disk_lines = ['DISK=[IMAGE_ID="%d", TARGET="%s"]' % (d['image_id'], d['dev']) for d in f['disks']]
    tpl = '%s/%s.vm' % (TPL_DIR, c.dom)
    open(tpl, 'w').write('\n'.join([
        'NAME="%s"' % c.dom,
        'CPU="%d"' % f['vcpu'], 'VCPU="%d"' % f['vcpu'], 'MEMORY="%d"' % f['memory_mb'],
        'OS=[ARCH="x86_64", MACHINE="%s", UUID="%s"]' % (f['machine'], uuid),
    ] + ([
        # only when the VM already had a console device: a VM without one gets none from OpenNebula either,
        # otherwise libvirt would add a video card the guest never had
        'GRAPHICS=[TYPE="vnc", LISTEN="%s"]' % os.environ.get('VNC_LISTEN', (gfx.get('listen') or '127.0.0.1')),
    ] if gfx is not None and gfx.get('type') == 'vnc' else []) + [
        'EMULATOR="%s"' % GUARD_EMULATOR,
        'GOLDEN_XML="%s/%s.xml on %s"' % (GOLDEN, uuid, c.host),
    ] + disk_lines + nic_lines) + '\n')
    os.chmod(tpl, 0o644)
    f['vm_id'] = one_id(c.one('onevm create --hold %s' % tpl))
    c.save(f)
    print('prep done: VM %d on hold, images %s, uuid %s' % (f['vm_id'], f['images'], uuid))


def wait_back(c, f, t0, label):
    wait = os.environ.get('WAIT_CMD')
    if wait:
        wait = wait.replace('{mac}', f['nics'][0]['mac'])
        if c.h('for i in $(seq 1 180); do %s && exit 0; sleep 1; done; echo late' % wait, check=False) == 'late':
            print('WARNING: the readiness check did not pass within 180 s; look at the guest before going on')
    print('%s: %.1f s' % (label, time.time() - t0))


def switch(c):
    f = c.load()
    f['was_running'] = c.h('virsh domstate %s' % c.dom).strip() == 'running'
    c.save(f)
    if f['was_running']:
        c.h('virsh dumpxml %s > %s/orig/%s.live.xml' % (c.dom, GOLDEN, c.dom))
    t0 = time.time()
    if f['was_running']:
        c.h('virsh shutdown %s >/dev/null; for i in $(seq 1 %d); do [ "$(virsh domstate %s)" = "shut off" ] && exit 0; sleep 1; done; exit 1'
            % (c.dom, int(os.environ.get('SHUTDOWN_WAIT', '300')), c.dom))
    elif c.h('virsh domstate %s' % c.dom).strip() != 'shut off':
        raise SystemExit('domain is neither running nor shut off; not touching it')
    if f['tpm']:
        c.h('tar -C /var/lib/libvirt/swtpm -czf %s/orig/%s.swtpm.tgz %s' % (GOLDEN, c.dom, f['uuid']))
    if f['nvram']:
        c.h('cp -a %s %s/orig/%s.nvram' % (shlex.quote(f['nvram']), GOLDEN, c.dom))
    flags = ('--keep-nvram ' if f['nvram'] else '') + ('--keep-tpm ' if f['tpm'] else '')
    c.h('virsh undefine %s %s' % (flags, c.dom))
    for p in f['files']:
        c.h('chown oneadmin:qemu %s && chmod 660 %s' % (shlex.quote(p), shlex.quote(p)))
    if not f['was_running']:
        # a VM that was shut off stays off: it is left on hold in OpenNebula and boots on its first start
        print('switch done: %s was shut off, left on hold as OpenNebula VM %d (not started)' % (c.dom, f['vm_id']))
        return
    c.one('onevm deploy %d %s %s' % (f['vm_id'], c.host, c.sys_ds))
    for _ in range(120):
        st = c.one("onevm show %d | awk '/^LCM_STATE/{print $3}'" % f['vm_id'])
        if st == 'RUNNING':
            break
        if 'FAIL' in st:
            raise SystemExit('deploy failed (%s): see /var/log/one/%d.log; run rollback' % (st, f['vm_id']))
        time.sleep(1)
    else:
        raise SystemExit('VM %d not RUNNING after 120 s (last state %s): see /var/log/one/%d.log; run rollback'
                         % (f['vm_id'], st, f['vm_id']))
    wait_back(c, f, t0, 'switch downtime (shutdown to service back)')


def rollback(c):
    f = c.load()
    t0 = time.time()
    vm = f['vm_id']
    state = c.one("onevm show %d | awk '/^STATE/{print $3}'" % vm, check=False)
    lcm = c.one("onevm show %d | awk '/^LCM_STATE/{print $3}'" % vm, check=False)
    if not state:
        # no answer is not "the VM is gone": without this, the libvirt copy could be started
        # while OpenNebula's copy of the same VM is still running
        raise SystemExit('OpenNebula did not answer for VM %d; nothing changed. Is oned up?' % vm)
    if lcm == 'RUNNING':
        c.one('onevm poweroff %d' % vm)
        for _ in range(180):
            if c.one("onevm show %d | awk '/^STATE/{print $3}'" % vm) == 'POWEROFF':
                break
            time.sleep(1)
        else:
            c.one('onevm poweroff --hard %d' % vm)
            time.sleep(5)
        c.one('onevm terminate %d' % vm)
    elif state in ('HOLD', 'PENDING'):
        c.one('onevm terminate %d' % vm)
    elif state and state != 'DONE':
        c.one('onevm recover --delete %d' % vm)
    for _ in range(60):
        if c.one("onevm show %d | awk '/^STATE/{print $3}'" % vm, check=False) in ('DONE', ''):
            break
        time.sleep(1)
    for p, o in f['owners'].items():
        uid, gid, mode = o.split(':')
        c.h('chown %s:%s %s && chmod %s %s' % (uid, gid, shlex.quote(p), mode, shlex.quote(p)))
    if c.h('virsh domstate %s 2>/dev/null' % c.dom, check=False) == '':
        c.h('virsh define %s/orig/%s.xml >/dev/null' % (GOLDEN, c.dom))
    if f['autostart']:
        c.h('virsh autostart %s >/dev/null' % c.dom)
    if f.get('was_running', True):
        c.h('virsh start %s >/dev/null' % c.dom)
        wait_back(c, f, t0, 'rollback downtime (stop to service back)')
    else:
        print('rollback: %s was shut off before the move, left shut off' % c.dom)
    # a fresh on-hold VM so the next switch needs no new prep
    f['vm_id'] = one_id(c.one('onevm create --hold %s/%s.vm' % (TPL_DIR, c.dom)))
    c.save(f)
    print('rollback done; new on-hold VM %d' % f['vm_id'])


def forget(c):
    """after a rollback: remove the OpenNebula side completely. Never touches a real disk."""
    f = c.load()
    if c.h('virsh dominfo %s >/dev/null 2>&1 && echo yes || echo no' % c.dom) != 'yes':
        raise SystemExit('refusing: %s is not a libvirt domain; roll it back first' % c.dom)
    c.one('onevm terminate %d' % f['vm_id'], check=False)
    # terminate is asynchronous; an image still attached to a VM cannot be deleted
    for _ in range(60):
        if c.one("onevm show %d | awk '/^STATE/{print $3}'" % f['vm_id'], check=False) in ('DONE', ''):
            break
        time.sleep(1)
    for d in f['disks']:
        # 1. the datastore entry must be a symbolic link to the real disk, and the real disk must exist
        if c.h('test -L %s && readlink %s' % (d['link'], d['link'])) != d['path']:
            raise SystemExit('refusing: %s is not a link to %s' % (d['link'], d['path']))
        c.h('test -f %s' % shlex.quote(d['path']))
        # 2. remove the link ourselves (unlink never follows it), then drop the image record.
        #    The stock "rm" driver is not used: with front-end and host on one machine it refuses
        #    the source path anyway ("Bad formed or unavailable Image source") and leaves the image in "err".
        c.h('unlink %s; rm -rf %s.snap %s.md5sum' % (d['link'], d['link'], d['link']))
        c.one('oneimage delete --force %d' % d['image_id'], check=False)
        for _ in range(60):
            if c.one('oneimage show %d 2>/dev/null' % d['image_id'], check=False) == '':
                break
            time.sleep(1)
        else:
            raise SystemExit('image %d still exists; see: oneimage show %d' % (d['image_id'], d['image_id']))
        c.h('test -f %s' % shlex.quote(d['path']))
    c.h('rm -f %s/%s.xml' % (GOLDEN, f['uuid']))
    c.h('mv %s %s.forgotten' % (c.facts_path(), c.facts_path()))
    print('forgotten: images %s removed from OpenNebula, links removed, real disks untouched' % f['images'])


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] not in ('prep', 'switch', 'rollback', 'forget'):
        raise SystemExit(__doc__)
    ctx = Ctx(sys.argv[2], sys.argv[3])
    {'prep': prep, 'switch': switch, 'rollback': rollback, 'forget': forget}[sys.argv[1]](ctx)
