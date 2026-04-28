#!/usr/bin/python3

import argparse
import os
import re
import subprocess
import threading

COLORS = {
    "reset": "\033[0m",
    "bold": "\033[1m",
    "dim": "\033[2m",

    "red": "\033[0;31m",
    "green": "\033[0;32m",
    "yellow": "\033[0;33m",
    "magenta": "\033[0;35m",
    "cyan": "\033[0;36m",
    "white": "\033[0;37m",

    "bold_red": "\033[1;31m",
    "bold_green": "\033[1;32m",
    "bold_yellow": "\033[1;33m",
    "bold_magenta": "\033[1;35m",
    "bold_cyan": "\033[1;36m",
    "bold_white": "\033[1;37m",
}

TAG_COLORS = [
    "\033[38;5;217m",  # pastel pink
    "\033[38;5;229m",  # pastel cream
    "\033[38;5;152m",  # pastel sky blue
    "\033[38;5;189m",  # pastel lavender
    "\033[38;5;182m",  # pastel lilac
    "\033[38;5;223m",  # pastel apricot
    "\033[38;5;153m",  # pastel aqua
    "\033[38;5;218m",  # pastel flamingo
]

ap = argparse.ArgumentParser()
ap.add_argument('-i', '--interface', help="Only show status for this interface")
ap.add_argument('-p', '--ping', action='store_true', help="Ping peers and show online status")
ap.add_argument('-n', '--name', help="Get peer by name")
ap.add_argument('-t', '--tag', help="Only show status for peer tags")
args = ap.parse_args()

peers = {}
tags = set()
tag_colors = {}


def get_tag_color(tag):
    return tag_colors.get(tag, COLORS["bold_magenta"])


def get_value_color(key):
    if key == "endpoint":
        return COLORS["cyan"]
    if key == "allowed ips":
        return COLORS["green"]
    if key == "latest handshake":
        return COLORS["yellow"]
    if key == "transfer":
        return COLORS["magenta"]
    return COLORS["white"]


def read_config(interface):
    peer_section = False
    peer_name = "nameless"
    peer_pubkey = ""
    peer_ip = ""
    peer_tag = ""

    with open('/etc/wireguard/%s.conf' % interface) as cfg:
        for line in cfg.readlines():
            line = line.strip()
            if line == "[Peer]":
                if peer_section and peer_pubkey:
                    peers[peer_pubkey] = {
                        'name': peer_name,
                        'tag': peer_tag,
                        'ip': peer_ip,
                    }
                    peer_name = "nameless"
                    peer_pubkey = ""
                    peer_ip = ""
                    peer_tag = ""
                peer_section = True

            if peer_section:
                if line.startswith("PublicKey"):
                    peer_pubkey = line.split('=', 1)[-1].strip()
                elif re.match(r"#?\s*Name", line):
                    peer_name = line.split('=', 1)[-1].strip()
                elif re.match(r"#?\s*Tag", line):
                    peer_tag = line.split('=', 1)[-1].strip()
                    if peer_tag:
                        tags.add(peer_tag)
                elif line.startswith("AllowedIPs") and not peer_ip:
                    peer_ip = line.split('=', 1)[-1].strip().split(',')[0].split('/')[0]

        if peer_section and peer_pubkey:
            peers[peer_pubkey] = {
                'name': peer_name,
                'tag': peer_tag,
                'ip': peer_ip
            }


def assign_tag_colors():
    for index, tag in enumerate(sorted(tags)):
        tag_colors[tag] = TAG_COLORS[index % len(TAG_COLORS)]


def show_info(interface):
    peer_section = False
    skip_peer = False
    for line in subprocess.check_output(['wg', 'show', interface]).decode('utf-8').split("\n")[:-1]:
        line = line.strip()

        if line.startswith('peer:'):
            peer_section = True
            peer_pubkey = line.split(':', 1)[1].strip()
            peer = peers[peer_pubkey]
            skip_peer = bool(args.tag and peer.get('tag') != args.tag) or bool(args.name and peer.get('name').lower() != args.name.lower())
            if skip_peer:
                continue

            if args.ping and peer.get('online'):
                status_text = ' ' + COLORS["bold_green"] + '[online]' + COLORS["reset"]
            elif args.ping:
                status_text = ' ' + COLORS["bold_red"] + '[offline]' + COLORS["reset"]
            else:
                status_text = ''

            tag = peer.get('tag')

            tag_text = ' ' + get_tag_color(tag) + '[' + tag + ']' + COLORS["reset"] if tag else ''
            print(COLORS["bold_cyan"] + 'peer' + COLORS["reset"] + ': ' +
                  COLORS["bold_white"] + peer['name'] + COLORS["reset"] +
                  status_text + tag_text)
            print('      ' + COLORS["bold"] + 'public_key' + COLORS["reset"] + ': ' +
                  COLORS["dim"] + peer_pubkey + COLORS["reset"])
        elif line.startswith('interface:'):
            peer_section = False
            skip_peer = False
            interface = line.split(':', 1)[1].strip()
            print(COLORS["bold_yellow"] + 'interface' + COLORS["reset"] + ': ' +
                  COLORS["yellow"] + interface + COLORS["reset"])
        elif line.startswith('preshared key:') or line.startswith('private key:'):
            continue
        elif line:
            if skip_peer:
                continue
            key = line.split(':')[0].strip()
            value = line.split(':', 1)[1].strip()
            indent = '	' if peer_section else '  '
            print(indent + COLORS["bold"] + key + COLORS["reset"] + ': ' +
                  get_value_color(key) + value + COLORS["reset"])
        else:
            if skip_peer:
                continue
            print(line)


def ping(pubkey):
    FNULL = open(os.devnull, 'w')
    retcode = subprocess.call(['ping', '-c1', '-W1', peers[pubkey]['ip']], stdout=FNULL,
                              stderr=subprocess.STDOUT)
    peers[pubkey]['online'] = (retcode == 0)


def ping_all():
    threads = []
    for peer in peers:
        if args.tag and peers[peer].get('tag') != args.tag:
            continue
        th = threading.Thread(target=ping, args=(peer,), daemon=True)
        threads.append(th)
        th.start()

    for th in threads:
        th.join()


def lookahead(iterable):
    it = iter(iterable)
    last = next(it)

    for val in it:
        yield last, True
        last = val
    yield last, False


def get_up_interfaces(interfaces):
    output = subprocess.check_output(["ip", "link"])
    up = []
    for line in re.findall(rb"\s?\d+: .*:[^\n]+", output):
        interface = line.split(b':')[1].decode('utf-8').strip()
        if interface in interfaces:
            up.append(interface)
    return up


if os.getuid() != 0:
    print(COLORS["bold_red"] + "\nERROR: " + COLORS["yellow"] +
          "The script must run as root\n" + COLORS["reset"])
    exit(-1)

interfaces = [i.replace('.conf', '') for i in os.listdir('/etc/wireguard/') if i.endswith('.conf')]
if args.interface:
    interfaces = [args.interface]
interfaces = get_up_interfaces(interfaces)
for interface in interfaces:
    read_config(interface)
assign_tag_colors()

if args.ping:
    ping_all()

if len(interfaces) > 0:
    for interface, has_more in lookahead(interfaces):
        show_info(interface)
        if has_more:
            print("\n")
