#!/usr/bin/env python3

import argparse
import glob
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta

def run_rc(cmd, timeout=15):
    if isinstance(cmd, str):
        cmd = cmd.split()
    if not shutil.which(cmd[0]):
        return (127, '', '')
    try:
        out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, env=dict(os.environ, LC_ALL='C', LANG='C'))
        return (out.returncode, out.stdout.decode('utf-8', 'replace'), out.stderr.decode('utf-8', 'replace'))
    except Exception as e:
        return (1, '', str(e))

def run(cmd, timeout=15):
    return run_rc(cmd, timeout)[1]

def read_file(path, default=''):
    try:
        with open(path, 'r', errors='replace') as f:
            return f.read()
    except Exception:
        return default

def human(nbytes, suffix='B'):
    try:
        n = float(nbytes)
    except (TypeError, ValueError):
        return '?'
    for unit in ['', 'Ki', 'Mi', 'Gi', 'Ti', 'Pi']:
        if abs(n) < 1024.0:
            return '%.1f %s%s' % (n, unit, suffix)
        n /= 1024.0
    return '%.1f Ei%s' % (n, suffix)

def is_root():
    return hasattr(os, 'geteuid') and os.geteuid() == 0

def get_os():
    info = {}
    osr = {}
    for line in read_file('/etc/os-release').splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            osr[k] = v.strip().strip('"')
    info['nome'] = osr.get('PRETTY_NAME') or '%s %s' % (osr.get('NAME', '?'), osr.get('VERSION', ''))
    info['id'] = osr.get('ID', '')
    info['versao'] = osr.get('VERSION_ID', '')
    info['kernel'] = platform.release()
    info['arquitetura'] = platform.machine()
    info['hostname'] = socket.getfqdn() or socket.gethostname()
    virt = run(['systemd-detect-virt']).strip()
    info['virtualizacao'] = virt if virt and virt != 'none' else 'físico (bare metal)'
    vendor = read_file('/sys/class/dmi/id/sys_vendor').strip()
    product = read_file('/sys/class/dmi/id/product_name').strip()
    if vendor or product:
        info['hardware'] = ('%s %s' % (vendor, product)).strip()
    return info

def get_uptime():
    try:
        secs = float(read_file('/proc/uptime').split()[0])
    except Exception:
        return {}
    boot = datetime.now() - timedelta(seconds=secs)
    d, rem = divmod(int(secs), 86400)
    h, rem = divmod(rem, 3600)
    m, _ = divmod(rem, 60)
    return {'segundos': int(secs), 'dias': round(secs / 86400.0, 2), 'texto': '%d dias, %d horas, %d minutos' % (d, h, m), 'ligado_desde': boot.strftime('%Y-%m-%d %H:%M:%S')}

def get_cpu():
    cpu = {}
    lscpu = {}
    for line in run(['lscpu']).splitlines():
        if ':' in line:
            k, v = line.split(':', 1)
            lscpu[k.strip()] = v.strip()
    models, phys_ids, cores_per = ([], set(), {})
    cur_phys = '0'
    for line in read_file('/proc/cpuinfo').splitlines():
        if ':' not in line:
            continue
        k, v = [x.strip() for x in line.split(':', 1)]
        if k in ('model name', 'Model', 'cpu model', 'Hardware') and v:
            models.append(v)
        elif k == 'physical id':
            cur_phys = v
            phys_ids.add(v)
        elif k == 'cpu cores':
            cores_per[cur_phys] = int(v)
    threads = os.cpu_count() or 0
    model = lscpu.get('Model name') or (models[0] if models else platform.processor() or '?')
    sockets = int(lscpu.get('Socket(s)', 0) or 0) or len(phys_ids) or 1
    cps = int(lscpu.get('Core(s) per socket', 0) or 0) or (list(cores_per.values())[0] if cores_per else 0)
    tpc = int(lscpu.get('Thread(s) per core', 0) or 0)
    cpu['modelo'] = model
    cpu['fabricante'] = lscpu.get('Vendor ID', '')
    cpu['sockets_fisicos'] = sockets
    cpu['nucleos_por_socket'] = cps or None
    cpu['nucleos_totais'] = cps * sockets if cps else None
    cpu['threads_por_nucleo'] = tpc or None
    cpu['threads_logicas'] = threads
    cpu['mhz_max'] = lscpu.get('CPU max MHz') or lscpu.get('CPU MHz') or ''
    cpu['cache_l3'] = lscpu.get('L3 cache', '')
    cpu['numa_nodes'] = lscpu.get('NUMA node(s)', '')
    cpu['virtualizacao_hw'] = lscpu.get('Virtualization', '')
    distinct = sorted(set(models))
    if len(distinct) > 1:
        cpu['modelos_distintos'] = distinct
    return cpu

