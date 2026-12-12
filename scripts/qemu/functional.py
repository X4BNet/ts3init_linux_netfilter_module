#!/usr/bin/env python3
import json
import socket
import subprocess
import struct
import sys
import time
sys.path.insert(0, '/usr/local/lib/x4b-module-ci')
from fixture import Lab, expect
from scapy.all import UDP, IP, IPv6
SEED = '42' * 60
HEADER = b'TS3INIT1' + struct.pack('!HHBI', 101, 0, 0x88, 0x00010203)
def request(command, tail=b''):
    return HEADER + bytes([command]) + tail
with Lab() as lab:
    for family in (4, 6):
        base = ['-t', 'raw', '-A', 'PREROUTING', '-p', 'udp']
        issue = request(0, struct.pack('!I', int(time.time())) + bytes(range(12)))
        lab.ipt(*base, '-m', 'ts3init_get_cookie', '--check-time', '60', '-j', 'TS3INIT_SET_COOKIE', '--zero-random-sequence', '--random-seed', SEED, family=family)
        packets = lab.capture(lambda: lab.send(lab.packet(family, payload=issue)))
        replies = [p for p in packets if UDP in p and p[UDP].sport == 34000 and bytes(p[UDP].payload)[:12] == b'TS3INIT1\x00\x65\x88\x01']
        expect(len(replies) == 1, f'IPv{family} cookie issued')
        reply = bytes(replies[0][UDP].payload)
        expect(len(reply) == 32 and reply[21:] == b'\0' * 11, f'IPv{family} cookie format and zero sequence')
        lab.ipt('-t','raw','-F',family=family)
        lab.ipt(*base, '-m', 'ts3init_get_puzzle', '--check-cookie', '--random-seed', SEED, '-j', 'RETURN', family=family)
        puzzle = request(2, reply[12:21] + b'\0' * 11)
        lab.check(lab.packet(family, payload=puzzle), True, f'IPv{family} issued cookie validates', family)
        bad = bytearray(puzzle);bad[18] ^= 1
        lab.check(lab.packet(family, payload=bytes(bad)), False, f'IPv{family} altered cookie rejected', family)
        lab.check(lab.packet(family, payload=puzzle, sport=42001), False, f'IPv{family} cookie tied to client port', family)
        lab.check(lab.packet(family, payload=puzzle[:20]), False, f'IPv{family} truncated puzzle rejected', family)
        lab.ipt('-t','raw','-F',family=family)
        lab.ipt(*base, '-m', 'ts3init_get_cookie', '--min-client', str(1356998400 + 0x00010203), '-j', 'RETURN', family=family)
        lab.check(lab.packet(family, payload=issue), True, f'IPv{family} full unaligned client version accepted', family)
        old = bytearray(issue);old[15] = 1
        lab.check(lab.packet(family, payload=bytes(old)), False, f'IPv{family} third client-version byte checked', family)
        lab.ipt('-t','raw','-F',family=family)
        lab.ipt(*base, '-m', 'ts3init', '--client', '--command', '2', '-j', 'TS3INIT_RESET', family=family)
        packets = lab.capture(lambda: lab.send(lab.packet(family, payload=puzzle)))
        expect(any(UDP in p and bytes(p[UDP].payload) == b'TS3INIT1\x00\x65\x88\x7f\0' for p in packets), f'IPv{family} invalid-state reset bytes')
        lab.ipt('-t','raw','-F',family=family)
        lab.ipt(*base, '-m', 'ts3init', '--client', '--command', '2', '-j', 'TS3INIT_GET_COOKIE', family=family)
        lab.ipt('-t','raw','-A','PREROUTING','-p','udp','-m','ts3init_get_cookie','--check-time','60','-j','RETURN',family=family)
        for payload in (puzzle, request(2), request(2, b'x' * 200)):
            code = '''import socket,sys
s=socket.socket(int(sys.argv[1]),socket.SOCK_DGRAM);s.bind((sys.argv[2],34000));s.settimeout(15)
print('READY',flush=True);print(s.recvfrom(65535)[0].hex(),flush=True)
'''
            child = subprocess.Popen(['ip','netns','exec',lab.ns,'python3','-c',code,
                                      str(socket.AF_INET6 if family == 6 else socket.AF_INET),
                                      'fd00:74::1' if family == 6 else '192.0.2.1'],
                                     stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            lab.children.append(child)
            expect(child.stdout.readline().strip() == 'READY', 'UDP receiver armed')
            lab.check(lab.packet(family, payload=payload), True, f'IPv{family} puzzle rewritten into valid get-cookie, length={len(payload)}', family, index=1)
            output, errors = child.communicate(timeout=20)
            expect(child.returncode == 0, 'rewritten packet delivered with valid lengths/checksum: ' + errors)
            rewritten = bytes.fromhex(output.strip())
            expect(len(rewritten) == 34 and rewritten[:18] == request(0) and
                   abs(struct.unpack('!I',rewritten[18:22])[0] - time.time()) < 60,
                   f'IPv{family} rewritten header, timestamp and payload size')
        lab.ipt('-t','raw','-F',family=family)
print('TS3INIT_FUNCTIONAL_PASS')
