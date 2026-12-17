import asyncio, sys, os, time, hmac, hashlib, struct
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'xpb'))

from dbus_next.aio import MessageBus
from dbus_next import BusType
from dbus_next.service import ServiceInterface, method
from dbus_next import Message

AGENT_PATH = '/org/hermes/btagent'

class Agent(ServiceInterface):
    def __init__(self):
        super().__init__('org.bluez.Agent1')
    @method()
    def Release(self): print('AGENT Release')
    @method()
    def RequestPinCode(self, device: 'o') -> 's': return '0000'
    @method()
    def DisplayPinCode(self, device: 'o', pincode: 's'): print('AGENT DisplayPinCode')
    @method()
    def RequestPasskey(self, device: 'o') -> 'u': return 0
    @method()
    def DisplayPasskey(self, device: 'o', passkey: 'u', entered: 'q'): pass
    @method()
    def RequestConfirmation(self, device: 'o', passkey: 'u'): print('AGENT RequestConfirmation accept')
    @method()
    def RequestAuthorization(self, device: 'o'): print('AGENT RequestAuthorization accept')
    @method()
    def AuthorizeService(self, device: 'o', uuid: 's'): print('AGENT AuthorizeService', uuid)
    @method()
    def Cancel(self): print('AGENT Cancel')

async def setup_agent():
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    bus.export(AGENT_PATH, Agent())
    for member, sig, body in [('RegisterAgent', 'os', [AGENT_PATH, 'NoInputNoOutput']),
                              ('RequestDefaultAgent', 'o', [AGENT_PATH])]:
        reply = await bus.call(Message(destination='org.bluez', path='/org/bluez',
                                       interface='org.bluez.AgentManager1',
                                       member=member, signature=sig, body=body))
        print(member, reply.message_type, reply.error_name)
    return bus

from bleak import BleakClient, BleakScanner
from xiaomi_pb2 import Command
from xiaomi import wear_account_pb2 as acct

ADDR = "D0:62:2C:F8:FA:7D"
CHAR_RX = "00000051-0000-1000-8000-00805f9b34fb"
CHAR_TX = "00000052-0000-1000-8000-00805f9b34fb"
CHAR_ACT = "00000053-0000-1000-8000-00805f9b34fb"

def load_key():
    for line in open(os.path.join(os.path.dirname(__file__), 'wlog', 'band8_keys_v2.txt')):
        if line.startswith('encryptKey='):
            return bytes.fromhex(line.strip().split('=', 1)[1])
    raise SystemExit('no key')

def hmac256(key, data):
    return hmac.new(key, data, hashlib.sha256).digest()

def step3_hmac(secret, phone_nonce, watch_nonce):
    hk = hmac256(phone_nonce + watch_nonce, secret)
    out = b''; tmp = b''; b = 1
    while len(out) < 64:
        m = hmac.new(hk, tmp + b'miwear-auth' + bytes([b]), hashlib.sha256).digest()
        tmp = m; out += m; b += 1
    return out[:64]

from cryptography.hazmat.primitives.ciphers.aead import AESCCM
def ccm_enc(key, nonce, data):
    return AESCCM(key, tag_length=4).encrypt(nonce, data, None)
def ccm_dec(key, nonce, data):
    return AESCCM(key, tag_length=4).decrypt(nonce, data, None)