def get_memory():
    mi = {}
    for line in read_file('/proc/meminfo').splitlines():
        parts = line.split()
        if len(parts) >= 2:
            mi[parts[0].rstrip(':')] = int(parts[1]) * 1024
    total = mi.get('MemTotal', 0)
    avail = mi.get('MemAvailable', mi.get('MemFree', 0))
    used = total - avail
    mem = {'total': human(total), 'usada': human(used), 'disponivel': human(avail), 'uso_percent': round(used * 100.0 / total, 1) if total else None, 'swap_total': human(mi.get('SwapTotal', 0)), 'swap_usada': human(mi.get('SwapTotal', 0) - mi.get('SwapFree', 0)), 'total_bytes': total}
    if is_root() and shutil.which('dmidecode'):
        dimms, cur = ([], None)
        slots_total = 0
        for line in run(['dmidecode', '-t', 'memory']).splitlines():
            s = line.strip()
            if s == 'Memory Device':
                cur = {}
                dimms.append(cur)
                slots_total += 1
            elif cur is not None and ':' in s:
                k, v = [x.strip() for x in s.split(':', 1)]
                if k in ('Size', 'Type', 'Speed', 'Configured Memory Speed', 'Manufacturer', 'Part Number', 'Locator'):
                    cur[k] = v
            elif s.startswith('Maximum Capacity:'):
                mem['capacidade_maxima'] = s.split(':', 1)[1].strip()
        installed = [d for d in dimms if d.get('Size') and 'No Module' not in d.get('Size', '')]
        mem['slots_totais'] = slots_total
        mem['slots_ocupados'] = len(installed)
        mem['pentes'] = ['%s: %s %s %s (%s %s)' % (d.get('Locator', '?'), d.get('Size', '?'), d.get('Type', ''), d.get('Configured Memory Speed') or d.get('Speed', ''), d.get('Manufacturer', ''), d.get('Part Number', '')).replace('  ', ' ').strip() for d in installed]
    return mem

def get_disks():
    disks = []
    out = run(['lsblk', '-J', '-b', '-o', 'NAME,TYPE,SIZE,MODEL,SERIAL,ROTA,TRAN,MOUNTPOINT,FSTYPE'])
    data = {}
    if out:
        try:
            data = json.loads(out)
        except ValueError:
            data = {}

    def walk_children(dev, acc, level=1):
        for ch in dev.get('children', []) or []:
            acc.append({'nome': ch.get('name'), 'tipo': ch.get('type'), 'tamanho': human(ch.get('size') or 0), 'fs': ch.get('fstype') or '', 'montado_em': ch.get('mountpoint') or '', 'nivel': level})
            walk_children(ch, acc, level + 1)
    for dev in data.get('blockdevices', []):
        if dev.get('type') != 'disk':
            continue
        name = dev.get('name', '')
        if name.startswith(('zram', 'loop', 'ram')):
            continue
        rota = dev.get('rota')
        rota = str(rota).lower() in ('1', 'true')
        tran = (dev.get('tran') or '').lower()
        if name.startswith('nvme') or tran == 'nvme':
            media = 'SSD NVMe'
        elif rota:
            media = 'HDD'
        else:
            media = 'SSD'
        children = []
        walk_children(dev, children)
        disk = {'dispositivo': '/dev/' + name, 'modelo': (dev.get('model') or '').strip() or '?', 'serial': (dev.get('serial') or '').strip(), 'tamanho': human(dev.get('size') or 0), 'tamanho_bytes': dev.get('size') or 0, 'tipo': media, 'interface': tran.upper() if tran else '', 'particoes': children}
        if is_root() and shutil.which('smartctl'):
            sm = run(['smartctl', '-H', '/dev/' + name])
            m = re.search('(overall-health.*?:|SMART Health Status:)\\s*(\\S+)', sm)
            if m:
                disk['smart'] = m.group(2)
        disks.append(disk)
    if not data:
        for name in sorted(os.listdir('/sys/block')):
            if name.startswith(('loop', 'ram', 'zram', 'dm-', 'md', 'sr')):
                continue
            size = int(read_file('/sys/block/%s/size' % name, '0').strip() or 0) * 512
            rota = read_file('/sys/block/%s/queue/rotational' % name).strip() == '1'
            disks.append({'dispositivo': '/dev/' + name, 'modelo': read_file('/sys/block/%s/device/model' % name).strip() or '?', 'tamanho': human(size), 'tamanho_bytes': size, 'tipo': 'HDD' if rota else 'SSD NVMe' if name.startswith('nvme') else 'SSD', 'particoes': []})
    return disks

def get_filesystems():
    fs = []
    seen = set()
    for line in read_file('/proc/mounts').splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        dev, mnt, fstype = (parts[0], parts[1], parts[2])
        if not dev.startswith('/dev/') or mnt in seen:
            continue
        if fstype in ('squashfs', 'iso9660'):
            continue
        seen.add(mnt)
        try:
            st = os.statvfs(mnt)
        except OSError:
            continue
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        if total == 0:
            continue
        used = total - st.f_bfree * st.f_frsize
        fs.append({'montagem': mnt, 'dispositivo': dev, 'tipo': fstype, 'total': human(total), 'usado': human(used), 'livre': human(free), 'uso_percent': round(used * 100.0 / total, 1)})
    return fs

def get_raid():
    raid = {'software': [], 'hardware': [], 'observacoes': []}
    mdstat = read_file('/proc/mdstat')
    lines = mdstat.splitlines()
    for i, line in enumerate(lines):
        m = re.match('^(md\\S+)\\s*:\\s*(\\S+)\\s+(?:\\((?:auto-)?read-only\\)\\s+)?(raid\\d+|linear|multipath)?\\s*(.*)$', line)
        if not m:
            continue
        name, state, level, members = m.groups()
        status_line = lines[i + 1] if i + 1 < len(lines) else ''
        st = re.search('\\[(\\d+)/(\\d+)\\]\\s*\\[([U_]+)\\]', status_line)
        entry = {'tipo': 'mdadm', 'dispositivo': '/dev/' + name, 'nivel': (level or '?').upper(), 'estado': state, 'membros': re.findall('(\\w+)\\[\\d+\\]', members)}
        if st:
            entry['discos_ativos'] = '%s/%s' % (st.group(2), st.group(1))
            entry['saude'] = 'OK' if '_' not in st.group(3) else 'DEGRADADO (%s)' % st.group(3)
        nxt = lines[i + 2] if i + 2 < len(lines) else ''
        prog = re.search('(recovery|resync|reshape|check)\\s*=\\s*([\\d.]+%)', nxt)
        if prog:
            entry['progresso'] = '%s %s' % prog.groups()
        if is_root() and shutil.which('mdadm'):
            det = run(['mdadm', '--detail', '/dev/' + name])
            m2 = re.search('Array Size\\s*:\\s*\\d+\\s*\\(([^)]+)\\)', det)
            if m2:
                entry['tamanho'] = m2.group(1)
        raid['software'].append(entry)
    if is_root() and shutil.which('lvs'):
        out = run(['lvs', '--noheadings', '-o', 'lv_name,vg_name,segtype,lv_size,sync_percent'])
        for line in out.splitlines():
            p = line.split()
            if len(p) >= 4 and p[2].startswith(('raid', 'mirror')):
                raid['software'].append({'tipo': 'LVM', 'dispositivo': '%s/%s' % (p[1], p[0]), 'nivel': p[2].upper(), 'tamanho': p[3], 'sincronizado': p[4] + '%' if len(p) > 4 else ''})
    if shutil.which('zpool'):
        out = run(['zpool', 'status'])
        pool = None
        for line in out.splitlines():
            s = line.strip()
            if s.startswith('pool:'):
                pool = {'tipo': 'ZFS', 'dispositivo': s.split(':', 1)[1].strip(), 'nivel': [], 'estado': ''}
                raid['software'].append(pool)
            elif pool and s.startswith('state:'):
                pool['estado'] = s.split(':', 1)[1].strip()
            elif pool and re.match('^(mirror|raidz\\d?|draid\\d?)', s):
                pool['nivel'].append(s.split()[0])
        for p in raid['software']:
            if p.get('tipo') == 'ZFS':
                p['nivel'] = ', '.join(p['nivel']) or 'stripe/single'
    if is_root() and shutil.which('btrfs'):
        for f in get_filesystems():
            if f['tipo'] == 'btrfs':
                out = run(['btrfs', 'filesystem', 'df', f['montagem']])
                m = re.search('Data,\\s*(\\w+)', out)
                if m and m.group(1).lower() not in ('single', 'dup'):
                    raid['software'].append({'tipo': 'Btrfs', 'dispositivo': f['montagem'], 'nivel': m.group(1).upper()})
    lspci = run(['lspci'])
    for line in lspci.splitlines():
        if re.search('RAID bus controller|MegaRAID|Smart Array|PERC|Adaptec|SAS.*RAID', line, re.I):
            raid['hardware'].append({'controladora': line.split(': ', 1)[-1].strip()})
    hw_tools = [('storcli64', ['storcli64', '/call', '/vall', 'show']), ('storcli', ['storcli', '/call', '/vall', 'show']), ('perccli64', ['perccli64', '/call', '/vall', 'show']), ('perccli', ['perccli', '/call', '/vall', 'show'])]
    found_tool = False
    if is_root():
        for name, cmd in hw_tools:
            if shutil.which(name):
                out = run(cmd, timeout=30)
                vols = []
                for line in out.splitlines():
                    m = re.match('^\\s*(\\d+/\\d+)\\s+(RAID\\d+)\\s+(\\S+)\\s+\\S+\\s+\\S+\\s+\\S+\\s+\\S+\\s+\\S+\\s+([\\d.]+\\s*[KMGT]B)', line)
                    if m:
                        vols.append({'vd': m.group(1), 'nivel': m.group(2), 'estado': m.group(3), 'tamanho': m.group(4)})
                raid['hardware'].append({'ferramenta': name, 'volumes': vols or 'ver saída de: ' + ' '.join(cmd)})
                found_tool = True
                break
        if not found_tool and shutil.which('ssacli'):
            out = run(['ssacli', 'ctrl', 'all', 'show', 'config'], timeout=30)
            vols = re.findall('logicaldrive\\s+(\\d+)\\s+\\(([^)]*)\\)', out)
            raid['hardware'].append({'ferramenta': 'ssacli (HPE)', 'volumes': [{'ld': v[0], 'detalhe': v[1]} for v in vols]})
            found_tool = True
        if not found_tool and shutil.which('arcconf'):
            out = run(['arcconf', 'getconfig', '1', 'ld'], timeout=30)
            lv = re.findall('RAID level\\s*:\\s*(\\S+)', out)
            raid['hardware'].append({'ferramenta': 'arcconf (Adaptec)', 'niveis': lv})
            found_tool = True
    for d in get_disks_cache():
        if re.search('PERC|MR\\d|MegaRAID|LOGICAL VOLUME|Virtual Disk|RAID', d.get('modelo', ''), re.I):
            raid['hardware'].append({'volume_logico': d['dispositivo'], 'modelo': d['modelo'], 'tamanho': d['tamanho']})
    if raid['hardware'] and (not found_tool):
        raid['observacoes'].append('Controladora RAID de hardware detectada. Para ver o nível exato (RAID 1/5/6/10), instale o utilitário do fabricante (storcli/perccli/ssacli/arcconf) e rode como root.')
    if not raid['software'] and (not raid['hardware']):
        raid['observacoes'].append('Nenhum RAID detectado (discos independentes / JBOD).')
    if not is_root():
        raid['observacoes'].append('Executando sem root: detalhes de LVM, controladoras e tamanhos podem faltar.')
    return raid