class V1:
    def __init__(self, c):
        self.c = c
        self.secret = load_key()
        self.phone_nonce = os.urandom(16)
        self.enc_ready = False
        self.enc_key = self.dec_key = self.enc_nonce = self.dec_nonce = None
        self.enc_idx = 1
        self.auth_ok = asyncio.Event()
        self.got_info = asyncio.Event()
        self.sent_log = []

    async def write_raw(self, b):
        await self.c.write_gatt_char(CHAR_TX, b, response=False)

    async def send_cmd_bytes(self, cmd_bytes: bytes):
        if self.enc_ready:
            idx = self.enc_idx; self.enc_idx += 1
            nonce = self.enc_nonce + b'\x00' * 4 + struct.pack('<I', idx)
            ct = ccm_enc(self.enc_key, nonce, cmd_bytes)
            frame = struct.pack('<HBBH', 0, 2, 1, idx) + ct
        else:
            frame = struct.pack('<HBB', 0, 2, 2) + cmd_bytes
        await self.write_raw(frame)
        self.sent_log.append(frame[:20].hex())

    async def ack(self):
        # GB writes PAYLOAD_ACK to the characteristic the notification came from (cmd read, 0x51)
        await self.c.write_gatt_char(CHAR_RX, bytes([0, 0, 3, 0]), response=False)

    def on_notify(self, sender, data: bytearray):
        print('RAW NOTIFY', len(data), bytes(data)[:40].hex())
        asyncio.ensure_future(self.handle(bytes(data)))

    async def handle(self, data: bytes):
        try:
            await self._handle(data)
        except Exception as e:
            import traceback; traceback.print_exc()

    async def _handle(self, data: bytes):
        chunk = struct.unpack_from('<H', data, 0)[0]
        if chunk != 0:
            print('chunked notify', chunk, len(data)); return
        typ = data[2]
        if typ == 2:
            await self.ack()
            enc = data[3]; payload = data[4:]
            if enc == 1:
                try:
                    payload = ccm_dec(self.dec_key, self.dec_nonce + b'\x00' * 8, payload)
                except Exception as e:
                    print('decrypt fail', e); return
            cmd = Command(); cmd.ParseFromString(payload)
            print('<<< cmd type', cmd.type, 'subtype', cmd.subtype, 'len', len(payload))
            await self.on_cmd(cmd)
        elif typ == 3:
            print('ack status', data[3])
        elif typ == 1:
            print('chunk ack', data[3:])
        elif typ == 0:
            print('chunk start req', data.hex()[:30])
        else:
            print('unknown notify type', typ)

    async def on_cmd(self, cmd):
        if cmd.type == 1 and cmd.subtype == 26:
            dv = cmd.auth.deviceVerify
            wn = bytes(dv.nonce); wh = bytes(dv.hmac)
            s = step3_hmac(self.secret, self.phone_nonce, wn)
            self.dec_key, self.enc_key = s[0:16], s[16:32]
            self.dec_nonce, self.enc_nonce = s[32:36], s[36:40]
            conf = hmac256(self.dec_key, wn + self.phone_nonce)
            print('watch hmac match:', conf == wh)
            if conf != wh:
                print('WRONG KEY'); return
            info = acct.CompanionDevice(unknown1=0, phoneApiLevel=33.0, phoneName='Linux', unknown3=224, region='TW')
            enc_nonces = hmac256(self.enc_key, self.phone_nonce + wn)
            enc_info = ccm_enc(self.enc_key, self.enc_nonce + b'\x00' * 8, info.SerializeToString())
            c = Command(type=1, subtype=27)
            c.auth.appConfirm.encryptedNonces = enc_nonces
            c.auth.appConfirm.encryptedDeviceInfo = enc_info
            await self.send_cmd_bytes(c.SerializeToString())
            print('sent appConfirm')
        elif cmd.type == 1 and cmd.subtype == 27:
            self.enc_ready = True
            print('AUTH OK (subtype27)')
            self.auth_ok.set()
        elif cmd.type == 2 and cmd.subtype == 1:
            b = cmd.system.power.battery
            print('*** BATTERY level=%d state=%d' % (b.level, b.state))
        elif cmd.type == 2 and cmd.subtype == 2:
            print('*** DEVICEINFO', str(cmd.system.deviceInfo).replace('\n', ' ')[:400])
            self.got_info.set()
        else:
            print('  other:', str(cmd).replace('\n', ' ')[:200])

async def main():
    bus = await setup_agent()
    print('scanning...')
    d = await BleakScanner.find_device_by_address(ADDR, timeout=15)
    if not d:
        print('not found'); return
    async with BleakClient(d, timeout=30) as c:
        print('connected')
        try:
            await c._backend._acquire_mtu()
        except Exception as e:
            print('mtu acquire err', e)
        mtu = c.mtu_size
        print('mtu', mtu)
        v = V1(c)
        await c.start_notify(CHAR_RX, v.on_notify)
        print('notify subscribed 51')
        try:
            await c.start_notify(CHAR_TX, lambda snd, d: print('RAW NOTIFY52', bytes(d)[:20].hex()))
            print('notify subscribed 52')
        except Exception as e:
            print('52 notify fail', e)
        # auth step 1
        c1 = Command(type=1, subtype=26)
        c1.auth.appVerify.nonce = v.phone_nonce
        await v.send_cmd_bytes(c1.SerializeToString())
        print('sent auth nonce')
        try:
            await asyncio.wait_for(v.auth_ok.wait(), 15)
        except asyncio.TimeoutError:
            print('auth timeout'); await c.disconnect(); return
        await asyncio.sleep(0.5)
        await v.send_cmd_bytes(Command(type=2, subtype=1).SerializeToString())
        await asyncio.sleep(2)
        await v.send_cmd_bytes(Command(type=2, subtype=2).SerializeToString())
        try:
            await asyncio.wait_for(v.got_info.wait(), 5)
        except asyncio.TimeoutError:
            print('no deviceinfo reply')
        await asyncio.sleep(1)
        await c.disconnect()
        print('DONE')

asyncio.run(main())