_DISKS_CACHE = None

def get_disks_cache():
    global _DISKS_CACHE
    if _DISKS_CACHE is None:
        _DISKS_CACHE = get_disks()
    return _DISKS_CACHE

def _cpu_times():
    line = read_file('/proc/stat').splitlines()[0].split()
    vals = [int(x) for x in line[1:]]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    return (sum(vals), idle)

def _diskstats():
    stats = {}
    for line in read_file('/proc/diskstats').splitlines():
        p = line.split()
        if len(p) < 14:
            continue
        name = p[2]
        if not os.path.exists('/sys/block/%s' % name):
            continue
        if name.startswith(('loop', 'ram', 'zram')):
            continue
        stats[name] = (int(p[5]) * 512, int(p[9]) * 512, int(p[12]))
    return stats

def get_performance(interval=2.0):
    perf = {}
    try:
        l1, l5, l15 = os.getloadavg()
        perf['carga_1_5_15min'] = '%.2f / %.2f / %.2f' % (l1, l5, l15)
        ncpu = os.cpu_count() or 1
        perf['carga_por_cpu'] = round(l1 / ncpu, 2)
    except OSError:
        pass
    t1, i1 = _cpu_times()
    d1 = _diskstats()
    time.sleep(interval)
    t2, i2 = _cpu_times()
    d2 = _diskstats()
    dt = t2 - t1
    perf['uso_cpu_percent'] = round((1 - (i2 - i1) / float(dt)) * 100, 1) if dt else None
    io = []
    for name in d2:
        if name not in d1:
            continue
        r = (d2[name][0] - d1[name][0]) / interval
        w = (d2[name][1] - d1[name][1]) / interval
        busy = min(100.0, (d2[name][2] - d1[name][2]) / (interval * 10.0))
        io.append({'disco': name, 'leitura_s': human(r) + '/s', 'escrita_s': human(w) + '/s', 'ocupacao_percent': round(busy, 1)})
    perf['io_discos'] = io
    top = run(['ps', '-eo', 'pid,comm,%cpu,%mem', '--sort=-%cpu']).splitlines()[1:6]
    perf['top_processos_cpu'] = [' '.join(l.split()) for l in top]
    temps = []
    base = '/sys/class/thermal'
    if os.path.isdir(base):
        for z in sorted(os.listdir(base)):
            t = read_file(os.path.join(base, z, 'temp')).strip()
            typ = read_file(os.path.join(base, z, 'type')).strip()
            if t.isdigit() and int(t) > 0:
                temps.append('%s: %.1f °C' % (typ or z, int(t) / 1000.0))
    if temps:
        perf['temperaturas'] = temps
    return perf

def bench_cpu(seconds=3.0):
    end = time.perf_counter() + seconds
    n = 0
    x = 0
    while time.perf_counter() < end:
        for i in range(10000):
            x = (x * 31 + i) % 1000003
        n += 10000
    return {'ops_por_segundo_1_thread': int(n / seconds)}

def bench_disk(path=None, size_mb=256):
    path = path or tempfile.gettempdir()
    st = os.statvfs(path)
    if st.f_bavail * st.f_frsize < size_mb * 1024 * 1024 * 2:
        return {'erro': 'espaço insuficiente em %s' % path}
    fname = os.path.join(path, '.server_info_bench_%d' % os.getpid())
    block = os.urandom(1024 * 1024)
    res = {'local': path, 'tamanho_teste': '%d MiB' % size_mb}
    try:
        t0 = time.perf_counter()
        with open(fname, 'wb', buffering=0) as f:
            for _ in range(size_mb):
                f.write(block)
            os.fsync(f.fileno())
        tw = time.perf_counter() - t0
        res['escrita_MBps'] = round(size_mb / tw, 1)
        if is_root():
            try:
                with open('/proc/sys/vm/drop_caches', 'w') as dc:
                    dc.write('3\n')
            except Exception:
                pass
        else:
            res['obs'] = 'leitura pode estar em cache (rode como root para resultado real)'
        t0 = time.perf_counter()
        with open(fname, 'rb', buffering=0) as f:
            while f.read(1024 * 1024):
                pass
        tr = time.perf_counter() - t0
        res['leitura_MBps'] = round(size_mb / tr, 1)
    except Exception as e:
        res['erro'] = str(e)
    finally:
        try:
            os.remove(fname)
        except OSError:
            pass
    return res

def service_state(names):
    for n in names:
        rc, out, _ = run_rc(['systemctl', 'show', '-p', 'LoadState,ActiveState,UnitFileState', n])
        if rc != 0 or not out:
            continue
        props = dict((l.split('=', 1) for l in out.splitlines() if '=' in l))
        if props.get('LoadState') in ('not-found', '', None):
            continue
        return {'servico': n, 'ativo': props.get('ActiveState', ''), 'inicia_no_boot': props.get('UnitFileState', '')}
    return {}

def get_network():
    net = {'interfaces': [], 'gateway': '', 'dns': [], 'ip_principal': ''}
    data = []
    out = run(['ip', '-j', 'addr'])
    if out:
        try:
            data = json.loads(out)
        except ValueError:
            data = []
    for itf in data:
        name = itf.get('ifname', '')
        if name == 'lo' or name.startswith('veth'):
            continue
        addrs = itf.get('addr_info', []) or []
        ipv4 = ['%s/%s' % (a.get('local'), a.get('prefixlen')) for a in addrs if a.get('family') == 'inet']
        ipv6 = ['%s/%s' % (a.get('local'), a.get('prefixlen')) for a in addrs if a.get('family') == 'inet6' and a.get('scope') == 'global']
        speed = read_file('/sys/class/net/%s/speed' % name).strip()
        net['interfaces'].append({'interface': name, 'estado': itf.get('operstate', ''), 'mac': itf.get('address', ''), 'ipv4': ipv4, 'ipv6': ipv6, 'velocidade': speed + ' Mb/s' if speed.isdigit() and int(speed) > 0 else ''})
    if not data:
        ips = run(['hostname', '-I']).split()
        if ips:
            net['interfaces'].append({'interface': '?', 'estado': '', 'mac': '', 'ipv4': [i for i in ips if ':' not in i], 'ipv6': [i for i in ips if ':' in i], 'velocidade': ''})
    out = run(['ip', '-j', 'route', 'show', 'default'])
    try:
        routes = json.loads(out) if out else []
        if routes:
            net['gateway'] = '%s (%s)' % (routes[0].get('gateway', '?'), routes[0].get('dev', '?'))
    except ValueError:
        pass
    dns = re.findall('^\\s*nameserver\\s+(\\S+)', read_file('/etc/resolv.conf'), re.M)
    if not dns or all((d.startswith('127.') for d in dns)):
        real = re.findall('(?:\\d{1,3}\\.){3}\\d{1,3}|[0-9a-fA-F:]{3,}:[0-9a-fA-F]+', run(['resolvectl', 'dns']))
        if real:
            dns = sorted(set(real))
    net['dns'] = dns
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        net['ip_principal'] = s.getsockname()[0]
        s.close()
    except Exception:
        pass
    return net

def get_docker():
    res = {'engines': []}
    for eng in ('docker', 'podman'):
        if not shutil.which(eng):
            continue
        info = {'engine': eng, 'versao': run([eng, '--version']).strip()}
        svc = service_state(['docker']) if eng == 'docker' else {}
        if svc:
            info['servico_ativo'] = svc['ativo']
            info['inicia_no_boot'] = svc['inicia_no_boot']
        rc, out, err = run_rc([eng, 'ps', '-a', '--format', '{{.Names}}|{{.Image}}|{{.Status}}|{{.Ports}}'])
        if rc != 0:
            e = err.lower()
            if 'permission denied' in e:
                info['erro'] = 'sem permissão (rode com sudo ou adicione o usuário ao grupo docker)'
            elif 'cannot connect' in e or 'failed to connect' in e or 'daemon running' in e or 'daemon is running' in e:
                info['erro'] = 'daemon não está em execução'
            else:
                info['erro'] = err.strip().splitlines()[-1] if err.strip() else 'falha ao consultar'
        else:
            conts = []
            for line in out.splitlines():
                p = line.split('|')
                if len(p) >= 3:
                    conts.append({'nome': p[0], 'imagem': p[1], 'status': p[2], 'portas': p[3] if len(p) > 3 else ''})
            info['containers_total'] = len(conts)
            info['containers_rodando'] = sum((1 for c in conts if c['status'].startswith('Up')))
            info['containers'] = conts
            imgs = run([eng, 'images', '-q'])
            info['imagens'] = len(set(imgs.split()))
        res['engines'].append(info)
    res['instalado'] = bool(res['engines'])
    return res

def _sshd_config_files():
    files, seen = [], set()

    def add(path):
        for p in sorted(glob.glob(path)):
            if p in seen:
                continue
            seen.add(p)
            for line in read_file(p).splitlines():
                s = line.strip()
                if s.lower().startswith('include '):
                    inc = s.split(None, 1)[1]
                    if not inc.startswith('/'):
                        inc = '/etc/ssh/' + inc
                    for part in inc.split():
                        add(part)
                else:
                    files.append(s)
    add('/etc/ssh/sshd_config')
    return files

def get_ssh():
    ssh = {}
    sshd = shutil.which('sshd') or ('/usr/sbin/sshd' if os.path.exists('/usr/sbin/sshd') else '')
    ssh['servidor_instalado'] = bool(sshd)
    ssh['cliente'] = run_rc(['ssh', '-V'])[2].strip()
    svc = service_state(['sshd', 'ssh'])
    if svc:
        ssh.update(svc)
    cfg = {}
    keys = ('port', 'listenaddress', 'permitrootlogin', 'passwordauthentication', 'pubkeyauthentication')
    out = run([sshd, '-T']) if sshd and is_root() else ''
    if out:
        for line in out.splitlines():
            p = line.split(None, 1)
            if len(p) == 2 and p[0] in keys:
                cfg.setdefault(p[0], []).append(p[1])
    else:
        for s in _sshd_config_files():
            if not s or s.startswith('#'):
                continue
            if s.lower().startswith('match '):
                break
            p = s.split(None, 1)
            if len(p) == 2 and p[0].lower() in keys:
                k = p[0].lower()
                if k in ('port', 'listenaddress'):
                    cfg.setdefault(k, []).append(p[1])
                elif k not in cfg:
                    cfg[k] = [p[1]]
    ports = cfg.get('port') or ['22']
    ssh['portas'] = ports
    ssh['permite_login_root'] = (cfg.get('permitrootlogin') or ['padrão (prohibit-password)'])[0]
    ssh['autenticacao_senha'] = (cfg.get('passwordauthentication') or ['padrão (yes)'])[0]
    ssh['autenticacao_chave'] = (cfg.get('pubkeyauthentication') or ['padrão (yes)'])[0]
    listening = []
    for line in run(['ss', '-Htln']).splitlines():
        p = line.split()
        if len(p) >= 4 and p[3].rsplit(':', 1)[-1] in ports:
            listening.append(p[3])
    ssh['escutando_em'] = listening
    sess = [l for l in run(['who']).splitlines() if re.search('\\(\\d{1,3}(\\.\\d{1,3}){3}\\)|\\([0-9a-f:]+:[0-9a-f]+\\)', l)]
    ssh['sessoes_remotas'] = len(sess)
    return ssh

def collect(args):
    data = {'gerado_em': datetime.now().strftime('%Y-%m-%d %H:%M:%S'), 'executado_como_root': is_root(), 'sistema': get_os(), 'uptime': get_uptime(), 'cpu': get_cpu(), 'memoria': get_memory(), 'discos': get_disks_cache(), 'filesystems': get_filesystems(), 'raid': get_raid(), 'rede': get_network(), 'ssh': get_ssh(), 'docker': get_docker(), 'desempenho': get_performance(args.interval)}
    data['resumo_discos'] = {'quantidade': len(data['discos']), 'capacidade_total': human(sum((d.get('tamanho_bytes', 0) for d in data['discos'])))}
    if args.bench:
        data['benchmark'] = {'cpu': bench_cpu(), 'disco': bench_disk(args.bench_path, args.bench_size)}
    return data

def fmt_text(d):
    L = []
    sep = '=' * 70

    def title(t):
        L.append('')
        L.append(sep)
        L.append('  ' + t)
        L.append(sep)

    def kv(k, v):
        if v not in (None, '', [], {}):
            L.append('  %-26s %s' % (k + ':', v))
    L.append(sep)
    L.append('  RELATÓRIO DO SERVIDOR - %s' % d['sistema'].get('hostname', ''))
    L.append('  Gerado em %s%s' % (d['gerado_em'], '' if d['executado_como_root'] else '  (sem root: alguns dados limitados)'))
    L.append(sep)
    s = d['sistema']
    title('SISTEMA OPERACIONAL')
    kv('Sistema', s.get('nome'))
    kv('Kernel', s.get('kernel'))
    kv('Arquitetura', s.get('arquitetura'))
    kv('Hardware', s.get('hardware'))
    kv('Ambiente', s.get('virtualizacao'))
    u = d['uptime']
    title('TEMPO LIGADO')
    kv('Dias ligado', u.get('dias'))
    kv('Uptime', u.get('texto'))
    kv('Ligado desde', u.get('ligado_desde'))
    c = d['cpu']
    title('PROCESSADOR(ES)')
    kv('Modelo', c.get('modelo'))
    if c.get('modelos_distintos'):
        for m in c['modelos_distintos']:
            L.append('    - ' + m)
    kv('Fabricante', c.get('fabricante'))
    kv('Processadores físicos', c.get('sockets_fisicos'))
    kv('Núcleos por processador', c.get('nucleos_por_socket'))
    kv('Núcleos totais', c.get('nucleos_totais'))
    kv('Threads lógicas', c.get('threads_logicas'))
    kv('Frequência máx. (MHz)', c.get('mhz_max'))
    kv('Cache L3', c.get('cache_l3'))
    kv('Nós NUMA', c.get('numa_nodes'))
    kv('Virtualização (HW)', c.get('virtualizacao_hw'))
    m = d['memoria']
    title('MEMÓRIA')
    kv('Total', m.get('total'))
    kv('Usada', '%s (%s%%)' % (m.get('usada'), m.get('uso_percent')))
    kv('Disponível', m.get('disponivel'))
    kv('Swap', '%s usada de %s' % (m.get('swap_usada'), m.get('swap_total')))
    kv('Capacidade máxima', m.get('capacidade_maxima'))
    if 'slots_totais' in m:
        kv('Slots ocupados', '%s de %s' % (m.get('slots_ocupados'), m.get('slots_totais')))
        for p in m.get('pentes', []):
            L.append('    - ' + p)
    title('DISCOS (%d encontrados, %s no total)' % (d['resumo_discos']['quantidade'], d['resumo_discos']['capacidade_total']))
    for disk in d['discos']:
        line = '  %-14s %-10s %-9s %-6s %s' % (disk['dispositivo'], disk['tamanho'], disk['tipo'], disk.get('interface', ''), disk['modelo'])
        if disk.get('smart'):
            line += '  [SMART: %s]' % disk['smart']
        L.append(line)
        for p in disk.get('particoes', []):
            L.append('  %s└─ %-10s %-6s %-10s %-6s %s' % ('   ' * p['nivel'], p['nome'], p['tipo'], p['tamanho'], p['fs'], p['montado_em']))
    if d['filesystems']:
        L.append('')
        L.append('  Uso dos sistemas de arquivos:')
        for f in d['filesystems']:
            L.append('    %-22s %-6s %9s total  %9s livre  %5.1f%% usado' % (f['montagem'], f['tipo'], f['total'], f['livre'], f['uso_percent']))
    r = d['raid']
    title('RAID')
    if r['software']:
        L.append('  RAID por software:')
        for e in r['software']:
            extras = ', '.join(('%s=%s' % (k, v) for k, v in e.items() if k not in ('tipo', 'dispositivo', 'nivel') and v not in ('', [], None)))
            L.append('    [%s] %s  nível: %s  %s' % (e.get('tipo'), e.get('dispositivo'), e.get('nivel'), extras))
    if r['hardware']:
        L.append('  RAID por hardware:')
        for e in r['hardware']:
            L.append('    ' + ', '.join(('%s: %s' % (k, v) for k, v in e.items())))
    for o in r['observacoes']:
        L.append('  * ' + o)
    n = d['rede']
    title('REDE E ENDEREÇOS IP')
    kv('IP principal', n.get('ip_principal'))
    kv('Gateway padrão', n.get('gateway'))
    kv('DNS', ', '.join(n.get('dns', [])))
    for i in n.get('interfaces', []):
        L.append('')
        L.append('  %-14s estado: %-8s MAC: %s %s' % (i['interface'], i['estado'], i['mac'], ('velocidade: ' + i['velocidade']) if i['velocidade'] else ''))
        for ip in i['ipv4']:
            L.append('    IPv4: ' + ip)
        for ip in i['ipv6']:
            L.append('    IPv6: ' + ip)
        if not i['ipv4'] and (not i['ipv6']):
            L.append('    (sem IP configurado)')
    sh = d['ssh']
    title('SSH')
    kv('Servidor SSH instalado', 'sim' if sh.get('servidor_instalado') else 'não')
    kv('Cliente SSH', sh.get('cliente'))
    if sh.get('servico'):
        kv('Serviço', '%s (%s, boot: %s)' % (sh['servico'], sh.get('ativo'), sh.get('inicia_no_boot')))
    if sh.get('servidor_instalado'):
        kv('Porta(s)', ', '.join(sh.get('portas', [])))
        kv('Escutando em', ', '.join(sh.get('escutando_em', [])) or 'não está escutando')
        kv('Login como root', sh.get('permite_login_root'))
        kv('Autenticação por senha', sh.get('autenticacao_senha'))
        kv('Autenticação por chave', sh.get('autenticacao_chave'))
        kv('Sessões remotas ativas', sh.get('sessoes_remotas'))
    dk = d['docker']
    title('DOCKER / CONTAINERS')
    if not dk.get('instalado'):
        L.append('  Docker/Podman não instalado.')
    for e in dk.get('engines', []):
        kv('Engine', e.get('engine'))
        kv('Versão', e.get('versao'))
        if 'servico_ativo' in e:
            kv('Serviço', '%s (boot: %s)' % (e['servico_ativo'], e.get('inicia_no_boot')))
        if e.get('erro'):
            kv('Containers', e['erro'])
        else:
            kv('Containers', '%s rodando de %s' % (e.get('containers_rodando'), e.get('containers_total')))
            kv('Imagens', e.get('imagens'))
            for c in e.get('containers', []):
                L.append('    - %-20s %-30s %s %s' % (c['nome'], c['imagem'], c['status'], c['portas']))
        L.append('')
    p = d['desempenho']
    title('DESEMPENHO (amostra atual)')
    kv('Carga 1/5/15 min', p.get('carga_1_5_15min'))
    kv('Carga por CPU', p.get('carga_por_cpu'))
    kv('Uso de CPU', '%s%%' % p.get('uso_cpu_percent'))
    kv('Uso de memória', '%s%%' % m.get('uso_percent'))
    if p.get('io_discos'):
        L.append('  I/O de disco:')
        for io in p['io_discos']:
            L.append('    %-10s leitura %-14s escrita %-14s ocupação %s%%' % (io['disco'], io['leitura_s'], io['escrita_s'], io['ocupacao_percent']))
    if p.get('temperaturas'):
        L.append('  Temperaturas:')
        for t in p['temperaturas']:
            L.append('    ' + t)
    if p.get('top_processos_cpu'):
        L.append('  Top 5 processos (CPU):  PID COMANDO %CPU %MEM')
        for t in p['top_processos_cpu']:
            L.append('    ' + t)
    if 'benchmark' in d:
        b = d['benchmark']
        title('BENCHMARK')
        kv('CPU (ops/s, 1 thread)', '{:,}'.format(b['cpu']['ops_por_segundo_1_thread']).replace(',', '.'))
        bd = b['disco']
        if 'erro' in bd:
            kv('Disco', 'erro: ' + bd['erro'])
        else:
            kv('Disco - local', bd.get('local'))
            kv('Disco - escrita', '%s MB/s' % bd.get('escrita_MBps'))
            kv('Disco - leitura', '%s MB/s' % bd.get('leitura_MBps'))
            kv('Obs', bd.get('obs'))
    L.append('')
    return '\n'.join(L)

def main():
    if not sys.platform.startswith('linux'):
        print('Este script é para Linux (Fedora/Ubuntu).', file=sys.stderr)
        sys.exit(1)
    ap = argparse.ArgumentParser(description='Inventário e desempenho do servidor Linux')
    ap.add_argument('--json', action='store_true', help='saída em JSON')
    ap.add_argument('--bench', action='store_true', help='executa benchmark rápido de CPU e disco')
    ap.add_argument('--bench-path', default=None, help='diretório para o teste de disco (padrão: /tmp)')
    ap.add_argument('--bench-size', type=int, default=256, help='tamanho do teste de disco em MiB (padrão 256)')
    ap.add_argument('--interval', type=float, default=2.0, help='segundos de amostragem de CPU/IO (padrão 2)')
    ap.add_argument('-o', '--output', help='salva o relatório neste arquivo')
    args = ap.parse_args()
    data = collect(args)
    if args.json:
        out = json.dumps(data, indent=2, ensure_ascii=False)
    else:
        out = fmt_text(data)
    if args.output:
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(out + '\n')
        print('Relatório salvo em %s' % args.output)
    else:
        print(out)
if __name__ == '__main__':
    main()
